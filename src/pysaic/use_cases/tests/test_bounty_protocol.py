"""
/bounty between two players: two apps (sender and target) wired together
through captured CTCPs, with the game calls patched.
"""

import asyncio
import time
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import inject
import pytest

from pysaic.config import Config
from pysaic.controllers import game as game_controller
from pysaic.entities import (
    ChatUser,
    IncomingMessage,
    IncomingQueue,
    IrcUser,
    OutgoingCTCP,
    OutgoingQueue,
)
from pysaic.enums import LocationEnum, RankEnum, ReputationEnum
from pysaic.script_reader import handlers
from pysaic.state import State
from pysaic.use_cases import bounty_protocol as protocol
from pysaic.use_cases import game as game_module
from pysaic.use_cases.bounty_penalty import (
    punished,
    settings_fingerprint,
    watch_my_settings,
    watched_seconds,
)
from pysaic.use_cases.bounty_protocol import (
    BountyBook,
    common,
    handle_bounty_command,
    handle_dialog_line,
    handle_game_status,
    handle_incoming_ctcp,
)
from pysaic.use_cases.bounty_protocol import sender as sender_module
from pysaic.use_cases.bounty_protocol import target as target_module
from pysaic.use_cases.bounty_protocol.common import (
    NO_ANSWER_SECONDS,
    QUOTE_REPLIES_PER_MINUTE,
    BountyBook,
)
from pysaic.use_cases.bounty_protocol.sender import give_up_unanswered
from pysaic.use_cases.bounty_state import (
    BountyContract,
    ContractStatus,
    parse_info,
)
from pysaic.use_cases.tests.test_bounty_state import GOOD_INFO

REAL_PAY = game_controller.remove_money_from_player
BREAKDOWN = "0.80,1.00,1.15,1.20,1.10,1.00,2.64,1.00,1.25"
SENDER = IrcUser("Wolf", "wolfpc", "1.1.1.1")
TARGET = IrcUser("Fox", "foxpc", "2.2.2.2")


def make_config(**changes):
    values = dict(
        nick="",
        current_avatar="1",
        bounty_enabled=True,
        bounty_self_test=False,
        # no rules (not even Rostok), default settings
        bounty_rule_profiles={"Open": {"rules": [], "settings": {}}},
        bounty_rule_profile="Open",
    )
    return SimpleNamespace(**{**values, **changes})


def use_settings(config, **settings):
    """The profile in use ("Open", no rules) with these settings."""
    profile = config.bounty_rule_profiles[config.bounty_rule_profile]
    profile["settings"] = {**profile["settings"], **settings}


def make_state(nick, tmp_path, **config_changes):
    config = Mock()
    config.nick = nick
    config.current_avatar = "1"
    state = State(config)
    state.is_game_running = True
    state.game_transport = Mock()
    state.player.money = 10_000_000
    state.player.rank = RankEnum.experienced
    state.player.reputation = ReputationEnum.st_reputation_neutral
    state.player.location = LocationEnum["l01_escape"]
    state.bounty_info = parse_info(GOOD_INFO, now=1.0)
    state.bounty = BountyBook(store_path=tmp_path / f"{nick}.json")
    state.test_config = make_config(nick=nick, **config_changes)
    return state


class Network:
    """Delivers queued CTCPs to the other app until nothing is left."""

    def __init__(self, sender, target):
        self.apps = {"Wolf": (sender, SENDER), "Fox": (target, TARGET)}
        self.outgoing = []
        self.notices = []
        self.lines_to_game = []
        self.game_news = []  # (author, text) shown in my game only
        self.local_chat = []  # chat lines for my app and game, never sent

    def queue(self):
        queue = Mock()
        queue.put_nowait.side_effect = self.outgoing.append
        return queue

    def deliver(self, from_nick):
        while self.outgoing:
            ctcp: OutgoingCTCP = self.outgoing.pop(0)
            state, _ = self.apps[ctcp.target]
            author = self.apps[from_nick][1]
            handle_incoming_ctcp(
                author,
                ctcp.content.strip("\x01"),
                state=state,
                config=state.test_config,
            )
            # answers go back the other way
            from_nick = ctcp.target


@pytest.fixture
def network(tmp_path):
    sender = make_state("Wolf", tmp_path)
    target = make_state("Fox", tmp_path)
    sender.chat_users["Fox"] = ChatUser("Fox", in_game=True)
    target.chat_users["Wolf"] = ChatUser("Wolf", in_game=True)
    net = Network(sender, target)
    incoming = Mock()
    incoming.put_nowait.side_effect = lambda event: (
        net.local_chat.append(event.content)
        if isinstance(event, IncomingMessage)
        else net.notices.append(event.event.content)
    )

    def binder(binder):
        binder.bind(OutgoingQueue, net.queue())
        binder.bind(IncomingQueue, incoming)
        binder.bind(State, sender)
        binder.bind(Config, sender.test_config)

    inject.clear_and_configure(binder)
    with (
        patch.object(
            game_controller,
            "send_bounty_line_to_game",
            side_effect=lambda line: net.lines_to_game.append(line),
        ),
        patch.object(game_controller, "remove_money_from_player") as pay,
        patch.object(game_controller, "add_money_to_user") as refund,
        patch.object(
            game_controller,
            "add_channel_message_to_game",
            side_effect=lambda **line: net.game_news.append(
                (line["author"], line["content"])
            ),
        ),
        patch.object(
            target_module,
            "random_name_based_on_faction",
            side_effect=lambda actor: f"Petro of {actor}",
        ),
        patch.object(
            sender_module,
            "random_name_based_on_faction",
            side_effect=lambda actor: f"Ivan of {actor}",
        ),
    ):
        net.pay = pay
        net.refund = refund
        net.sender, net.target = sender, target
        yield net
    inject.clear()


def pay_rewards(net):
    """The sweep a while after the squad was wiped out."""
    later = time.time() + target_module.PAYOUT_DELAY_SECONDS[1]
    with patch.object(target_module.time, "time", return_value=later):
        target_module.pay_due_rewards(net.target)


def bounty(net, params):
    handle_bounty_command(
        params, state=net.sender, config=net.sender.test_config
    )
    net.deliver("Wolf")


def test_full_contract(network):
    bounty(network, "Fox duty veteran 8")
    offer = network.notices[-1]
    assert "for " in offer and "/bounty confirm" in offer
    price = network.sender.bounty.sent.price
    # Experienced 0.8 x Neutral 1 x Duty 1.15 x veteran 1.2
    # x Cordon 1.1 x Duty on a Loner 1 x size 2.64
    # x overkill 1.25 (a Veteran squad is one above an Experienced target)
    assert price == round(40_000 * 0.8 * 1.15 * 1.2 * 1.1 * 2.64 * 1.25)

    bounty(network, "confirm")

    network.pay.assert_called_once()
    assert network.pay.call_args.args[1:] == ("Fox", str(price))
    contract = next(iter(network.target.bounty.store.open_contracts()))
    assert contract.status == ContractStatus.active
    assert contract.sender_user == "wolfpc"
    assert network.lines_to_game == [
        f"Bounty/Spawn/{contract.contract_id}/dolg/veteran/8/current/"
        f"{contract.map_id}/0/60/0/-/4/Wolf"
    ]
    assert not any("put a bounty" in text for text in network.notices)

    # the target's game reports; the sender hears about it
    handle_game_status(
        f"Spawned/{contract.contract_id}/1/4",
        state=network.target,
        config=network.target.test_config,
    )
    network.deliver("Fox")
    handle_game_status(
        f"Wiped/{contract.contract_id}",
        state=network.target,
        config=network.target.test_config,
    )
    network.deliver("Fox")
    assert "the squad is out hunting them" in network.notices[-2]
    # the target earns the price for wiping the squad out
    network.refund.assert_not_called()  # not at once
    pay_rewards(network)
    payer = network.game_news[-1][0]
    network.refund.assert_called_once_with(
        payer, "Neutral", "experienced", str(price)
    )
    assert "wiped out" in network.notices[-1]
    assert network.sender.bounty.paid[contract.contract_id].finished


def nobody_answers(net):
    """The target stayed silent; the sender's sweep gives up on it."""
    assert net.sender.bounty.sent.contract_id is None  # no OFFER came
    net.sender.bounty.sent.sent_at -= NO_ANSWER_SECONDS + 1
    give_up_unanswered(net.sender)


def test_no_answer_when_bounties_are_off(network):
    network.target.test_config.bounty_enabled = False
    bounty(network, "Fox duty veteran")
    nobody_answers(network)
    assert network.notices[-1] in protocol.REFUSALS
    assert network.sender.bounty.sent is None


def test_an_answered_request_is_not_given_up(network):
    bounty(network, "Fox duty veteran")
    network.sender.bounty.sent.sent_at -= NO_ANSWER_SECONDS + 1
    give_up_unanswered(network.sender)
    assert network.sender.bounty.sent is not None


def test_quote_answers_are_capped_for_everyone_together(network):
    for number in range(QUOTE_REPLIES_PER_MINUTE + 5):
        asker = IrcUser(f"Spam{number}", f"spam{number}", "6.6.6.6")
        handle_incoming_ctcp(
            asker,
            f"SAICBOUNTY.QUOTE 1/r{number}/dolg/veteran/4/current/-/0",
            state=network.target,
            config=network.target.test_config,
        )
    assert len(network.outgoing) == QUOTE_REPLIES_PER_MINUTE
    # each asker is forgotten once its 3 s gap is over
    assert len(network.target.bounty.last_quote_request) <= (
        QUOTE_REPLIES_PER_MINUTE + 5
    )


def test_refused_while_target_info_is_stale(network):
    network.target.bounty_info = None
    bounty(network, "Fox duty veteran")
    assert network.notices[-1] in protocol.REFUSALS


def test_default_profile_refuses_rostok(network):
    network.target.test_config.bounty_rule_profiles = {}
    network.target.player.location = LocationEnum["l05_bar"]
    bounty(network, "Fox duty veteran")
    assert network.notices[-1] in protocol.REFUSALS


def test_rostok_once_the_rule_is_removed(network):
    network.target.player.location = LocationEnum["l05_bar"]
    bounty(network, "Fox duty veteran")
    assert network.sender.bounty.sent.contract_id is not None


def test_default_profile_keeps_squads_out_of_rostok_later(network):
    network.target.test_config.bounty_rule_profiles = {}
    bounty(network, "Fox duty veteran follow")
    bounty(network, "confirm")
    assert network.lines_to_game[-1].endswith("/1/r&is:l05_bar;a/4/Wolf")


