"""
Game sync after AFK / loading a save / changing map: history, messages the
game missed shown as new ones, and one sync per game connection.
"""

from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import inject
import pytest

from pysaic.config import Config
from pysaic.controllers.game import add_to_crc_input_file
from pysaic.entities import (
    ChatUser,
    IncomingMessage,
    IncomingQueue,
    IrcUser,
    OutgoingQueue,
)
from pysaic.enums import (
    FactionsEnum,
    HistoryMessageEnum,
    RankEnum,
    ReputationEnum,
)
from pysaic.history.service import ChatHistory
from pysaic.history.types import MessageType
from pysaic.script_reader.entities import Handshake
from pysaic.script_reader.handlers import _handle_away
from pysaic.settings import (
    END_OF_ACTOR_CHARACTER,
    MAX_MESSAGE_LOG_LENGTH,
    MISSED_MESSAGES_POPUP_LIMIT,
    START_OF_ACTOR_CHARACTER,
)
from pysaic.state import State
from pysaic.ui.app import App
from pysaic.use_cases.avatar import calculate_icon_based_on_faction_and_name
from pysaic.use_cases.game import GameHandshakeUseCase
from pysaic.use_cases.game_sync import (
    load_saved_messages,
    send_history_to_game,
    sync_game,
)
from pysaic.use_cases.irc_mode_to_user_type import parsed_mode_to_name
from pysaic.use_cases.money_transfer import (
    MAX_PENDING_SENDERS,
    IncomingMoneyTransferUseCase,
    give_pending_money,
)
from pysaic.use_cases.ui.add_message import AddMessageUseCase


@pytest.fixture
def state():
    config = Mock()
    config.nick = "me"
    config.current_avatar = "1"
    state = State(config)
    state.game_location = Path("game")
    state.game_transport = _transport()
    return state


@pytest.fixture(autouse=True)
def bind_real_state(state, mock_ui, mock_config):
    def binder(binder):
        binder.bind(App, mock_ui)
        binder.bind(State, state)
        binder.bind(IncomingQueue, Mock())
        binder.bind(OutgoingQueue, Mock())
        binder.bind(Config, mock_config)

    inject.clear_and_configure(binder)
    yield
    inject.clear()


def _transport():
    transport = Mock()
    transport.is_closing.return_value = False
    return transport


def _lines(state) -> list[str]:
    return [
        call.args[0].decode().rstrip("\n")
        for call in state.game_transport.write.call_args_list
    ]


def _types(lines):
    return [line.split("/", 1)[0] for line in lines]


def _add(state, kind, nick, text, when):
    with patch("pysaic.state.datetime") as fake_datetime:
        fake_datetime.now.return_value = when
        state.add_message(kind, ChatUser(nick), text)


T0 = datetime(2026, 12, 1, 14, 0)


def test_without_gap_everything_goes_to_history(state):
    _add(state, HistoryMessageEnum.channel, "bob", "hi", T0)
    _add(state, HistoryMessageEnum.dm_from, "ann", "psst", T0)

    send_history_to_game(state)

    assert _types(_lines(state)) == ["HistoryClear", "History", "History"]


def test_other_peoples_messages_from_the_gap_are_shown_as_new(state):
    _add(state, HistoryMessageEnum.channel, "bob", "before", T0)
    state.game_away_since = T0 + timedelta(minutes=1)
    _add(
        state,
        HistoryMessageEnum.channel,
        "bob",
        "missed",
        T0 + timedelta(minutes=2),
    )
    _add(
        state,
        HistoryMessageEnum.dm_from,
        "ann",
        "dm",
        T0 + timedelta(minutes=3),
    )
    # ours and money stay silent; money must never be credited twice
    _add(
        state,
        HistoryMessageEnum.channel,
        "me",
        "mine",
        T0 + timedelta(minutes=4),
    )
    _add(
        state,
        HistoryMessageEnum.money_recv,
        "ann",
        "500",
        T0 + timedelta(minutes=5),
    )

    send_history_to_game(state)

    lines = _lines(state)
    assert _types(lines) == [
        "HistoryClear",
        "History",
        "Message",
        "Query",
        "History",
        "History",
    ]
    # original time, not the time of the replay
    assert lines[2].startswith("Message/14:02/")
    assert lines[2].endswith("/missed")
    assert lines[3].startswith("Query/14:03/")
    assert "/ann/" in lines[3] and lines[3].endswith("/me/dm")
    assert state.game_away_since is None


