"""
Trade protocol safety: offer fingerprint on ACCEPT/COMMIT, lifecycle
(partner leaving, nick changes, busy), input validation, MODIFY chunking
and item delivery when the game socket is down.
"""

from types import SimpleNamespace
from unittest.mock import Mock, patch

import inject
import pytest

from pysaic.controllers import game as game_controller
from pysaic.entities import ChatUser, OutgoingCTCP, OutgoingQueue
from pysaic.use_cases.trade import MODIFY_CHUNK_MAX_CHARS, TradeUseCase

GAME_FUNCTIONS = (
    "send_trade_open_to_game",
    "send_trade_check_to_game",
    "send_trade_check_failed_to_game",
    "send_trade_partner_add_to_game",
    "send_trade_partner_del_to_game",
    "send_trade_partner_accept_to_game",
    "send_trade_partner_finalize_to_game",
    "send_trade_reset_accept_to_game",
    "send_trade_success_to_game",
    "send_trade_abort_to_game",
    "add_item_to_inventory",
)


@pytest.fixture
def game():
    """All Python -> game socket calls of the trade use case, mocked."""
    mocks = {name: Mock(return_value=True) for name in GAME_FUNCTIONS}
    patchers = [
        patch.object(game_controller, name, mock)
        for name, mock in mocks.items()
    ]
    for patcher in patchers:
        patcher.start()
    yield SimpleNamespace(**mocks)
    for patcher in patchers:
        patcher.stop()


class Side:
    """One player's PySAIC: its own state and queues."""

    def __init__(self, nick, partner):
        self.nick = nick
        self.state = SimpleNamespace(
            nick=nick,
            is_game_running=True,
            chat_users={partner: ChatUser(partner, in_game=True)},
            trade=None,
            pending_incoming_trades={},
            pending_outgoing_trades={},
            trade_version_notices={},
            pending_trade_deliveries=[],
            clean_expired_trades=lambda: None,
        )
        self.incoming = Mock()
        self.outgoing = Mock()

    def kwargs(self):
        return dict(
            state=self.state,
            incoming_queue=self.incoming,
            outgoing_queue=self.outgoing,
        )

    def sent_ctcps(self):
        return [
            c.args[0]
            for c in self.outgoing.put_nowait.call_args_list
            if isinstance(c.args[0], OutgoingCTCP)
        ]

    def take_ctcps(self):
        ctcps = self.sent_ctcps()
        self.outgoing.reset_mock()
        return [(c.target, c.content.strip("\x01")) for c in ctcps]

    def receive(self, author, content):
        TradeUseCase.handle_incoming_ctcp(author, content, **self.kwargs())

    def game_add(self, ref_id, item_id, amount="1", cond="1.00", extra=""):
        TradeUseCase.handle_game_add_item(
            f"{self.state.trade.session_id}/{ref_id}/{item_id}/{amount}/single/{cond}{extra}",
            **self.kwargs(),
        )

    def game_accept(self):
        TradeUseCase.handle_game_accept(
            self.state.trade.session_id, **self.kwargs()
        )

    def game_finalize(self):
        TradeUseCase.handle_game_verify_result(
            f"{self.state.trade.session_id}/1", **self.kwargs()
        )


def deliver(sender: Side, receiver: Side, game=None):
    """Delivers sender's queued CTCPs; answers game checks with OK."""
    for target, content in sender.take_ctcps():
        assert target.lower() == receiver.nick.lower()
        receiver.receive(sender.nick, content)
        if game is not None:
            # our game answers every section check with "exists"
            for call in game.send_trade_check_to_game.call_args_list:
                session_id, ref_id = call.args[0], call.args[1]
                TradeUseCase.handle_game_check_result(
                    f"{session_id}/{ref_id}/1",
                    state=receiver.state,
                    outgoing_queue=receiver.outgoing,
                )
            game.send_trade_check_to_game.reset_mock()