def test_squad_size_rule(network):
    set_rules(network.target, [("size", "more_than", ["8"])])
    bounty(network, "Fox duty veteran 9")
    assert network.notices[-1] in protocol.REFUSALS
    network.target.bounty.last_quote_request.clear()
    bounty(network, "Fox duty veteran 8")
    assert network.sender.bounty.sent.contract_id is not None


def test_twenty_hunters_at_most_from_everyone(network):
    # nothing is counted per sender: only how many men are after me
    prices = []
    for size in (7, 7, 6):
        network.target.bounty.last_quote_request.clear()
        bounty(network, f"Fox duty veteran {size}")
        prices.append(network.sender.bounty.sent.price)
        bounty(network, "confirm")
    assert target_module.hunters_after_me(network.target.bounty.store) == 20
    # each squad is priced on top of the ones already out
    assert prices[0] < prices[1]
    network.target.bounty.last_quote_request.clear()
    bounty(network, "Fox bandit novice 1")
    assert network.notices[-1] in protocol.REFUSALS


def test_an_offer_is_void_when_another_squad_was_quicker(network):
    bounty(network, "Fox duty veteran 4")
    contract_from(network, "Bear", "bandit novice 4 current - 0")
    network.outgoing.clear()
    bounty(network, "confirm")
    network.pay.assert_not_called()
    store = network.target.bounty.store
    assert [c.sender_nick for c in store.open_contracts()] == ["Bear"]


def test_cooldown_after_a_contract_ends(network):
    bounty(network, "Fox duty veteran")
    bounty(network, "confirm")
    contract = next(iter(network.target.bounty.store.open_contracts()))
    handle_game_status(
        f"Despawned/{contract.contract_id}",
        state=network.target,
        config=network.target.test_config,
    )
    network.deliver("Fox")
    network.target.bounty.last_quote_request.clear()
    bounty(network, "Fox duty veteran")
    assert network.notices[-1] in protocol.REFUSALS


def say_ready(net):
    handle_bounty_command(
        "ready", state=net.target, config=net.target.test_config
    )
    return net.notices[-1]


def test_ready_ends_the_pause_but_not_the_payout(network):
    bounty(network, "Fox duty veteran")
    bounty(network, "confirm")
    contract = only_contract(network)
    while_hunted = say_ready(network)
    # no way out: the squad is still after me, and the answer doesn't tell
    assert contract.status == ContractStatus.active
    handle_game_status(
        f"Wiped/{contract.contract_id}",
        state=network.target,
        config=network.target.test_config,
    )
    network.deliver("Fox")
    assert say_ready(network) == while_hunted
    # it holds after a restart
    network.target.bounty = BountyBook(
        store_path=network.target.bounty.store_path
    )
    bounty(network, "Fox duty veteran")
    assert "/bounty confirm" in network.notices[-1]
    pay_rewards(network)
    network.refund.assert_called_once()
    # the next squad starts a new pause
    bounty(network, "confirm")
    handle_game_status(
        f"Killed/{only_contract(network).contract_id}",
        state=network.target,
        config=network.target.test_config,
    )
    network.deliver("Fox")
    network.target.bounty.last_quote_request.clear()
    bounty(network, "Fox duty veteran")
    assert network.notices[-1] in protocol.REFUSALS


def test_ready_with_bounties_off_says_so(network):
    network.target.test_config.bounty_enabled = False
    assert "Bounty squads are off" in say_ready(network)


def test_new_info_voids_the_quote(network):
    bounty(network, "Fox duty veteran")
    # game reloaded between the offer and the confirm
    network.target.bounty_info = parse_info(GOOD_INFO, now=2.0)
    bounty(network, "confirm")
    network.pay.assert_not_called()
    assert network.notices[-1] in protocol.REFUSALS


def test_confirm_with_a_lower_price_is_refused(network):
    bounty(network, "Fox duty veteran")
    network.sender.bounty.sent.price -= 1
    bounty(network, "confirm")
    network.pay.assert_not_called()
    assert not list(network.target.bounty.store.open_contracts())


def test_quote_is_single_use(network):
    bounty(network, "Fox duty veteran")
    contract_id = network.sender.bounty.sent.contract_id
    price = network.sender.bounty.sent.price
    bounty(network, "confirm")
    # a replayed CONFIRM must not create a second contract
    handle_incoming_ctcp(
        SENDER,
        f"SAICBOUNTY.CONFIRM 1/{contract_id}/{price}",
        state=network.target,
        config=network.target.test_config,
    )
    assert len(list(network.target.bounty.store.open_contracts())) == 1


def test_sender_pays_once_for_a_replayed_accept(network):
    bounty(network, "Fox duty veteran")
    sent = network.sender.bounty.sent
    bounty(network, "confirm")
    handle_incoming_ctcp(
        TARGET,
        f"SAICBOUNTY.ACCEPTED 1/{sent.contract_id}/{sent.price}",
        state=network.sender,
        config=network.sender.test_config,
    )
    assert network.pay.call_count == 1


def test_unasked_accept_or_offer_is_ignored(network):
    handle_incoming_ctcp(
        TARGET,
        "SAICBOUNTY.ACCEPTED 1/abcdef/100",
        state=network.sender,
        config=network.sender.test_config,
    )
    handle_incoming_ctcp(
        TARGET,
        "SAICBOUNTY.OFFER 1/abcdef/abcdef/100",
        state=network.sender,
        config=network.sender.test_config,
    )
    network.pay.assert_not_called()
    assert network.sender.bounty.sent is None


def test_offer_from_someone_else_is_ignored(network):
    bounty(network, "Fox duty veteran")
    network.sender.bounty.sent.contract_id = None
    request_id = network.sender.bounty.sent.request_id
    handle_incoming_ctcp(
        IrcUser("Mallory", "evil", "6.6.6.6"),
        f"SAICBOUNTY.OFFER 1/{request_id}/abcdef/1/{BREAKDOWN}",
        state=network.sender,
        config=network.sender.test_config,
    )
    assert network.sender.bounty.sent.contract_id is None


@pytest.mark.parametrize(
    "content",
    [
        "SAICBOUNTY.QUOTE 2/abc/dolg/alpha/4/current/-/0",
        "SAICBOUNTY.QUOTE 1/../dolg/alpha/4/current/-/0",
        "SAICBOUNTY.QUOTE 1/abc/dolg/alpha/400/current/-/0",
        "SAICBOUNTY.QUOTE 1/abc/dolg/alpha/4/follow/-/0",
        "SAICBOUNTY.QUOTE 1/abc/zombied/alpha/4/current/-/0",
        "SAICBOUNTY.QUOTE 1/abc/dolg/alpha/4",
        "SAICBOUNTY.QUOTE 1/abc/dolg/alpha/4/map/-/0",
        "SAICBOUNTY.QUOTE 1/abc/dolg/alpha/4/map/nowhere/0",
        "SAICBOUNTY.QUOTE 1/abc/dolg/alpha/4/sideways/-/0",
        "SAICBOUNTY.QUOTE 1/abc/dolg/alpha/4/current/-/2",
        "SAICBOUNTY.QUOTE 1/abc/dolg/alpha/4/current/-",
        "SAICBOUNTY.HACK 1/abc",
        "SAICBOUNTY.QUOTE 1/" + "a" * 300,
    ],
)
def test_bad_quotes_get_no_offer(network, content):
    handle_incoming_ctcp(
        SENDER,
        content,
        state=network.target,
        config=network.target.test_config,
    )
    assert not network.target.bounty.quotes
    assert not any("OFFER" in ctcp.content for ctcp in network.outgoing)


def test_quote_flood_is_dropped(network):
    for _ in range(5):
        handle_incoming_ctcp(
            SENDER,
            "SAICBOUNTY.QUOTE 1/abc/dolg/alpha/4/current/-/0",
            state=network.target,
            config=network.target.test_config,
        )
    assert len(network.outgoing) == 1


def test_hunter_limit_counts_every_sender(network):
    use_settings(network.target.test_config, max_hunters=7)
    bounty(network, "Fox duty veteran")
    bounty(network, "confirm")
    # someone else (other nick and user id) gets the same answer
    other = IrcUser("Bear", "bearpc", "3.3.3.3")
    network.outgoing.clear()
    handle_incoming_ctcp(
        other,
        "SAICBOUNTY.QUOTE 1/req2/bandit/novice/4/current/-/0",
        state=network.target,
        config=network.target.test_config,
    )
    assert (
        network.outgoing[-1].content.strip("\x01").startswith("SAICBOUNTY.NO ")
    )
    assert len(network.lines_to_game) == 1


def test_failed_spawn_refunds_once(network):
    bounty(network, "Fox duty veteran")
    bounty(network, "confirm")
    contract = next(iter(network.target.bounty.store.open_contracts()))
    handle_game_status(
        f"Failed/{contract.contract_id}/no_squad_section",
        state=network.target,
        config=network.target.test_config,
    )
    network.deliver("Fox")
    network.refund.assert_called_once()
    assert network.refund.call_args.args[-1] == str(contract.price)
    # a replayed refund pays nothing more
    handle_incoming_ctcp(
        TARGET,
        f"SAICBOUNTY.REFUND 1/{contract.contract_id}/{contract.price}",
        state=network.sender,
        config=network.sender.test_config,
    )
    network.refund.assert_called_once()


def test_refund_waits_for_an_offline_sender(network):
    bounty(network, "Fox duty veteran")
    bounty(network, "confirm")
    contract = next(iter(network.target.bounty.store.open_contracts()))
    del network.target.chat_users["Wolf"]
    handle_game_status(
        f"Failed/{contract.contract_id}/create_failed",
        state=network.target,
        config=network.target.test_config,
    )
    assert not network.outgoing
    network.target.chat_users["Wolf"] = ChatUser("Wolf")
    protocol.send_due_refunds(network.target)
    network.deliver("Fox")
    network.refund.assert_called_once()


def test_ttl_refund(network, monkeypatch):
    network.target.is_game_running = False  # can't spawn, stays queued
    network.target.bounty_info = parse_info(GOOD_INFO, now=1.0)
    network.target.is_game_running = True
    with patch.object(
        game_controller,
        "send_bounty_line_to_game",
        return_value=False,
    ):
        bounty(network, "Fox duty veteran")
        bounty(network, "confirm")
    contract = next(iter(network.target.bounty.store.open_contracts()))
    assert contract.status == ContractStatus.accepted
    later = contract.created_at + 61 * 60
    monkeypatch.setattr(time, "time", lambda: later)
    protocol.expire_contracts(
        state=network.target, config=network.target.test_config
    )
    network.deliver("Fox")
    network.refund.assert_called_once()


def test_sender_that_cannot_pay_cancels(network):
    network.pay.return_value = False
    bounty(network, "Fox duty veteran")
    with patch.object(
        game_controller,
        "send_bounty_line_to_game",
        return_value=False,
    ):
        bounty(network, "confirm")
    assert not list(network.target.bounty.store.open_contracts())