def _receive_death_report(state, faction_actor):
    content = (
        f"Seva Dynamite{START_OF_ACTOR_CHARACTER}{faction_actor}"
        f"{END_OF_ACTOR_CHARACTER}me died in Dark Valley"
    )
    message = IncomingMessage(
        author=IrcUser("me", None, None), target="#crcr", content=content
    )
    # only the part that talks to the game, no app window
    AddMessageUseCase(
        state, state.config, Mock(), message
    )._add_channel_message_to_game()


@pytest.mark.parametrize("missed", [False, True])
def test_our_death_report_carries_nothing_of_us(state, missed):
    # we are an operator from another faction than the made-up reporter
    state.player.faction = FactionsEnum.Bandit
    state.player.irc_mode = "@"
    if missed:
        state.game_away_since = datetime.now()

    _receive_death_report(state, "actor_stalker")
    if missed:
        send_history_to_game(state)

    (line,) = [line for line in _lines(state) if line.startswith("Message/")]
    fields = line.split("/")
    assert fields[2:5] == [
        "actor_stalker",
        "Seva Dynamite",
        calculate_icon_based_on_faction_and_name(
            "actor_stalker", "Seva Dynamite"
        ),
    ]
    assert fields[5:7] == ["Unknown", "unknown"]
    assert fields[8] == parsed_mode_to_name("")


def test_death_report_with_a_made_up_faction_is_anonymous(state):
    _receive_death_report(state, "actor_nonsense")

    (line,) = _lines(state)
    assert line.split("/")[2] == FactionsEnum.Anonymous.value


def test_channel_message_keeps_the_avatar_a_player_picked(state):
    picked = "crc_icon_actor_freedom_3"
    otgel = ChatUser("Otgel", faction=FactionsEnum.Freedom, avatar=picked)
    state.chat_users["Otgel"] = otgel
    message = IncomingMessage(
        author=IrcUser("Otgel", None, None), target="#crcr", content="hi"
    )

    AddMessageUseCase(
        state, state.config, Mock(), message
    )._add_channel_message_to_game()

    (line,) = _lines(state)
    assert line.split("/")[4] == picked
    assert otgel.avatar == picked


def test_our_dm_history_line_carries_our_avatar(state):
    partner = ChatUser("ann", avatar="ann_icon")
    with patch("pysaic.state.datetime") as fake_datetime:
        fake_datetime.now.return_value = T0
        state.add_message(HistoryMessageEnum.dm_to, partner, "hello")

    send_history_to_game(state)

    fields = _lines(state)[1].split("/")
    # nick and avatar are ours, the partner is in the metadata
    our_avatar = str(state.player.create_chat_user().avatar)
    assert fields[3:5] == ["me", our_avatar]
    assert our_avatar != "ann_icon"
    assert fields[-2] == "dm_to,ann"
    assert fields[-1] == "hello"


def test_only_the_newest_missed_pop_up_with_a_count_line(state):
    state.game_away_since = T0
    total = MISSED_MESSAGES_POPUP_LIMIT + 4
    for number in range(total):
        _add(
            state,
            HistoryMessageEnum.channel,
            "bob",
            f"m{number}",
            T0 + timedelta(seconds=number),
        )

    send_history_to_game(state)

    lines = _lines(state)
    types = _types(lines)
    assert types.count("Message") == MISSED_MESSAGES_POPUP_LIMIT
    assert types.count("History") == 4
    info = types.index("Information")
    assert info == types.index("Message") - 1
    assert "4 more messages arrived while you were away" in lines[info]
    assert lines[-1].endswith("/m%d" % (total - 1))


