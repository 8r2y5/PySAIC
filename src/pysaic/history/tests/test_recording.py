"""Messages and IRC identities reach the local history from the routers."""

from collections import defaultdict
from datetime import datetime
from unittest.mock import Mock, patch

import pytest

from pysaic.entities import (
    ChatUser,
    ChatUsers,
    IncomingEvent,
    IncomingMessage,
    IrcEvent,
    IrcUser,
)
from pysaic.enums import FactionsEnum, IrcEvents
from pysaic.history.db import open_connection
from pysaic.history.migrations import migrate
from pysaic.history.service import ChatHistory
from pysaic.router.incoming_router import IncomingRouter
from pysaic.router.irc_event_router import IrcEventRouter
from pysaic.router.router import Router
from pysaic.settings import END_OF_ACTOR_CHARACTER, START_OF_ACTOR_CHARACTER
from pysaic.use_cases.ui.add_dm_message import AddDmMessage
from pysaic.use_cases.ui.add_message import AddMessageUseCase
from pysaic.use_cases.ui.our_message import OurMessageUseCase

AT = datetime(2026, 12, 4, 21, 30, 15)


@pytest.fixture()
def history():
    connection = open_connection(":memory:")
    migrate(connection)
    history = ChatHistory(connection, "irc.example.org")
    yield history
    history.close()


@pytest.fixture()
def state(mock_state, history):
    mock_state.history = history
    mock_state.nick = "Me"
    mock_state.should_malform_messages = False
    mock_state.fake_disconnect = False
    wolf = ChatUser("Wolf", faction=FactionsEnum.Duty)
    me = ChatUser("Me", faction=FactionsEnum.Loner)
    mock_state.chat_users = ChatUsers({"Wolf": wolf, "Me": me})
    return mock_state


@pytest.fixture()
def config(mock_config):
    mock_config.server.previous_channel = "#crcr"
    mock_config.blocked_users = defaultdict(set)
    mock_config.blocked_words = []
    mock_config.use_static_nick_color = False
    return mock_config


@pytest.fixture(autouse=True)
def no_tk_no_game():
    with (
        patch("pysaic.use_cases.ui.use_case.render_messages") as render,
        patch("pysaic.use_cases.ui.our_message.render_messages"),
        patch("pysaic.use_cases.ui.add_message.add_channel_message_to_game"),
        patch("pysaic.use_cases.ui.add_dm_message.add_dm_message_to_game"),
        patch("pysaic.use_cases.ui.our_message.add_channel_message_to_game"),
        patch("pysaic.router.router.add_information_message_to_game"),
        patch("pysaic.router.router.add_error_message_to_game"),
    ):
        yield render


def _rows(history, channel):
    return history.recent(channel, 50)


def _message(content, author=None, target="#crcr", **kwargs):
    return IncomingMessage(
        author=author or IrcUser("Wolf", "wolf", "duty.base"),
        target=target,
        content=content,
        created_at=AT,
        **kwargs,
    )


def test_channel_message_is_stored_with_faction_and_address(
    state, config, history
):
    AddMessageUseCase(state, config, Mock(), _message("Hello Me")).execute()

    (row,) = _rows(history, "#crcr")
    assert row.msg_type == "chat"
    assert row.content == "Hello Me"
    assert (row.nick, row.username, row.host) == ("Wolf", "wolf", "duty.base")
    assert row.faction == "Duty"
    assert row.created_at == AT


def test_rendered_line_comes_from_the_shared_renderer(
    state, config, no_tk_no_game
):
    AddMessageUseCase(state, config, Mock(), _message("Hello Me")).execute()
    line = no_tk_no_game.call_args.args[2][0]
    assert line.author == "Wolf"
    assert line.highlight is True
    assert line.author_tags == ["Duty"]


def test_death_report_keeps_reporter_and_faction(state, config, history):
    content = (
        f"Sidorovich{START_OF_ACTOR_CHARACTER}actor_dolg"
        f"{END_OF_ACTOR_CHARACTER}Wolf died in Cordon"
    )
    AddMessageUseCase(state, config, Mock(), _message(content)).execute()

    (row,) = _rows(history, "#crcr")
    assert row.msg_type == "death"
    assert row.author == "Sidorovich"
    assert row.nick == "Wolf"
    assert row.faction == "Duty"
    assert row.content == "Wolf died in Cordon"