@pytest.mark.parametrize("gone", ["afk", "loading"])
def test_no_free_squad_while_my_game_is_away(network, gone):
    bounty(network, "Fox duty veteran")
    network.sender.game_transport = None if gone == "loading" else Mock()
    network.sender.player.afk = gone == "afk"
    network.pay.side_effect = REAL_PAY
    with patch.object(State, "game_location", "anomaly"):
        bounty(network, "confirm")
    assert "Bounty cancelled" in network.notices[-1]
    assert network.sender.bounty.paid == {}
    assert not list(network.target.bounty.store.open_contracts())


def test_a_refund_waits_until_my_game_can_take_it(network):
    bounty(network, "Fox duty veteran")
    bounty(network, "confirm")
    contract = only_contract(network)
    network.refund.return_value = False  # loading a save
    refund = f"SAICBOUNTY.REFUND 1/{contract.contract_id}/{contract.price}"
    network.outgoing.clear()
    for _ in range(2):
        handle_incoming_ctcp(
            TARGET,
            refund,
            state=network.sender,
            config=network.sender.test_config,
        )
        assert not network.sender.bounty.paid[contract.contract_id].finished
    assert network.outgoing == []  # no REFUNDED: the target sends it again
    network.refund.return_value = True
    handle_incoming_ctcp(
        TARGET,
        refund,
        state=network.sender,
        config=network.sender.test_config,
    )
    assert network.sender.bounty.paid[contract.contract_id].finished
    assert "REFUNDED" in network.outgoing[0].content


def test_a_target_silent_after_confirm_does_not_lock_me_out(network):
    bounty(network, "Fox duty veteran")
    handle_bounty_command(
        "confirm", state=network.sender, config=network.sender.test_config
    )
    accepted = network.sender.bounty.sent
    network.outgoing.clear()  # Fox went offline
    give_up_unanswered(network.sender)
    assert network.sender.bounty.sent is accepted  # not at once
    accepted.sent_at -= NO_ANSWER_SECONDS + 1
    give_up_unanswered(network.sender)
    assert network.sender.bounty.sent is None
    assert "nothing was paid" in network.notices[-1]
    # a yes that comes too late costs nothing
    handle_incoming_ctcp(
        TARGET,
        f"SAICBOUNTY.ACCEPTED 1/{accepted.contract_id}/{accepted.price}",
        state=network.sender,
        config=network.sender.test_config,
    )
    network.pay.assert_not_called()


def test_the_target_cannot_flood_me_with_spawned(network):
    bounty(network, "Fox duty veteran")
    bounty(network, "confirm")
    contract = only_contract(network)
    network.notices.clear()
    for _ in range(3):
        handle_incoming_ctcp(
            TARGET,
            f"SAICBOUNTY.STATUS 1/{contract.contract_id}/spawned",
            state=network.sender,
            config=network.sender.test_config,
        )
    assert len(network.notices) == 1


def test_self_bounty_needs_the_dev_switch(network, monkeypatch):
    monkeypatch.setattr(common, "DEBUG", False)
    handle_bounty_command(
        "Wolf duty alpha",
        state=network.sender,
        config=network.sender.test_config,
    )
    assert "yourself" in network.notices[-1]


def test_debug_flag_allows_a_self_bounty(monkeypatch):
    config = SimpleNamespace(bounty_self_test=False)
    monkeypatch.setattr(common, "DEBUG", True)
    assert protocol.self_test_allowed(config)
    monkeypatch.setattr(common, "IS_FROZEN", True)
    assert not protocol.self_test_allowed(config)


def test_self_bounty_runs_the_whole_flow(network):
    config = network.sender.test_config
    config.bounty_self_test = True
    handle_bounty_command(
        "Wolf duty alpha", state=network.sender, config=config
    )
    handle_bounty_command("confirm", state=network.sender, config=config)
    network.pay.assert_called_once()
    assert network.lines_to_game[0].startswith("Bounty/Spawn/")


def test_self_bounty_never_in_the_exe(network, monkeypatch):
    monkeypatch.setattr(common, "IS_FROZEN", True)
    network.sender.test_config.bounty_self_test = True
    handle_bounty_command(
        "Wolf duty alpha",
        state=network.sender,
        config=network.sender.test_config,
    )
    assert "yourself" in network.notices[-1]


# ---------------------------------------------------------------------------
# location modes (phase 4)
# ---------------------------------------------------------------------------


def only_contract(network):
    return next(iter(network.target.bounty.store.open_contracts()))


def contract_from(network, nick, params):
    """Another sender (own user id) gets a contract through raw CTCPs."""
    words = params.split()
    author = IrcUser(nick, f"{nick.lower()}pc", "9.9.9.9")
    handle_incoming_ctcp(
        author,
        f"SAICBOUNTY.QUOTE 1/{nick.lower()}req/" + "/".join(words),
        state=network.target,
        config=network.target.test_config,
    )
    # their app says yes to the mirror check
    for mirror_id, pending in list(network.target.bounty.mirrors.items()):
        if pending.sender_nick == nick:
            handle_incoming_ctcp(
                author,
                f"SAICBOUNTY.MIRRORED 1/{mirror_id}/1",
                state=network.target,
                config=network.target.test_config,
            )
    network.outgoing.clear()
    quote = next(
        quote
        for quote in network.target.bounty.quotes.values()
        if quote.sender_nick == nick
    )
    handle_incoming_ctcp(
        author,
        f"SAICBOUNTY.CONFIRM 1/{quote.contract_id}/{quote.price}",
        state=network.target,
        config=network.target.test_config,
    )
    # and pays
    handle_incoming_ctcp(
        author,
        f"SAICBOUNTY.PAID 1/{quote.contract_id}",
        state=network.target,
        config=network.target.test_config,
    )
    return network.target.bounty.store.get(quote.contract_id)


@pytest.mark.parametrize(
    ("where", "mode", "map_id", "follow"),
    [
        ("follow", "current", "l01_escape", 1),
        ("next", "next", "l01_escape", 0),
        ("next follow", "next", "l01_escape", 1),
        ("map:Yantar", "map", "l08_yantar", 0),
        ("map:Yantar follow", "map", "l08_yantar", 1),
        ("area:Yantar", "map", "l08_yantar", 0),
        ("map:l02_garbage", "map", "l02_garbage", 0),
    ],
)
def test_modes_reach_the_game(network, where, mode, map_id, follow):
    bounty(network, f"Fox duty veteran 8 {where}")
    bounty(network, "confirm")
    contract = only_contract(network)
    assert contract.mode == mode
    assert contract.map_id == map_id
    assert contract.follow == bool(follow)
    assert network.lines_to_game == [
        f"Bounty/Spawn/{contract.contract_id}/dolg/veteran/8/{mode}/"
        f"{map_id}/0/60/{follow}/-/4/Wolf"
    ]


def test_follow_costs_more_than_current_map(network):
    bounty(network, "Fox duty veteran")
    current = network.sender.bounty.sent.price
    bounty(network, "cancel")
    network.target.bounty.last_quote_request.clear()
    bounty(network, "Fox duty veteran follow")
    assert network.sender.bounty.sent.price == round(current * 1.6)


def test_unknown_map_is_refused_by_the_sender(network):
    bounty(network, "Fox duty veteran map:nowhere")
    assert "Unknown where" in network.notices[-1]
    assert network.outgoing == []


def test_every_contract_goes_to_the_game_at_once(network):
    contracts = [
        contract_from(network, "Wolf", "dolg veteran 7 current - 1"),
        contract_from(network, "Bear", "dolg veteran 7 map l08_yantar 1"),
        contract_from(network, "Cat", "bandit novice 6 next - 0"),
    ]
    store = network.target.bounty.store
    assert all(
        store.get(contract.contract_id).status == ContractStatus.active
        for contract in contracts
    )
    assert all(
        line.endswith(("/60/1/-/4/Wolf", "/60/1/-/4/Bear", "/60/0/-/4/Cat"))
        for line in network.lines_to_game
    )
    handle_game_status(
        f"Spawned/{contracts[1].contract_id}/1/4",
        state=network.target,
        config=network.target.test_config,
    )
    assert store.get(contracts[1].contract_id).spawned


def test_ttl_calls_off_a_waiting_contract_in_the_game(network, monkeypatch):
    bounty(network, "Fox duty veteran map:Yantar")
    bounty(network, "confirm")
    contract = only_contract(network)
    later = contract.created_at + 61 * 60
    monkeypatch.setattr(time, "time", lambda: later)
    protocol.expire_contracts(
        state=network.target, config=network.target.test_config
    )
    network.deliver("Fox")
    assert network.lines_to_game[-1] == (
        f"Bounty/Cancel/{contract.contract_id}"
    )
    network.refund.assert_called_once()


def test_follow_never_expires(network, monkeypatch):
    with patch.object(
        game_controller,
        "send_bounty_line_to_game",
        return_value=False,
    ):
        bounty(network, "Fox duty veteran follow")
        bounty(network, "confirm")
    contract = only_contract(network)
    later = contract.created_at + 24 * 60 * 60
    monkeypatch.setattr(time, "time", lambda: later)
    protocol.expire_contracts(
        state=network.target, config=network.target.test_config
    )
    assert contract.is_open
    network.refund.assert_not_called()


def test_spawn_of_a_refunded_contract_is_called_off(network):
    bounty(network, "Fox duty veteran")
    bounty(network, "confirm")
    contract = only_contract(network)
    handle_game_status(
        f"Failed/{contract.contract_id}/map_changed",
        state=network.target,
        config=network.target.test_config,
    )
    handle_game_status(
        f"Spawned/{contract.contract_id}/1/4",
        state=network.target,
        config=network.target.test_config,
    )
    assert network.lines_to_game[-1] == (
        f"Bounty/Cancel/{contract.contract_id}"
    )


def test_self_test_takes_many_contracts_without_cooldown(network):
    config = network.sender.test_config
    config.bounty_self_test = True
    handle_bounty_command(
        "Wolf duty novice 4 follow", state=network.sender, config=config
    )
    handle_bounty_command("confirm", state=network.sender, config=config)
    contract = next(iter(network.sender.bounty.store.open_contracts()))
    handle_game_status(
        f"Wiped/{contract.contract_id}", state=network.sender, config=config
    )
    network.sender.bounty.last_quote_request.clear()
    handle_bounty_command(
        "Wolf duty novice 4 map:Garbage", state=network.sender, config=config
    )
    handle_bounty_command("confirm", state=network.sender, config=config)
    network.sender.bounty.last_quote_request.clear()
    handle_bounty_command(
        "Wolf duty novice 4", state=network.sender, config=config
    )
    handle_bounty_command("confirm", state=network.sender, config=config)
    assert len(list(network.sender.bounty.store.open_contracts())) == 2