def test_chat_lines_wait_while_the_game_is_away(state):
    state.game_away_since = T0

    assert add_to_crc_input_file("Message/x") is False
    assert add_to_crc_input_file("History/x") is False
    # a loading game would lose the money
    assert add_to_crc_input_file("Money/x") is False
    assert add_to_crc_input_file("MoneyRecv/x") is False
    # items, trade and settings still go through
    assert add_to_crc_input_file("Item/add/x") is True
    assert add_to_crc_input_file("Setting/Handshake/1") is True


def test_money_sent_to_me_while_afk_waits_for_the_game(state):
    transfer = IncomingMoneyTransferUseCase.__new__(
        IncomingMoneyTransferUseCase
    )
    transfer.state = state
    state.player.afk = True
    state.game_away_since = T0
    transfer._keep_for_later("bob", 500)
    transfer._keep_for_later("bob", 250)
    for number in range(MAX_PENDING_SENDERS + 5):
        transfer._keep_for_later(f"flood{number}", 1)
    assert len(state.pending_money) == MAX_PENDING_SENDERS
    give_pending_money(state)  # still AFK: nothing is lost
    assert state.pending_money["bob"] == 750

    state.player.afk = False
    sync_game(state, _config())
    sync_game(state, _config())
    money = [line for line in _lines(state) if line.startswith("MoneyRecv/")]
    assert len(money) == MAX_PENDING_SENDERS
    assert money[0].split("/")[2] == "bob" and money[0].endswith("/750")
    assert state.pending_money == {}


def test_away_keeps_the_earliest_time_and_forgets_the_sync(state):
    state.synced_transport = state.game_transport
    state.mark_game_away("first")
    first = state.game_away_since
    state.mark_game_away("second")

    assert state.game_away_since == first
    assert state.synced_transport is None


@pytest.mark.parametrize(
    "change",
    [
        {"game_transport": None},
        {"game_location": None},
    ],
)
def test_sync_waits_until_the_game_can_take_it(state, change):
    for name, value in change.items():
        setattr(state, name, value)

    assert sync_game(state, _config()) is False
    assert state.synced_transport is None


def test_sync_waits_while_afk(state):
    state.player.afk = True

    assert sync_game(state, _config()) is False
    assert state.game_transport.write.call_count == 0


def _config():
    config = Mock()
    config.server.channels = []
    return config


async def _handshake(state, handshake_id):
    queue = Mock()
    queue.put = AsyncMock()
    await GameHandshakeUseCase(
        state, _config(), Handshake(20, handshake_id), queue
    ).execute()


def _sync_count(state):
    return _types(_lines(state)).count("HistoryClear")


@pytest.mark.asyncio
async def test_repeated_handshake_answers_sync_once(state):
    await _handshake(state, "reconnect")
    await _handshake(state, state.id)
    await _handshake(state, state.id)

    assert _sync_count(state) == 1


@pytest.mark.asyncio
async def test_first_matching_answer_after_reconnect_asks_for_status_again(
    state,
):
    # the status asked for by the "reconnect" sync was dropped while the
    # app still waited for its own handshake answer
    await _handshake(state, "reconnect")
    with patch("pysaic.use_cases.game.ask_for_actor_status") as ask:
        await _handshake(state, state.id)
        await _handshake(state, state.id)

    assert ask.call_count == 1
    assert _sync_count(state) == 1


@pytest.mark.asyncio
async def test_game_script_restart_on_same_connection_syncs_again(state):
    await _handshake(state, state.id)
    await _handshake(state, "startup")

    assert _sync_count(state) == 2


@pytest.mark.asyncio
async def test_new_connection_syncs_again(state):
    await _handshake(state, state.id)
    state.game_transport = _transport()
    await _handshake(state, state.id)

    assert _sync_count(state) == 1