def pump(a: Side, b: Side, game):
    for _ in range(10):
        if not (a.sent_ctcps() or b.sent_ctcps()):
            return
        deliver(a, b, game)
        deliver(b, a, game)
    raise AssertionError("messages kept bouncing")


@pytest.fixture
def sides(game):
    a, b = Side("Actor_A", "Actor_B"), Side("Actor_B", "Actor_A")
    TradeUseCase.initiate_trade("Actor_B", **a.kwargs())
    deliver(a, b)
    TradeUseCase.initiate_trade("Actor_A", **b.kwargs())
    deliver(b, a)
    assert a.state.trade and b.state.trade
    return a, b


def test_full_trade_both_sides_agree_and_swap(sides, game):
    a, b = sides
    a.game_add("1", "beer", amount="3")
    b.game_add(
        "1",
        "wpn_ak74",
        cond="0.85",
        extra="/barrel:0.65:1|bolt:0.9:1/up_a:1|up_b:1/s:wpn_addon_scope",
    )
    pump(a, b, game)

    assert TradeUseCase._offer_hash(a.state.trade) == (
        TradeUseCase._offer_hash(b.state.trade)
    )

    a.game_accept()
    b.game_accept()
    pump(a, b, game)
    a.game_finalize()
    b.game_finalize()
    pump(a, b, game)

    assert a.state.trade is None and b.state.trade is None
    spawned = [
        c.kwargs["item_id"] for c in game.add_item_to_inventory.call_args_list
    ]
    assert sorted(spawned) == ["beer", "wpn_ak74"]


def test_stale_commit_after_offer_change_is_not_applied(sides, game):
    a, b = sides
    a.game_add("1", "beer")
    pump(a, b, game)
    a.game_accept()
    b.game_accept()
    pump(a, b, game)

    # A finalizes, but before A's COMMIT arrives B changes the offer
    a.game_finalize()
    b.game_add("1", "vodka")
    commit_from_a = a.take_ctcps()
    deliver(b, a, game)  # A learns about B's new item (CHECK)
    for _target, content in commit_from_a:
        b.receive("Actor_A", content)

    pump(a, b, game)
    b.game_finalize()  # B can't finalize: acceptance was reset
    pump(a, b, game)

    game.add_item_to_inventory.assert_not_called()
    assert a.state.trade is not None and b.state.trade is not None
    assert not (a.state.trade.my_accepted or b.state.trade.my_accepted)


def test_stale_accept_is_rejected_and_resets_both(sides, game):
    a, b = sides
    a.game_add("1", "beer")
    pump(a, b, game)
    b.game_accept()
    accept = b.take_ctcps()
    a.game_add("2", "vodka")  # A's offer changes while B's ACCEPT travels
    for _, content in accept:
        a.receive("Actor_B", content)

    assert a.state.trade.partner_accepted is False
    unlock = [c for c in a.sent_ctcps() if "SAICTRADE.UNLOCK" in c.content]
    assert unlock
    pump(a, b, game)
    assert b.state.trade.my_accepted is False


def test_accept_blocked_while_items_in_flight(sides, game):
    a, b = sides
    a.game_add("1", "beer")  # CHECK sent, no answer yet
    a.game_accept()
    assert a.state.trade.my_accepted is False
    assert not [c for _, c in a.take_ctcps() if "ACCEPT" in c]


def test_commit_without_acceptance_is_ignored(sides, game):
    a, b = sides
    a.receive("Actor_B", "SAICTRADE.COMMIT 2/" + a.state.trade.session_id)
    assert a.state.trade.partner_finalized is False


def test_offer_change_after_finalize_aborts(sides, game):
    a, b = sides
    pump(a, b, game)
    a.game_accept()
    b.game_accept()
    pump(a, b, game)
    a.game_finalize()
    a.game_add("1", "beer")
    assert a.state.trade is None
    game.send_trade_abort_to_game.assert_called()