# ---------------------------------------------------------------------------
# the in-game Place Bounty dialog
# ---------------------------------------------------------------------------


def dialog(net, line):
    handle_dialog_line(line, state=net.sender, config=net.sender.test_config)
    net.deliver("Wolf")


def test_bounty_with_a_nick_alone_opens_the_dialog(network):
    bounty(network, "Fox")
    line = network.lines_to_game[-1]
    assert line.startswith("Bounty/Dialog/Fox/")
    maps = line.split("/")[3].split(",")
    assert "l01_escape" in maps and "zaton" in maps
    assert "l05_bar" in maps and "unknown" not in maps


def test_target_sets_its_own_base_price(network):
    bounty(network, "Fox duty veteran 8")
    default_price = network.sender.bounty.sent.price
    network.sender.bounty.sent = None
    network.sender.bounty.last_quote_request.clear()
    network.target.bounty.last_quote_request.clear()
    use_settings(network.target.test_config, base_price=80_000)

    dialog(network, "Ask/7/Fox/dolg/veteran/8/current/-/0")

    offer = network.lines_to_game[-1].split("/")
    assert offer[3] == str(round(default_price * 2))
    assert offer[5] == "80000"


def test_despawned_squad_pays_no_reward(network):
    bounty(network, "Fox duty veteran")
    bounty(network, "confirm")
    contract = next(iter(network.target.bounty.store.open_contracts()))
    handle_game_status(
        f"Despawned/{contract.contract_id}",
        state=network.target,
        config=network.target.test_config,
    )
    pay_rewards(network)
    network.refund.assert_not_called()


def test_dialog_needs_a_target_in_game(network):
    network.sender.chat_users["Fox"] = ChatUser("Fox", in_game=False)
    bounty(network, "Fox")
    assert network.lines_to_game == []
    assert network.notices[-1] == "Fox is not in game."


def test_dialog_contract(network):
    dialog(network, "Ask/7/Fox/dolg/veteran/8/current/-/0")
    offer = network.lines_to_game[-1].split("/")
    price = network.sender.bounty.sent.price
    assert offer[:3] == ["Bounty", "Offer", "7"]
    assert offer[3] == str(price)
    assert offer[4] == BREAKDOWN
    assert offer[5] == "40000"
    # the dialog shows it: nothing in the chat
    assert not any("/bounty confirm" in text for text in network.notices)

    dialog(network, "Pay/7")

    network.pay.assert_called_once()
    assert f"Bounty/Accepted/7/{price}" in network.lines_to_game
    assert any("accepted" in text for text in network.notices)


def test_dialog_refusal_goes_to_the_dialog(network):
    network.target.test_config.bounty_enabled = False
    dialog(network, "Ask/3/Fox/dolg/veteran/8/next/-/1")
    # no answer: the dialog gives up by itself, nothing in the chat
    assert network.lines_to_game == []
    nobody_answers(network)
    assert not set(protocol.REFUSALS) & set(network.notices)
    assert network.sender.bounty.sent is None


@pytest.mark.parametrize(
    "line",
    [
        "Ask/4/Fox/dolg/veteran/8/sideways/-/0",
        "Ask/4/Fox/dolg/veteran/8/current/-/2",
        "Ask/4/Fox/zombied/veteran/8/current/-/0",
        "Ask/4/Fox/dolg/veteran/99/current/-/0",
        "Ask/4/Nobody/dolg/veteran/8/current/-/0",
        "Pay/4",
    ],
)
def test_bad_dialog_lines_are_refused(network, line):
    dialog(network, line)
    assert network.lines_to_game[-1] == "Bounty/Refused/4"
    network.pay.assert_not_called()


@pytest.mark.parametrize(
    "line", ["Ask/x/Fox/dolg/veteran/8/current/-/0", "Pay/", "Hack/1"]
)
def test_malformed_dialog_lines_are_dropped(network, line):
    dialog(network, line)
    assert network.lines_to_game == []
    assert network.sender.bounty.sent is None


def test_old_ask_number_cannot_pay(network):
    dialog(network, "Ask/1/Fox/dolg/veteran/8/current/-/0")
    dialog(network, "Pay/2")
    network.pay.assert_not_called()
    assert network.lines_to_game[-1] == "Bounty/Refused/2"


def test_closing_after_paying_still_pays(network):
    dialog(network, "Ask/5/Fox/dolg/veteran/8/current/-/0")
    handle_dialog_line(
        "Pay/5", state=network.sender, config=network.sender.test_config
    )
    # closed (or /bounty cancel) before the target answered
    handle_dialog_line(
        "Close/5", state=network.sender, config=network.sender.test_config
    )
    handle_bounty_command(
        "cancel", state=network.sender, config=network.sender.test_config
    )
    network.deliver("Wolf")
    network.pay.assert_called_once()


def test_closing_before_paying_drops_the_request(network):
    dialog(network, "Ask/5/Fox/dolg/veteran/8/current/-/0")
    dialog(network, "Close/5")
    assert network.sender.bounty.sent is None


def test_offer_with_a_bad_breakdown_is_ignored(network):
    dialog(network, "Ask/6/Fox/dolg/veteran/8/current/-/0")
    sent = network.sender.bounty.sent
    sent.contract_id = None
    network.lines_to_game.clear()
    for breakdown in ("1.00,2.00", "x" * 40, BREAKDOWN + ",1.00", ""):
        handle_incoming_ctcp(
            TARGET,
            f"SAICBOUNTY.OFFER 1/{sent.request_id}/abcdef/100/{breakdown}",
            state=network.sender,
            config=network.sender.test_config,
        )
    assert sent.contract_id is None
    assert network.lines_to_game == []


def test_flavour_for_both_sides(network):
    with patch.object(
        common,
        "load_by_key",
        return_value=["The $faction came for $target in $map."],
    ):
        bounty(network, "Fox duty veteran 8 map:Yantar")
        bounty(network, "confirm")
        contract = next(iter(network.target.bounty.store.open_contracts()))
        for _ in range(2):  # told once
            handle_game_status(
                f"Near/{contract.contract_id}",
                state=network.target,
                config=network.target.test_config,
            )
    # both in their game from a made-up stalker, never from PySAIC
    assert not any(text.startswith("The ") for text in network.notices)
    assert network.game_news == [
        ("Ivan of actor_dolg", "The Duty came for Fox in Yantar."),
        ("Petro of actor_dolg", "The Duty came for Fox in Cordon."),
    ]


def test_self_bounty_has_no_line_for_the_sender(network):
    network.sender.test_config.bounty_self_test = True
    with patch.object(common, "load_by_key", return_value=["The $faction."]):
        bounty(network, f"{network.sender.nick} duty novice 4")
        bounty(network, "confirm")
    assert any("accepted" in text for text in network.notices)
    assert "The Duty." not in network.notices
    assert network.game_news == []


def test_missing_flavour_file_is_quiet(network):
    with patch.object(common, "load_by_key", side_effect=OSError):
        assert protocol.flavour_line("dolg", "Fox", "l01_escape") is None


# ---------------------------------------------------------------------------
# the target's bounty rules
# ---------------------------------------------------------------------------


def set_rules(state, *conditions_per_rule, action="refuse"):
    state.test_config.bounty_rule_profiles = {
        "Mine": {
            "rules": [
                {
                    "action": action,
                    "conditions": [
                        {
                            "field": field,
                            "operator": operator,
                            "values": values,
                        }
                        for field, operator, values in conditions
                    ],
                }
                for conditions in conditions_per_rule
            ]
        }
    }
    state.test_config.bounty_rule_profile = "Mine"


def test_a_rule_refuses_with_a_vague_line(network):
    set_rules(network.target, [("map", "is", ["l01_escape"])])
    bounty(network, "Fox duty veteran")
    assert network.notices[-1] in protocol.REFUSALS
    assert not network.target.bounty.quotes
    # the NO carries nothing about why
    assert network.sender.bounty.sent is None


def test_rank_rule(network):
    set_rules(network.target, [("my_rank", "below", ["veteran"])])
    bounty(network, "Fox duty veteran")
    assert network.notices[-1] in protocol.REFUSALS
    network.target.player.rank = RankEnum.veteran
    network.target.bounty.last_quote_request.clear()
    bounty(network, "Fox duty veteran")
    assert network.sender.bounty.sent.contract_id is not None


def test_rule_set_between_price_and_confirm_refuses(network):
    bounty(network, "Fox duty alpha")
    set_rules(network.target, [("squad", "is", ["alpha"])])
    bounty(network, "confirm")
    network.pay.assert_not_called()
    assert not list(network.target.bounty.store.open_contracts())


def test_map_rules_go_to_the_game_and_stay_locked(network):
    set_rules(
        network.target,
        [("squad", "at_least", ["veteran"]), ("map", "is", ["l02_garbage"])],
        [("faction", "is", ["monolith"]), ("map", "is", ["zaton"])],
    )
    bounty(network, "Fox duty veteran next follow")
    bounty(network, "confirm")
    contract = next(iter(network.target.bounty.store.open_contracts()))
    assert contract.map_rules == "r&is:l02_garbage"
    assert network.lines_to_game[-1].endswith(
        "/0/60/1/r&is:l02_garbage/4/Wolf"
    )
    # later changes don't touch an accepted contract
    set_rules(network.target, [("map", "is", ["zaton"])])
    network.target.test_config.bounty_enabled = False
    assert contract.map_rules == "r&is:l02_garbage"


def test_one_squad_after_another(network):
    use_settings(
        network.target.test_config,
        all_at_once=False,
    )
    bounty(network, "Fox duty veteran")
    bounty(network, "confirm")
    assert network.lines_to_game[-1].endswith("/0/1/0/-/4/Wolf")


def test_next_squad_waits_for_the_gap(network, monkeypatch):
    use_settings(
        network.target.test_config,
        all_at_once=False,
        cooldown_minutes=0,
    )
    clock = [1_000_000.0]
    monkeypatch.setattr(time, "time", lambda: clock[0])

    def spawn_lines():
        return [line for line in network.lines_to_game if "/Spawn/" in line]

    for _ in range(2):
        bounty(network, "Fox duty veteran")
        bounty(network, "confirm")
        clock[0] += 5
    assert len(spawn_lines()) == 1, "the second one waits its turn"
    first = spawn_lines()[0].split("/")[2]
    handle_game_status(
        f"Wiped/{first}",
        state=network.target,
        config=network.target.test_config,
    )
    assert len(spawn_lines()) == 1, "60 second gap by default"
    clock[0] += 61
    protocol.dispatch_queued(
        state=network.target, config=network.target.test_config
    )
    assert len(spawn_lines()) == 2