@pytest.mark.asyncio
async def test_handshake_while_afk_leaves_sync_for_later(state):
    state.player.afk = True
    await _handshake(state, "reconnect")

    assert state.synced_transport is None


@pytest.mark.asyncio
async def test_game_unloading_marks_it_away(state):
    await _handle_away("null", Mock(), Mock(), Mock(), state)

    assert state.game_away_since is not None


def _app_router(state, payload=None):
    from pysaic.router.app_event_router import AppEventRouter

    router = AppEventRouter.__new__(AppEventRouter)
    router.state = state
    router.config = _config()
    router.event = SimpleNamespace(event=SimpleNamespace(payload=payload))
    router._handle_user_state_according_to_game_process = Mock()
    router._add_information_text = Mock()
    router._update_ui_user_list = Mock()
    router.ui = Mock()
    return router


def test_lost_game_connection_marks_game_away(state):
    state.is_game_running = True
    router = _app_router(state, payload=state.game_transport)

    router._handle_game_transport_deleted()

    assert state.game_away_since is not None


def test_going_afk_marks_game_away_and_coming_back_syncs(state):
    router = _app_router(state)

    router._change_afk_value(True)
    assert state.game_away_since is not None

    state.game_transport = _transport()
    _add(
        state,
        HistoryMessageEnum.channel,
        "bob",
        "while afk",
        datetime.now() + timedelta(seconds=1),
    )
    router._change_afk_value(False)

    assert state.synced_transport is state.game_transport
    assert any(line.endswith("/while afk") for line in _lines(state))
    assert "Message" in _types(_lines(state))


def test_afk_round_trip_refreshes_bounty_info(state):
    state.bounty_info = Mock()
    router = _app_router(state)

    router._change_afk_value(True)
    # AFK closes the game socket, so standing changes would be missed
    assert state.bounty_info is None

    state.game_transport = _transport()
    router._change_afk_value(False)

    # the game answers with rank, reputation, map and the bounty info
    assert "Setting/ActorStatus/Query" in _lines(state)


def test_coming_back_from_afk_sends_us_as_not_afk_to_the_game(state):
    state.chat_users["me"] = ChatUser("me")
    state.is_in_channel.set()
    router = _app_router(state)

    router._change_afk_value(True)
    state.game_transport = _transport()
    router._change_afk_value(False)

    users = [line for line in _lines(state) if line.startswith("Users/")]
    assert users, "user list not sent"
    me = next(
        part for part in users[-1].split("/")[1:] if part.startswith("me,")
    )
    # name,faction,rank,reputation,afk,...
    assert me.split(",")[4] == "0"
    assert state.chat_users["me"].afk is False


def test_afk_change_is_told_to_other_players(state):
    state.chat_users["me"] = ChatUser("me")
    state.is_in_channel.set()
    router = _app_router(state)

    router._change_afk_value(True)
    router._change_afk_value(False)

    sent = [
        call.args[0].content
        for call in router.ui.outgoing_queue.put_nowait.call_args_list
    ]
    assert [c.strip("\x01") for c in sent if "SAICAFK" in c] == [
        "SAICAFK 1/1",
        "SAICAFK 1/0",
    ]


@pytest.fixture
def saved_history(state, tmp_path):
    state.history = ChatHistory.open(tmp_path / "history.db", "irc.test")
    yield state.history
    state.history.close()


def _load_saved(state):
    config = Mock()
    config.server.previous_channel = "#Main"
    load_saved_messages(state, config)


def _save(history, channel, kind, text, author, minute=0, **details):
    history.record(
        channel,
        kind,
        text,
        author=author,
        created_at=T0 + timedelta(minutes=minute),
        **details,
    )