def test_accept_req_while_busy_gets_cancel(sides, game):
    a, _ = sides
    a.receive("Actor_C", "SAICTRADE.ACCEPT_REQ 2/BEEF")
    assert a.state.trade.partner_nick == "Actor_B"
    sent = a.take_ctcps()
    assert sent == [("Actor_C", "SAICTRADE.CANCEL 2/BEEF/trade_aborted")]


def test_accept_req_without_request_gets_cancel(game):
    a = Side("Actor_A", "Actor_B")
    a.receive("Actor_B", "SAICTRADE.ACCEPT_REQ 2/BEEF")
    assert a.state.trade is None
    assert a.take_ctcps() == [
        ("Actor_B", "SAICTRADE.CANCEL 2/BEEF/trade_aborted")
    ]


def test_cancel_from_someone_else_is_ignored(sides, game):
    a, _ = sides
    session_id = a.state.trade.session_id
    a.receive("Mallory", f"SAICTRADE.CANCEL 2/{session_id}/user_cancelled")
    assert a.state.trade is not None


def test_partner_nick_case_does_not_matter(sides, game):
    a, _ = sides
    session_id = a.state.trade.session_id
    a.receive("actor_b", f"SAICTRADE.CANCEL 2/{session_id}/user_cancelled")
    assert a.state.trade is None


def test_partner_leaving_aborts_trade(sides, game):
    a, _ = sides
    TradeUseCase.handle_user_left("Actor_B", state=a.state)
    assert a.state.trade is None
    game.send_trade_abort_to_game.assert_called()


def test_partner_rename_keeps_trade(sides, game):
    a, _ = sides
    session_id = a.state.trade.session_id
    TradeUseCase.handle_user_renamed("Actor_B", "Actor_B2", state=a.state)
    a.receive("Actor_B2", f"SAICTRADE.CANCEL 2/{session_id}/user_cancelled")
    assert a.state.trade is None


def test_lost_server_connection_ends_trade_locally(sides, game):
    a, _ = sides
    TradeUseCase.handle_lost_server_connection(state=a.state)
    assert a.state.trade is None
    assert a.sent_ctcps() == []


def test_new_session_voids_other_outgoing_requests(game):
    a = Side("Actor_A", "Actor_B")
    a.state.chat_users["Actor_C"] = ChatUser("Actor_C", in_game=True)
    TradeUseCase.initiate_trade("Actor_B", **a.kwargs())
    TradeUseCase.initiate_trade("Actor_C", **a.kwargs())
    session_b = a.state.pending_outgoing_trades["Actor_B"][0]
    session_c = a.state.pending_outgoing_trades["Actor_C"][0]
    a.take_ctcps()

    a.receive("Actor_B", f"SAICTRADE.ACCEPT_REQ 2/{session_b}")
    a.receive("Actor_C", f"SAICTRADE.ACCEPT_REQ 2/{session_c}")

    assert a.state.trade.partner_nick == "Actor_B"
    assert ("Actor_C", f"SAICTRADE.CANCEL 2/{session_c}/trade_aborted") in (
        a.take_ctcps()
    )


@pytest.mark.parametrize(
    "amount,condition",
    [
        ("0", "1"),
        ("-5", "1"),
        ("x", "1"),
        ("999999999", "1"),
        ("1", "1.5"),
        ("1", "nan"),
        ("1", "-0.1"),
    ],
)
def test_invalid_partner_item_is_rejected(sides, game, amount, condition):
    a, _ = sides
    session_id = a.state.trade.session_id
    a.receive(
        "Actor_B", f"SAICTRADE.ADD 2/{session_id}/7/beer/{amount}/{condition}"
    )
    assert "7" not in a.state.trade.partner_items
    assert a.take_ctcps() == [
        ("Actor_B", f"SAICTRADE.CHECK_RESP 2/{session_id}/7/0")
    ]