def test_no_gap_sends_the_next_squad_right_away(network, monkeypatch):
    use_settings(
        network.target.test_config,
        all_at_once=False,
        next_squad_seconds=0,
        cooldown_minutes=0,
    )
    clock = [1_000_000.0]
    monkeypatch.setattr(time, "time", lambda: clock[0])
    for _ in range(2):
        bounty(network, "Fox duty veteran")
        bounty(network, "confirm")
        clock[0] += 5
    first = network.lines_to_game[0].split("/")[2]
    handle_game_status(
        f"Wiped/{first}",
        state=network.target,
        config=network.target.test_config,
    )
    assert len(network.lines_to_game) == 2


def test_a_queued_contract_is_not_refunded_while_others_hunt(
    network, monkeypatch
):
    use_settings(
        network.target.test_config,
        all_at_once=False,
        next_squad_seconds=0,
        cooldown_minutes=0,
    )
    clock = [1_000_000.0]
    monkeypatch.setattr(time, "time", lambda: clock[0])
    for _ in range(3):
        bounty(network, "Fox duty veteran")
        bounty(network, "confirm")
        clock[0] += 5
    # the first squad hunts for 50 minutes, the second for 50 more
    for _ in range(2):
        hunting = network.lines_to_game[-1].split("/")[2]
        for line in (f"Spawned/{hunting}/1/4", f"Despawned/{hunting}"):
            handle_game_status(
                line,
                state=network.target,
                config=network.target.test_config,
            )
            clock[0] += 50 * 60 if "Spawned" in line else 0
            protocol.expire_contracts(
                state=network.target, config=network.target.test_config
            )
    network.deliver("Fox")
    network.refund.assert_not_called()
    spawned = [line for line in network.lines_to_game if "/Spawn/" in line]
    assert len(spawned) == 3


@pytest.mark.parametrize("follow", ["", " follow"])
def test_a_squad_i_never_meet_does_not_hold_the_others_up_forever(
    network, monkeypatch, follow
):
    use_settings(network.target.test_config, all_at_once=False)
    clock = [1_000_000.0]
    monkeypatch.setattr(time, "time", lambda: clock[0])
    bounty(network, f"Fox duty veteran map:Yantar{follow}")
    bounty(network, "confirm")
    clock[0] += 60
    bounty(network, "Fox duty veteran")
    bounty(network, "confirm")
    ambush, waiting = network.target.bounty.store.open_contracts()
    clock[0] += 15 * 60 + 1
    protocol.expire_contracts(
        state=network.target, config=network.target.test_config
    )
    assert ambush.is_open == bool(follow)
    assert waiting.refund_due


def test_a_squad_gets_its_full_time_once_it_is_its_turn(network, monkeypatch):
    use_settings(network.target.test_config, all_at_once=False)
    clock = [1_000_000.0]
    monkeypatch.setattr(time, "time", lambda: clock[0])
    bounty(network, "Fox duty veteran map:Yantar")
    bounty(network, "confirm")
    clock[0] += 10 * 60
    bounty(network, "Fox duty veteran")
    bounty(network, "confirm")
    _, second = network.target.bounty.store.open_contracts()
    clock[0] += 5 * 60 + 1  # the ambush is called off now
    for sweep in (protocol.expire_contracts, protocol.dispatch_queued):
        sweep(state=network.target, config=network.target.test_config)
    assert second.status == ContractStatus.active
    clock[0] += 14 * 60
    protocol.expire_contracts(
        state=network.target, config=network.target.test_config
    )
    assert second.is_open


def test_accept_above_refuse(network):
    # only Alpha squads on Cordon: accept Alpha, then refuse Cordon
    rule_list = [
        {
            "action": "accept",
            "conditions": [
                {"field": "squad", "operator": "is", "values": ["alpha"]}
            ],
        },
        {
            "action": "refuse",
            "conditions": [
                {"field": "map", "operator": "is", "values": ["l01_escape"]}
            ],
        },
    ]
    network.target.test_config.bounty_rule_profiles = {
        "Mine": {"rules": rule_list}
    }
    network.target.test_config.bounty_rule_profile = "Mine"
    bounty(network, "Fox duty veteran")
    assert network.notices[-1] in protocol.REFUSALS
    network.target.bounty.last_quote_request.clear()
    bounty(network, "Fox duty alpha")
    assert network.sender.bounty.sent.contract_id is not None


def test_broken_rules_in_the_config_never_block(network):
    network.target.test_config.bounty_rule_profiles = {
        "Mine": {"rules": ["junk", 7], "settings": "junk"}
    }
    network.target.test_config.bounty_rule_profile = "Mine"
    bounty(network, "Fox duty veteran")
    assert network.sender.bounty.sent.contract_id is not None


def test_each_contract_keeps_its_rules_settings(network, monkeypatch):
    # Alpha squads one after another, everything else all at once
    slow = {"all_at_once": False, "next_squad_seconds": 300, "ttl_minutes": 9}
    network.target.test_config.bounty_rule_profiles = {
        "Mine": {
            "rules": [
                {
                    "action": "accept",
                    "conditions": [
                        {
                            "field": "squad",
                            "operator": "is",
                            "values": ["alpha"],
                        }
                    ],
                    "settings": slow,
                }
            ],
            "settings": {"cooldown_minutes": 0},
        }
    }
    network.target.test_config.bounty_rule_profile = "Mine"
    clock = [1_000_000.0]
    monkeypatch.setattr(time, "time", lambda: clock[0])
    for order in ("Fox duty veteran", "Fox duty alpha", "Fox duty veteran"):
        bounty(network, order)
        bounty(network, "confirm")
        clock[0] += 5
    spawns = [line for line in network.lines_to_game if "/Spawn/" in line]
    # the veterans went at once; the alpha waits until nothing hunts
    assert [line.split("/")[4] for line in spawns] == ["veteran", "veteran"]
    alpha = next(
        contract
        for contract in network.target.bounty.store.open_contracts()
        if contract.tier == "alpha"
    )
    assert (alpha.all_at_once, alpha.next_squad_seconds) == (False, 300)
    assert alpha.ttl_minutes == 9
    for line in spawns:
        handle_game_status(
            f"Wiped/{line.split('/')[2]}",
            state=network.target,
            config=network.target.test_config,
        )
    clock[0] += 5 * 60 + 1
    protocol.dispatch_queued(
        state=network.target, config=network.target.test_config
    )
    assert network.lines_to_game[-1].split("/")[4] == "alpha"
    assert "/1/0/-" in network.lines_to_game[-1]


def test_blocked_player_is_refused_and_their_address_kept(network):
    config = network.target.test_config
    config.bounty_rule_profiles = {
        "Mine": {"rules": [], "blocked": {"Wo*": []}}
    }
    config.bounty_rule_profile = "Mine"
    bounty(network, "Fox duty veteran")
    nobody_answers(network)
    assert network.notices[-1] in protocol.REFUSALS
    assert network.sender.bounty.sent is None
    assert config.bounty_rule_profiles["Mine"]["blocked"] == {
        "Wo*": ["u:wolfpc", "h:1.1.1.1"]
    }


def test_wave_size_goes_to_the_game(network):
    use_settings(network.target.test_config, wave_size=10)
    bounty(network, "Fox duty veteran 20")
    bounty(network, "confirm")
    assert network.lines_to_game[-1].endswith("/-/10/Wolf")


def test_who_can_attack(network):
    config = network.target.test_config
    config.bounty_rule_profiles = {
        "Mine": {"rules": [], "allowed": {"Bear": []}}
    }
    config.bounty_rule_profile = "Mine"
    bounty(network, "Fox duty veteran")
    nobody_answers(network)
    assert network.notices[-1] in protocol.REFUSALS
    network.target.bounty.last_quote_request.clear()
    config.bounty_rule_profiles["Mine"]["allowed"] = {"Wolf": []}
    bounty(network, "Fox duty veteran")
    assert network.sender.bounty.sent.contract_id is not None
    # the nick is now tied to the address it came from
    assert config.bounty_rule_profiles["Mine"]["allowed"] == {
        "Wolf": ["u:wolfpc", "h:1.1.1.1"]
    }


# ---------------------------------------------------------------------------
# mirror check and lock: only players who can be hunted can hunt
# ---------------------------------------------------------------------------


def sent_actions(network):
    return [
        ctcp.content.strip("\x01").split(" ")[0] for ctcp in network.outgoing
    ]


def test_sender_must_let_squads_come_after_them(network):
    network.sender.test_config.bounty_enabled = False
    bounty(network, "Fox duty veteran")
    assert "Only players who can be hunted" in network.notices[-1]
    assert network.outgoing == []
    assert network.sender.bounty.sent is None


def test_mirror_check_asks_the_sender_first(network):
    handle_bounty_command(
        "Fox duty veteran 8",
        state=network.sender,
        config=network.sender.test_config,
    )
    network.deliver("Wolf")  # QUOTE -> MIRROR -> MIRRORED -> OFFER
    assert network.sender.bounty.sent.contract_id is not None
    assert not network.target.bounty.mirrors
    assert len(network.target.bounty.mirror_ok) == 1


def test_default_protects_a_novice_from_any_sender(network):
    # the sender's own profile ("Open") takes anything, mine is Default
    network.target.test_config.bounty_rule_profiles = {}
    network.target.player.rank = RankEnum.novice
    for squad in ("advanced 5", "veteran 1", "alpha 4"):
        network.target.bounty.last_quote_request.clear()
        bounty(network, f"Fox duty {squad}")
        assert network.notices[-1] in protocol.REFUSALS
    network.target.bounty.last_quote_request.clear()
    bounty(network, "Fox duty advanced 4")
    assert network.sender.bounty.sent.contract_id is not None


@pytest.mark.parametrize("told", [True, False])
def test_default_sends_only_what_it_would_take(network, told):
    # a Novice with the Default rules against a Legend open to anything
    network.sender.test_config.bounty_rule_profiles = {}
    network.sender.player.rank = RankEnum.novice
    network.target.player.rank = RankEnum.legend
    for squad in ("advanced 5", "veteran 1"):
        network.target.bounty.last_quote_request.clear()
        # not told: a changed app that skips its own check
        check = sender_module.my_rules_take if told else lambda *_: True
        with patch.object(sender_module, "my_rules_take", check):
            bounty(network, f"Fox duty {squad}")
        if told:
            assert "your own bounty rules" in network.notices[-1]
        else:
            assert network.notices[-1] in protocol.REFUSALS
        assert network.sender.bounty.sent is None
    network.target.bounty.last_quote_request.clear()
    bounty(network, "Fox duty advanced 4")
    assert network.sender.bounty.sent.contract_id is not None