def test_our_travel_message_is_marked(state, config, history):
    message = _message(
        "Me left Cordon",
        author=IrcUser("Me", None, None),
        history_type="travel",
    )
    AddMessageUseCase(state, config, Mock(), message).execute()
    (row,) = _rows(history, "#crcr")
    assert row.msg_type == "travel"
    assert row.nick == "Me"


def test_private_message_goes_to_the_partner_after_tab_opens(
    state, config, history
):
    ui = Mock()
    loaded_before = []

    def add_tab(tab_id, title, is_app_tab=False):
        loaded_before.append(len(_rows(history, tab_id)))
        return Mock(), False

    ui.tabbed_chat.add_tab.side_effect = add_tab
    ui.should_show_popups = False
    AddDmMessage(state, config, ui, _message("psst", target="Me")).execute()

    (row,) = _rows(history, "wolf")
    assert row.msg_type == "pm"
    assert row.content == "psst"
    assert loaded_before == [0]


def test_private_message_remembers_sender_for_reply(state, config, history):
    ui = Mock()
    ui.tabbed_chat.add_tab.return_value = (Mock(), False)
    ui.should_show_popups = False
    AddDmMessage(state, config, ui, _message("psst", target="Me")).execute()

    assert state.last_private_message_received_from == "Wolf"


def test_our_messages_are_stored(state, config, history):
    use_case = OurMessageUseCase(state, config, Mock(), Mock(), Mock())
    use_case.execute("hi all")
    use_case.execute("hi wolf", target="Wolf")

    (chat,) = _rows(history, "#crcr")
    (pm,) = _rows(history, "wolf")
    assert (chat.msg_type, chat.nick, chat.faction) == ("chat", "Me", "Loner")
    assert (pm.msg_type, pm.content) == ("pm", "hi wolf")


def test_blocked_word_message_is_hidden(state, config, history):
    config.blocked_words = ["spam"]
    IncomingRouter(state, config, Mock(), event=_message("buy spam"))()

    assert _rows(history, "#crcr") == []
    stored = history.connection.execute(
        "SELECT content, hidden FROM messages"
    ).fetchall()
    assert [tuple(r) for r in stored] == [("buy spam", 1)]


def test_blocked_user_message_is_hidden_but_counted(state, config, history):
    config.blocked_users["Wolf"] = set()
    config.save_config = Mock()
    IncomingRouter(state, config, Mock(), event=_message("hello"))()

    assert _rows(history, "#crcr") == []
    assert history.repository.identities("Wolf")[0]["hits"] == 1
    hidden = history.connection.execute(
        "SELECT hidden FROM messages"
    ).fetchone()[0]
    assert hidden == 1


def test_ctcp_counts_identity_but_is_not_stored(state, config, history):
    router = IncomingRouter(
        state, config, Mock(), event=_message("\x01SAICAFK 1/0\x01")
    )
    with patch.object(IncomingRouter, "_handle_ctcp"):
        router()
    assert history.repository.identities("Wolf")[0]["hits"] == 1
    assert history.repository.count_messages() == 0


def test_irc_events_count_identities(state, config, history, mock_ui):
    wolf = IrcUser("Wolf", "wolf", "duty.base")
    for event_type in (IrcEvents.JOIN, IrcEvents.QUIT):
        event = IncomingEvent(
            author=wolf, target="#crcr", event=IrcEvent(type=event_type)
        )
        with (
            patch.object(IrcEventRouter, "_user_joined_use_case"),
            patch.object(IrcEventRouter, "_handle_part_or_quit"),
        ):
            IrcEventRouter(state, config, mock_ui, event).route()

    nick = IncomingEvent(
        author=wolf,
        target="",
        event=IrcEvent(type=IrcEvents.NICK, payload={"new_nick": "Wolf2"}),
    )
    with patch.object(IrcEventRouter, "_user_nick_change"):
        IrcEventRouter(state, config, mock_ui, nick).route()

    assert history.repository.identities("Wolf")[0]["hits"] == 3
    renamed = history.repository.identities("Wolf2")[0]
    assert (renamed["username"], renamed["host"]) == ("wolf", "duty.base")


def test_app_notices_are_system_messages(state, config, history, mock_ui):
    router = Router(state, config, mock_ui, None)
    router._add_information_text("Welcome to the channel")
    router._add_error_text("Something broke")

    rows = _rows(history, "#crcr")
    assert [(r.msg_type, r.content, r.user_id) for r in rows] == [
        ("system", "Welcome to the channel", None),
        ("system", "Something broke", None),
    ]