def test_invalid_streamed_part_rejects_item(sides, game):
    a, _ = sides
    sid = a.state.trade.session_id
    a.receive("Actor_B", f"SAICTRADE.ADDCOMPLEX 2/{sid}/3/wpn_ak74/1/0.5")
    a.receive("Actor_B", f"SAICTRADE.MODIFY 2/{sid}/3/parts/barrel:250")
    assert "3" not in a.state.trade.partial_partner_items
    assert (
        "Actor_B",
        f"SAICTRADE.CHECK_RESP 2/{sid}/3/0",
    ) in a.take_ctcps()


def test_long_upgrade_list_is_chunked_and_reassembled(sides, game):
    a, b = sides
    upgrades = [
        f"up_gr_custom_upgrade_number_{i:02d}_ak74m" for i in range(30)
    ]
    a.game_add(
        "1",
        "wpn_ak74m",
        extra=f"/none/{'|'.join(u + ':1' for u in upgrades)}/none",
    )
    deliver(a, b, game)  # CHECK
    deliver(b, a, game)  # CHECK_RESP
    modify = [
        c.content for c in a.sent_ctcps() if "SAICTRADE.MODIFY" in c.content
    ]
    assert len(modify) > 1
    for content in modify:
        data = content.strip("\x01").rsplit("/", 1)[1]
        assert len(data) <= MODIFY_CHUNK_MAX_CHARS
        # a full IRC line: ":nick!user@host PRIVMSG target :<ctcp>\r\n"
        assert (
            len(
                f":{'n' * 30}!{'u' * 10}@{'h' * 63} PRIVMSG {'t' * 30} :{content}\r\n"
            )
            <= 512
        )
    pump(a, b, game)
    assert b.state.trade.partner_items["1"].upgrades == upgrades


def test_swap_keeps_items_when_game_is_not_connected(sides, game):
    a, b = sides
    b.game_add("1", "beer")
    pump(a, b, game)
    a.game_accept()
    b.game_accept()
    pump(a, b, game)

    game.add_item_to_inventory.return_value = False  # socket down
    a.game_finalize()
    b.game_finalize()
    pump(a, b, game)

    assert a.state.trade is None
    assert [d["item_id"] for d in a.state.pending_trade_deliveries] == ["beer"]

    game.add_item_to_inventory.return_value = True  # game reconnected
    TradeUseCase.deliver_pending_items(state=a.state)
    assert a.state.pending_trade_deliveries == []


def test_game_cancel_for_old_session_is_ignored(sides, game):
    a, _ = sides
    TradeUseCase.handle_game_cancel("DEAD/window_closed", state=a.state)
    assert a.state.trade is not None


def test_abort_trade_without_explicit_notify_flag(sides, game):
    # TradeCancel from the game crashed: inject tried to bind notify_partner
    a, _ = sides
    TradeUseCase.handle_game_cancel(
        f"{a.state.trade.session_id}/user_cancelled", state=a.state
    )
    assert a.state.trade is None
    # the partner must hear about it (an injected bool would be False)
    outgoing = inject.instance(OutgoingQueue)  # what the game path uses
    assert any(
        "SAICTRADE.CANCEL" in getattr(c.args[0], "content", "")
        for c in outgoing.put_nowait.call_args_list
    )


def test_game_part_conditions_0_to_100_are_accepted(sides, game):
    a, b = sides
    b.game_add(
        "1",
        "wpn_ak12_acog",
        extra="/prt_w_barrel_8:99|wpn_ak12:100/up_fiftha_ak12:1/none",
    )
    pump(a, b, game)
    assert a.state.trade.partner_items["1"].parts == {
        "prt_w_barrel_8": 99.0,
        "wpn_ak12": 100.0,
    }


def test_chunk_entries():
    assert TradeUseCase._chunk_entries([]) == []
    assert TradeUseCase._chunk_entries(["a", "b"], max_chars=3) == ["a,b"]
    assert TradeUseCase._chunk_entries(["aa", "bb", "c"], max_chars=4) == [
        "aa",
        "bb,c",
    ]