def test_own_rules_refuse_that_squad(network):
    network.sender.test_config.bounty_rule_profiles["Open"]["rules"] = [
        {
            "action": "refuse",
            "conditions": [
                {"field": "faction", "operator": "is", "values": ["dolg"]}
            ],
        }
    ]
    bounty(network, "Fox duty veteran")
    assert "your own bounty rules" in network.notices[-1]
    assert not network.target.bounty.quotes
    assert network.sender.bounty.sent is None


def test_mirror_refuses_a_sender_who_blocked_the_target(network):
    network.sender.test_config.bounty_rule_profiles["Open"]["blocked"] = {
        "Fox": []
    }
    bounty(network, "Fox duty veteran")
    assert network.notices[-1] in protocol.REFUSALS
    assert not network.target.bounty.quotes


def test_no_mirror_answer_after_cancel(network):
    bounty(network, "Fox duty veteran")
    bounty(network, "cancel")
    network.target.bounty.last_quote_request.clear()
    network.target.bounty.mirror_ok.clear()
    # turned off behind the app's back (a patched or edited config)
    network.sender.test_config.bounty_enabled = False
    handle_incoming_ctcp(
        TARGET,
        "SAICBOUNTY.MIRROR 1/m1/dolg/veteran/4/0",
        state=network.sender,
        config=network.sender.test_config,
    )
    assert network.outgoing == [], "not asking Fox now: no answer"


def test_a_yes_is_trusted_for_that_squad_for_a_while(network):
    bounty(network, "Fox duty veteran")
    bounty(network, "cancel")
    network.target.bounty.last_quote_request.clear()
    handle_bounty_command(
        "Fox duty veteran",
        state=network.sender,
        config=network.sender.test_config,
    )
    network.deliver("Wolf")
    assert network.sender.bounty.sent.contract_id is not None
    bounty(network, "cancel")
    network.target.bounty.last_quote_request.clear()
    handle_bounty_command(
        "Fox duty alpha",
        state=network.sender,
        config=network.sender.test_config,
    )
    assert sent_actions(network) == ["SAICBOUNTY.QUOTE"]
    network.deliver("Wolf")
    assert network.target.bounty.mirror_ok, "a new squad is asked again"


def test_mirror_is_answered_only_to_the_one_i_ask(network):
    handle_bounty_command(
        "Fox duty veteran",
        state=network.sender,
        config=network.sender.test_config,
    )
    network.outgoing.clear()
    stranger = IrcUser("Bear", "bearpc", "3.3.3.3")
    for author, squad in (
        (stranger, "dolg/veteran/4/0"),
        (TARGET, "dolg/alpha/4/0"),  # not the squad I asked for
        (TARGET, "dolg/veteran/99/0"),
        (TARGET, "zombied/veteran/4/0"),
    ):
        handle_incoming_ctcp(
            author,
            f"SAICBOUNTY.MIRROR 1/m1/{squad}",
            state=network.sender,
            config=network.sender.test_config,
        )
    assert network.outgoing == []


def test_mirrored_from_someone_else_is_ignored(network):
    handle_bounty_command(
        "Fox duty veteran",
        state=network.sender,
        config=network.sender.test_config,
    )
    ctcp = network.outgoing.pop(0)
    handle_incoming_ctcp(
        SENDER,
        ctcp.content.strip("\x01"),
        state=network.target,
        config=network.target.test_config,
    )
    (mirror_id,) = network.target.bounty.mirrors
    network.outgoing.clear()
    handle_incoming_ctcp(
        IrcUser("Wolf", "otherpc", "4.4.4.4"),
        f"SAICBOUNTY.MIRRORED 1/{mirror_id}/1",
        state=network.target,
        config=network.target.test_config,
    )
    assert network.outgoing == []
    assert mirror_id in network.target.bounty.mirrors


def test_sending_a_squad_watches_my_settings(network):
    before = time.time()
    bounty(network, "Fox duty veteran")
    bounty(network, "confirm")
    network.pay.assert_called_once()
    config = network.sender.test_config
    assert before + 15 * 60 <= config.bounty_watch_until
    assert config.bounty_watch_until <= time.time() + 15 * 60
    assert watched_seconds(config) > 14 * 60
    assert config.bounty_settings_when_sent == settings_fingerprint(config)
    assert not punished(config)
    assert not getattr(network.target.test_config, "bounty_watch_until", 0)


def _hide_after_sending(config, **changes):
    """I sent a squad, then changed my settings."""
    watch_my_settings(config)
    for name, value in changes.items():
        setattr(config, name, value)


def test_hiding_after_sending_takes_any_squad(network):
    target = network.target.test_config
    _hide_after_sending(target, bounty_enabled=False)
    target.bounty_rule_profiles["Open"]["blocked"] = {"Wo*": []}
    assert punished(target)
    bounty(network, "Fox duty veteran")
    assert network.sender.bounty.sent.price  # offered anyway
    bounty(network, "confirm")
    network.pay.assert_called_once()


def test_settings_changed_back_count_as_usual(network):
    target = network.target.test_config
    target.bounty_rule_profiles["Open"]["blocked"] = {"Wo*": []}
    _hide_after_sending(target, bounty_enabled=False)
    target.bounty_enabled = True
    assert not punished(target)
    bounty(network, "Fox duty veteran")
    assert network.sender.bounty.sent.price is None


def test_no_punishment_once_the_time_is_up(network):
    target = network.target.test_config
    _hide_after_sending(target, bounty_enabled=False)
    target.bounty_watch_until = time.time() - 1
    assert watched_seconds(target) == 0
    assert not punished(target)


def test_learned_addresses_are_no_change(network):
    target = network.target.test_config
    target.bounty_rule_profiles["Open"]["blocked"] = {"Bear": []}
    watch_my_settings(target)
    target.bounty_rule_profiles["Open"]["blocked"] = {"Bear": ["u:bear"]}
    assert not punished(target)


def test_changing_settings_before_the_accept_is_still_caught(network):
    sender = network.sender.test_config
    bounty(network, "Fox duty veteran")  # asked with my settings open
    sender.bounty_rule_profiles["Open"]["blocked"] = {"Fo*": []}
    bounty(network, "confirm")
    network.pay.assert_called_once()
    assert punished(sender)


def test_another_squad_keeps_the_punishment(network):
    sender = network.sender.test_config
    bounty(network, "Fox duty veteran")
    bounty(network, "confirm")
    sender.bounty_rule_profiles["Open"]["blocked"] = {"Bear": []}
    assert punished(sender)
    first = sender.bounty_settings_when_sent
    network.outgoing.clear()
    network.target.bounty.mirror_ok.clear()
    network.target.bounty.last_quote_request.clear()
    bounty(network, "Fox duty novice")
    bounty(network, "confirm")
    assert network.pay.call_count == 2
    assert sender.bounty_settings_when_sent == first
    assert punished(sender)


def test_refund_after_my_app_restarted(network):
    bounty(network, "Fox duty veteran")
    bounty(network, "confirm")
    contract = next(iter(network.target.bounty.store.open_contracts()))
    # restart: a fresh book reads what I paid for from disk
    network.sender.bounty = BountyBook(
        store_path=network.sender.bounty.store_path
    )
    assert contract.contract_id in network.sender.bounty.paid
    handle_game_status(
        f"Failed/{contract.contract_id}/create_failed",
        state=network.target,
        config=network.target.test_config,
    )
    network.deliver("Fox")
    network.refund.assert_called_once()
    # taken once, also after another restart
    network.sender.bounty = BountyBook(
        store_path=network.sender.bounty.store_path
    )
    assert contract.contract_id not in network.sender.bounty.paid


@pytest.mark.parametrize(
    "content",
    [
        "nope",
        "[]",
        '{"a/b": {"target": "Fox", "price": 5}}',
        '{"0123456789ab": {"target": "Fox", "price": -5}}',
        '{"0123456789ab": {"target": "a b", "price": 5}}',
        '{"0123456789ab": {"target": "Fox", "price": 5, "x": 1}}',
    ],
)
def test_broken_paid_file_is_dropped(tmp_path, content):
    path = tmp_path / "Wolf_paid.json"
    path.write_text(content, encoding="utf-8")
    assert BountyBook(store_path=tmp_path / "Wolf.json").paid == {}


def _confirmed_but_not_paid(network):
    """Wolf confirms; ACCEPTED reaches Wolf, but PAID never arrives."""
    bounty(network, "Fox duty veteran")
    handle_bounty_command(
        "confirm", state=network.sender, config=network.sender.test_config
    )
    confirm = network.outgoing.pop(0)
    handle_incoming_ctcp(
        SENDER,
        confirm.content.strip("\x01"),
        state=network.target,
        config=network.target.test_config,
    )
    network.outgoing.clear()
    return only_contract(network)


def test_no_squad_before_the_sender_says_it_paid(network, monkeypatch):
    contract = _confirmed_but_not_paid(network)
    assert not contract.paid
    assert network.lines_to_game == []
    # someone else saying PAID doesn't count
    handle_incoming_ctcp(
        IrcUser("Wolf", "otherpc", "4.4.4.4"),
        f"SAICBOUNTY.PAID 1/{contract.contract_id}",
        state=network.target,
        config=network.target.test_config,
    )
    assert network.lines_to_game == []
    later = contract.created_at + 61
    monkeypatch.setattr(time, "time", lambda: later)
    protocol.expire_contracts(
        state=network.target, config=network.target.test_config
    )
    assert contract.status == ContractStatus.cancelled
    assert contract.refund_due  # in case they paid and PAID got lost
    # a late PAID changes nothing
    handle_incoming_ctcp(
        SENDER,
        f"SAICBOUNTY.PAID 1/{contract.contract_id}",
        state=network.target,
        config=network.target.test_config,
    )
    assert network.lines_to_game == []


def test_paid_sends_the_squad(network):
    contract = _confirmed_but_not_paid(network)
    handle_incoming_ctcp(
        SENDER,
        f"SAICBOUNTY.PAID 1/{contract.contract_id}",
        state=network.target,
        config=network.target.test_config,
    )
    assert contract.paid
    assert contract.status == ContractStatus.active
    assert len(network.lines_to_game) == 1


def test_contracts_saved_before_paid_existed_count_as_paid():
    data = {
        "contract_id": "abc123",
        "sender_nick": "Wolf",
        "sender_user": "wolfpc",
        "faction": "dolg",
        "tier": "veteran",
        "size": 4,
        "mode": "current",
        "map_id": "l01_escape",
        "price": 1000,
        "status": "accepted",
    }
    assert BountyContract.from_json(data).paid
    assert not BountyContract.from_json({**data, "paid": False}).paid