def test_saved_chat_goes_to_the_game_log_silently(state, saved_history):
    _save(
        saved_history, "#main", MessageType.chat, "hi", "Wolf", faction="Duty"
    )
    _save(saved_history, "#main", MessageType.chat, "hello", "me", 1)
    _save(saved_history, "#main", MessageType.system, "Connected", None, 2)
    _save(saved_history, "#other", MessageType.chat, "elsewhere", "Fox", 3)
    _save(
        saved_history, "#main", MessageType.chat, "spam", "Fox", 4, hidden=True
    )
    # own death report: told by a made-up stalker, not by us
    _save(
        saved_history,
        "#main",
        MessageType.death,
        "me died",
        "me",
        5,
        faction="Freedom",
        display_name="Vasya",
    )

    _load_saved(state)
    state.game_away_since = T0 + timedelta(hours=1)
    send_history_to_game(state)

    lines = _lines(state)
    # not from today, so the date is there too
    assert _types(lines) == ["HistoryClear"] + ["History"] * 3
    assert [line.split("/")[1:4] for line in lines[1:]] == [
        ["12-01 14:00", FactionsEnum.Duty.value, "Wolf"],
        ["12-01 14:01", str(state.player.faction), "me"],
        ["12-01 14:05", FactionsEnum.Freedom.value, "Vasya"],
    ]


def test_todays_history_lines_show_only_the_time(state):
    now = datetime.now()
    state.add_message(HistoryMessageEnum.channel, ChatUser("Wolf"), "hi")

    send_history_to_game(state)

    # either side of a minute change
    assert _lines(state)[1].split("/")[1] in {
        f"{now:%H:%M}",
        f"{datetime.now():%H:%M}",
    }


def test_saved_messages_keep_rank_and_reputation(state, saved_history):
    wolf = ChatUser(
        "Wolf",
        rank=RankEnum.veteran,
        reputation=ReputationEnum.st_reputation_good,
    )
    me = ChatUser("me", rank=RankEnum.novice)
    chat, private = MessageType.chat, MessageType.pm
    _save(saved_history, "#main", chat, "hi", "Wolf", chat_user=wolf)
    _save(saved_history, "#main", chat, "hello", "me", 1, chat_user=me)
    _save(saved_history, "Wolf", private, "psst", "me", 2, chat_user=me)
    _save(saved_history, "#main", chat, "before the upgrade", "Fox", 3)

    _load_saved(state)
    send_history_to_game(state)

    assert [line.split("/")[5:7] for line in _lines(state)[1:]] == [
        ["Good", "veteran"],
        ["Unknown", "novice"],
        ["Unknown", "novice"],
        ["Unknown", "unknown"],
    ]


def test_saved_private_messages_keep_their_direction(state, saved_history):
    _save(
        saved_history, "Wolf", MessageType.pm, "psst", "Wolf", faction="Duty"
    )
    _save(saved_history, "Wolf", MessageType.pm, "yes?", "me", 1)
    _save(saved_history, "Fox", MessageType.pm, "anyone?", "me", 2)

    _load_saved(state)

    received, answered, unanswered = state.last_messages
    assert received.message_type == HistoryMessageEnum.dm_from
    assert (received.source.name, received.me.name) == ("Wolf", "me")
    assert answered.message_type == HistoryMessageEnum.dm_to
    assert (answered.source.name, answered.me.name) == ("Wolf", "me")
    assert answered.source.faction == FactionsEnum.Duty
    # nothing from Fox to tell the real spelling of the nick
    assert unanswered.source.name == "fox"


def test_only_the_newest_saved_messages_are_loaded(state, saved_history):
    for index in range(MAX_MESSAGE_LOG_LENGTH + 5):
        _save(
            saved_history, "#main", MessageType.chat, str(index), "Wolf", index
        )

    _load_saved(state)

    assert [entry.content for entry in state.last_messages] == [
        str(index) for index in range(5, MAX_MESSAGE_LOG_LENGTH + 5)
    ]


def test_no_saved_history_leaves_the_log_empty(state):
    _load_saved(state)

    assert not state.last_messages