def _failed(network):
    bounty(network, "Fox duty veteran")
    bounty(network, "confirm")
    contract = only_contract(network)
    handle_game_status(
        f"Failed/{contract.contract_id}/create_failed",
        state=network.target,
        config=network.target.test_config,
    )
    return contract


def test_refund_is_resent_until_the_sender_got_it(network, monkeypatch):
    contract = _failed(network)
    refund = network.outgoing.pop(0)  # lost on the way
    assert "REFUND" in refund.content
    assert contract.refund_due
    protocol.send_due_refunds(network.target)
    assert network.outgoing == []  # not again within a minute
    later = time.time() + 61
    monkeypatch.setattr(time, "time", lambda: later)
    protocol.send_due_refunds(network.target)
    network.deliver("Fox")
    network.refund.assert_called_once()
    assert not contract.refund_due
    later += 61
    protocol.send_due_refunds(network.target)
    assert network.outgoing == []


def test_refund_finds_the_sender_under_a_new_nick(network):
    network.target.chat_users.pop("Wolf")
    bounty(network, "Fox duty veteran")
    bounty(network, "confirm")
    contract = only_contract(network)
    network.target.chat_users["Wolfie"] = ChatUser(
        "Wolfie", irc_user=IrcUser("Wolfie", SENDER.user, SENDER.host)
    )
    handle_game_status(
        f"Failed/{contract.contract_id}/create_failed",
        state=network.target,
        config=network.target.test_config,
    )
    (refund,) = network.outgoing
    assert refund.target == "Wolfie"


def test_a_faked_irc_user_does_not_get_the_refund(network):
    paid_by = IrcUser("Wolf", SENDER.user, SENDER.host)
    faker = IrcUser("Mallory", SENDER.user, "6.6.6.6")
    for name, irc_user in (("Mallory", faker), ("Wolf", paid_by)):
        network.target.chat_users.pop(name, None)
        network.target.chat_users[name] = ChatUser(name, irc_user=irc_user)
    _failed(network)
    (refund,) = network.outgoing
    assert refund.target == "Wolf"


def test_refunded_from_someone_else_is_ignored(network):
    contract = _failed(network)
    network.outgoing.clear()
    handle_incoming_ctcp(
        IrcUser("Wolf", "otherpc", "4.4.4.4"),
        f"SAICBOUNTY.REFUNDED 1/{contract.contract_id}",
        state=network.target,
        config=network.target.test_config,
    )
    assert contract.refund_due


def test_target_under_a_new_nick_can_still_refund(network):
    contract = _failed(network)
    network.outgoing.clear()
    handle_incoming_ctcp(
        IrcUser("Foxy", TARGET.user, TARGET.host),
        f"SAICBOUNTY.REFUND 1/{contract.contract_id}/{contract.price}",
        state=network.sender,
        config=network.sender.test_config,
    )
    network.refund.assert_called_once()
    # someone else on the old nick gets nothing
    handle_incoming_ctcp(
        IrcUser("Fox", "otherpc", "4.4.4.4"),
        f"SAICBOUNTY.REFUND 1/{contract.contract_id}/{contract.price}",
        state=network.sender,
        config=network.sender.test_config,
    )
    network.refund.assert_called_once()


def test_unknown_refund_is_answered_but_pays_nothing(network):
    handle_incoming_ctcp(
        TARGET,
        "SAICBOUNTY.REFUND 1/abc123/5000",
        state=network.sender,
        config=network.sender.test_config,
    )
    network.refund.assert_not_called()
    (answer,) = network.outgoing
    assert "REFUNDED 1/abc123" in answer.content


def test_a_kill_ends_the_contract(network):
    bounty(network, "Fox duty veteran follow")
    bounty(network, "confirm")
    contract = only_contract(network)
    network.notices.clear()
    handle_game_status(
        f"Killed/{contract.contract_id}",
        state=network.target,
        config=network.target.test_config,
    )
    assert network.notices == []  # nothing from PySAIC for the target
    target_module.tell_death_news(network.target)  # the save is loaded
    assert network.local_chat == [
        "Petro of actor_dolg☻actor_dolg☺"
        "They got you. Wolf paid for that squad."
    ]
    network.deliver("Fox")
    assert network.notices == ["Your bounty on Fox: the squad got them."]
    # over even with Follow: loading a save made with hunters around must
    # not start it again, and wiping them out then pays nothing
    assert contract.status == ContractStatus.finished
    news = len(network.game_news)
    network.notices.clear()
    handle_game_status(
        f"Wiped/{contract.contract_id}",
        state=network.target,
        config=network.target.test_config,
    )
    network.deliver("Fox")
    assert network.notices == []
    assert len(network.game_news) == news
    # a game that still has the squad is told to call it off
    network.lines_to_game.clear()
    handle_game_status(
        f"Alive/{contract.contract_id}/4/8",
        state=network.target,
        config=network.target.test_config,
    )
    assert network.lines_to_game == [f"Bounty/Cancel/{contract.contract_id}"]


def test_a_squad_killed_by_others_pays_me_nothing(network):
    bounty(network, "Fox duty veteran")
    bounty(network, "confirm")
    contract = only_contract(network)
    network.notices.clear()
    network.game_news.clear()
    handle_game_status(
        f"DiedOnTheWay/{contract.contract_id}",
        state=network.target,
        config=network.target.test_config,
    )
    assert contract.status == ContractStatus.finished
    target_module.pay_due_rewards(network.target)
    assert network.game_news == []
    pay_rewards(network)
    network.refund.assert_not_called()  # neither a bounty nor a refund
    # but I hear who paid
    ((_, message),) = network.game_news
    assert "Wolf" in message and "$" not in message
    pay_rewards(network)  # only once
    assert len(network.game_news) == 1
    network.deliver("Fox")
    assert network.notices == [
        "Your bounty on Fox: the squad died on the way."
    ]


def test_who_paid_is_told_once_the_game_is_back(network):
    bounty(network, "Fox duty veteran")
    bounty(network, "confirm")
    contract = only_contract(network)
    network.game_news.clear()  # the sender's own line
    handle_game_status(
        f"DiedOnTheWay/{contract.contract_id}",
        state=network.target,
        config=network.target.test_config,
    )
    network.target.game_transport = None  # a new app, no game yet
    pay_rewards(network)
    assert network.game_news == []
    network.target.game_transport = Mock()
    pay_rewards(network)
    assert len(network.game_news) == 1


def test_a_squad_that_came_second_is_over_too(network):
    bounty(network, "Fox duty veteran")
    bounty(network, "confirm")
    contract = only_contract(network)
    network.notices.clear()
    handle_game_status(
        f"KilledByOther/{contract.contract_id}",
        state=network.target,
        config=network.target.test_config,
    )
    assert contract.status == ContractStatus.finished
    assert not contract.refund_due and not contract.reward_at
    target_module.tell_death_news(network.target)  # the save is loaded
    assert network.local_chat == [
        "Petro of actor_dolg☻actor_dolg☺"
        "Someone else got you first. Wolf paid for our squad."
    ]
    network.deliver("Fox")
    assert network.notices == [
        "Your bounty on Fox: somebody else got them first."
    ]
    assert network.sender.bounty.paid[contract.contract_id].finished
    network.refund.assert_not_called()


@pytest.mark.parametrize("revived", [False, True])
def test_who_paid_is_told_once_after_the_save_is_loaded(network, revived):
    bounty(network, "Fox duty veteran")
    bounty(network, "confirm")
    contract = only_contract(network)
    handle_game_status(
        f"Killed/{contract.contract_id}",
        state=network.target,
        config=network.target.test_config,
    )
    assert network.local_chat == []  # I'm on the death screen
    if revived:  # by a mod, without a load: the squad leaves a bit later
        handle_game_status(
            f"Despawned/{contract.contract_id}",
            state=network.target,
            config=network.target.test_config,
        )
        assert len(network.local_chat) == 1
    target_module.tell_death_news(network.target)  # the game is back
    assert len(network.local_chat) == 1


def test_active_squads_are_sent_again_after_the_game_reconnects(network):
    bounty(network, "Fox duty veteran")
    bounty(network, "confirm")
    contract = only_contract(network)
    assert contract.status == ContractStatus.active
    network.lines_to_game.clear()
    protocol.target.resend_active_contracts(network.target)
    (line,) = network.lines_to_game
    assert line.startswith(f"Bounty/Spawn/{contract.contract_id}/dolg/")
    # over by now: never sent again
    handle_game_status(
        f"Killed/{contract.contract_id}",
        state=network.target,
        config=network.target.test_config,
    )
    network.lines_to_game.clear()
    protocol.target.resend_active_contracts(network.target)
    assert network.lines_to_game == []


def test_the_target_learns_who_paid_only_at_the_end(network):
    bounty(network, "Fox duty veteran")
    bounty(network, "confirm")
    contract = only_contract(network)
    network.game_news.clear()  # the sender's own line
    network.notices.clear()
    handle_game_status(
        f"Near/{contract.contract_id}",
        state=network.target,
        config=network.target.test_config,
    )
    handle_game_status(
        f"Wiped/{contract.contract_id}",
        state=network.target,
        config=network.target.test_config,
    )
    # nothing says that the last hunter is dead
    ((arrival_author, arrival),) = network.game_news
    assert arrival_author == "Petro of actor_dolg"
    assert "Wolf" not in arrival
    target_module.pay_due_rewards(network.target)
    assert len(network.game_news) == 1

    pay_rewards(network)
    payer, message = network.game_news[-1]
    assert payer.startswith("Petro of actor_")
    assert "Wolf" in message and "$" not in message
    assert network.refund.call_args.args[0] == payer
    assert network.notices == []
    pay_rewards(network)  # only once
    network.refund.assert_called_once()


def test_opening_the_pda_of_a_dead_squad_pays_at_once(network):
    bounty(network, "Fox duty veteran")
    bounty(network, "confirm")
    contract = only_contract(network)
    network.game_news.clear()  # the sender's own line
    for line in ("Wiped/{}", "PdaOpened/{}/Petro Wolk", "PdaOpened/{}/Petro"):
        handle_game_status(
            line.format(contract.contract_id),
            state=network.target,
            config=network.target.test_config,
        )
    pay_rewards(network)
    network.refund.assert_called_once()  # opening it again pays nothing
    assert network.refund.call_args.args[0] == "Petro Wolk's PDA"
    assert network.refund.call_args.args[3] == str(contract.price)
    assert network.game_news == []


def test_the_pda_of_a_squad_killed_by_others_has_no_money(network):
    bounty(network, "Fox duty veteran")
    bounty(network, "confirm")
    contract = only_contract(network)
    network.game_news.clear()  # the sender's own line
    for line in ("DiedOnTheWay/{}", "PdaOpened/{}/Petro Wolk"):
        handle_game_status(
            line.format(contract.contract_id),
            state=network.target,
            config=network.target.test_config,
        )
    pay_rewards(network)
    network.refund.assert_not_called()
    assert network.game_news == []


def test_a_pda_opened_too_early_pays_when_the_squad_is_dead(network):
    bounty(network, "Fox duty veteran")
    bounty(network, "confirm")
    contract = only_contract(network)
    network.game_news.clear()  # the sender's own line
    for line in ("PdaOpened/{}/Petro Wolk", "Wiped/{}"):
        handle_game_status(
            line.format(contract.contract_id),
            state=network.target,
            config=network.target.test_config,
        )
        target_module.pay_due_rewards(network.target)
        # not at once: it would tell me that the last one is dead
        network.refund.assert_not_called()
    # a new app reads it from the file
    network.target.bounty = BountyBook(
        store_path=network.target.bounty.store_path
    )
    network.target.bounty.store.load()
    pay_rewards(network)
    network.refund.assert_called_once()
    assert network.refund.call_args.args[0] == "Petro Wolk's PDA"
    assert network.game_news == []


def test_the_reward_waits_for_the_game_and_survives_a_restart(network):
    bounty(network, "Fox duty veteran")
    bounty(network, "confirm")
    contract = only_contract(network)
    network.game_news.clear()  # the sender's own line
    handle_game_status(
        f"Wiped/{contract.contract_id}",
        state=network.target,
        config=network.target.test_config,
    )
    low, high = target_module.PAYOUT_DELAY_SECONDS
    assert low - 1 <= contract.reward_at - time.time() <= high
    # a new app reads it from the file
    network.target.bounty = BountyBook(
        store_path=network.target.bounty.store_path
    )
    network.target.bounty.store.load()
    network.target.game_away_since = datetime.now()  # loading a save
    pay_rewards(network)
    network.refund.assert_not_called()
    network.target.game_away_since = None
    network.refund.return_value = False  # the game isn't connected
    pay_rewards(network)
    assert network.game_news == []
    network.refund.return_value = True
    pay_rewards(network)
    assert len(network.game_news) == 1
    pay_rewards(network)
    assert network.refund.call_count == 2


def test_the_squad_is_news_only_a_while_after_it_got_close(network):
    bounty(network, "Fox duty veteran 8")
    bounty(network, "confirm")
    contract = only_contract(network)
    network.game_news.clear()  # the sender's own line
    waiting = []

    def game_says(line):
        handle_game_status(
            line.format(contract.contract_id),
            state=network.target,
            config=network.target.test_config,
        )

    with patch.object(
        target_module,
        "_later",
        side_effect=lambda seconds, callback, *args: waiting.append(
            (seconds, callback, args)
        ),
    ):
        game_says("Spawned/{}/1/4")
        game_says("Spawned/{}/2/4")
        assert waiting == []
        game_says("Near/{}")
        game_says("Near/{}")  # after loading an older save: no second message
    ((seconds, callback, args),) = waiting
    assert 60 <= seconds <= 90
    assert network.game_news == []
    callback(*args)
    assert len(network.game_news) == 1
    # dead before the message was due: nobody talks about it any more
    handle_game_status(
        f"Wiped/{contract.contract_id}",
        state=network.target,
        config=network.target.test_config,
    )
    callback(*args)
    assert len(network.game_news) == 1


def test_pda_notes_go_to_the_game_when_the_squad_arrives(network):
    bounty(network, "Fox duty veteran")
    bounty(network, "confirm")
    contract = only_contract(network)
    network.lines_to_game.clear()
    prefix = f"Bounty/Note/{contract.contract_id}/"

    def spawned(wave):
        handle_game_status(
            f"Spawned/{contract.contract_id}/{wave}/4",
            state=network.target,
            config=network.target.test_config,
        )
        notes = [
            line for line in network.lines_to_game if line.startswith(prefix)
        ]
        network.lines_to_game.clear()
        return notes

    notes = spawned(1)
    assert len(notes) == 4
    assert spawned(2) == []  # only with the first wave
    # a Follow squad on my new map: new notes name it
    network.target.player.location = LocationEnum.l08_yantar
    with patch.object(
        target_module.BountyNoteUseCase,
        "notes",
        lambda use_case: [use_case.values["map"]],
    ):
        assert spawned(1) == [prefix + "Yantar"]
    # every one names who paid and who is hunted
    assert all("Wolf" in note and "Fox" in note for note in notes)
    assert not any("$" in note for note in notes)


def test_a_broken_sender_nick_is_left_off_the_spawn_line(network):
    bounty(network, "Fox duty veteran")
    bounty(network, "confirm")
    contract = only_contract(network)
    contract.status = ContractStatus.accepted  # as if not sent yet
    contract.sender_nick = "Wo/lf"  # e.g. an edited contracts file
    network.lines_to_game.clear()
    protocol.dispatch_queued(
        state=network.target, config=network.target.test_config
    )
    (line,) = network.lines_to_game
    assert line.endswith("/-/4")


def test_news_lines_have_no_empty_field(network):
    # the game script reads nine fields: an empty one crashed the game
    lines = []
    with patch.object(
        game_controller,
        "add_channel_message_to_game",
        side_effect=lambda **line: lines.append(line),
    ):
        contract = contract_from(
            network, "Bear", "bandit novice 4 current - 0"
        )
        for status in ("Near/{}", "Wiped/{}"):
            handle_game_status(
                status.format(contract.contract_id),
                state=network.target,
                config=network.target.test_config,
            )
        pay_rewards(network)
    assert len(lines) == 2
    assert all(value for line in lines for value in line.values())


@pytest.mark.parametrize("debug", [True, False])
def test_squad_status_lines_are_for_debug_only(network, debug):
    queue = AsyncMock()
    with (
        patch.object(handlers, "DEBUG", debug),
        patch.object(protocol, "handle_game_status"),
    ):
        asyncio.run(
            handlers._handle_bounty(
                "Wiped/abc", None, queue, None, network.target
            )
        )
    assert queue.put.await_count == int(debug)


def lose_the_payment(network):
    """My app paid, but PAID never reached the target."""
    bounty(network, "Fox duty veteran")
    handle_bounty_command(
        "confirm", state=network.sender, config=network.sender.test_config
    )
    confirm = network.outgoing.pop()
    for author, state, content in (
        (SENDER, network.target, confirm.content.strip("\x01")),
        (TARGET, network.sender, None),
    ):
        handle_incoming_ctcp(
            author,
            content or network.outgoing.pop().content.strip("\x01"),
            state=state,
            config=state.test_config,
        )
    assert "PAID" in network.outgoing.pop().content
    return only_contract(network)


def test_money_comes_back_when_the_target_never_heard_i_paid(
    network, monkeypatch
):
    contract = lose_the_payment(network)
    assert contract.contract_id in network.sender.bounty.paid
    later = contract.created_at + common.PAY_SECONDS + 1
    monkeypatch.setattr(time, "time", lambda: later)
    protocol.expire_contracts(
        state=network.target, config=network.target.test_config
    )
    protocol.send_due_refunds(network.target)
    network.deliver("Fox")
    network.refund.assert_called_once()
    assert not contract.refund_due  # REFUNDED came back


def test_nobody_is_refunded_money_they_never_paid(network, monkeypatch):
    contract = lose_the_payment(network)
    network.sender.bounty.paid.clear()
    later = contract.created_at + common.PAY_SECONDS + 1
    monkeypatch.setattr(time, "time", lambda: later)
    protocol.expire_contracts(
        state=network.target, config=network.target.test_config
    )
    protocol.send_due_refunds(network.target)
    network.deliver("Fox")
    network.refund.assert_not_called()
    assert not contract.refund_due


def test_unanswered_refunds_cannot_fill_my_chat_line(network):
    network.target.test_config.bounty_rule_profiles["Open"]["settings"] = {
        "max_hunters": 60
    }
    for number in range(10):
        contract = contract_from(
            network, f"Flood{number}", "dolg/novice/1/current/-/0"
        )
        network.target.chat_users[f"Flood{number}"] = ChatUser(
            f"Flood{number}"
        )
        network.target.bounty.store.set_status(
            contract.contract_id, ContractStatus.cancelled, refund_due=True
        )
    network.outgoing.clear()
    asked = set()
    for _ in range(4):
        protocol.send_due_refunds(network.target)
        assert len(network.outgoing) <= target_module.MAX_REFUNDS_AT_ONCE
        asked |= {ctcp.target for ctcp in network.outgoing}
        network.outgoing.clear()
    assert len(asked) == 10  # everyone gets a turn


def test_i_must_still_have_the_money_when_it_is_accepted(network):
    bounty(network, "Fox duty veteran")
    handle_bounty_command(
        "confirm", state=network.sender, config=network.sender.test_config
    )
    network.sender.player.money = 5  # spent since I confirmed
    network.deliver("Wolf")
    network.pay.assert_not_called()
    assert network.sender.bounty.paid == {}
    assert not list(network.target.bounty.store.open_contracts())


def test_news_reach_a_sender_who_changed_nick(network):
    bounty(network, "Fox duty veteran")
    bounty(network, "confirm")
    contract = only_contract(network)
    del network.target.chat_users["Wolf"]
    network.target.chat_users["Timber"] = ChatUser(
        "Timber", irc_user=IrcUser("Timber", "wolfpc", "1.1.1.1")
    )
    handle_game_status(
        f"Wiped/{contract.contract_id}",
        state=network.target,
        config=network.target.test_config,
    )
    assert [ctcp.target for ctcp in network.outgoing] == ["Timber"]


def test_no_refund_for_a_squad_that_arrived_while_i_was_afk(
    network, monkeypatch
):
    bounty(network, "Fox duty veteran")
    bounty(network, "confirm")
    contract = only_contract(network)
    # Spawned was lost, the game only says again who is still alive
    handle_game_status(
        f"Alive/{contract.contract_id}/3/4",
        state=network.target,
        config=network.target.test_config,
    )
    later = contract.created_at + 61 * 60
    monkeypatch.setattr(time, "time", lambda: later)
    protocol.expire_contracts(
        state=network.target, config=network.target.test_config
    )
    assert contract.is_open and not contract.refund_due


def test_a_death_report_does_not_hold_up_the_game_lines(network, monkeypatch):
    monkeypatch.setattr(game_module, "randint", lambda low, high: 30)
    death = game_module.PlayerDiedUseCase(
        Mock(death_reports=True), Mock(), AsyncMock(), AsyncMock()
    )
    with patch.object(game_module, "DeathMessageUseCase"):
        asyncio.run(asyncio.wait_for(death.execute(network.target), 1))
