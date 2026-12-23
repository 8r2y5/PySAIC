"""Slash commands typed in the app or game chat (CommandUseCase)."""

import asyncio
from unittest.mock import Mock, patch

import inject
import pytest

from pysaic.config import Config
from pysaic.entities import (
    ChatUser,
    ErrorEvent,
    IncomingQueue,
    InformationEvent,
    OutgoingCommand,
    OutgoingMessage,
    OutgoingQueue,
    WarningEvent,
)
from pysaic.enums import AppEventEnum, IrcEvents
from pysaic.irc_protocol import PySaicIrcProtocol
from pysaic.state import State
from pysaic.ui.app import App
from pysaic.use_cases.command import CommandUseCase, HooksHandler

MODULE = "pysaic.use_cases.command"


@pytest.fixture
def irc():
    return Mock()


@pytest.fixture(autouse=True)
def injector_with_irc(
    setup_injector,
    irc,
    mock_ui,
    mock_state,
    mock_incoming_queue,
    mock_outgoing_queue,
    mock_config,
):
    """Same bindings as the shared injector, plus the IRC protocol."""

    def binder(binder):
        binder.bind(App, mock_ui)
        binder.bind(State, mock_state)
        binder.bind(IncomingQueue, mock_incoming_queue)
        binder.bind(OutgoingQueue, mock_outgoing_queue)
        binder.bind(Config, mock_config)
        binder.bind(PySaicIrcProtocol, irc)
        binder.bind_to_provider(
            asyncio.AbstractEventLoop, asyncio.get_running_loop
        )

    inject.clear_and_configure(binder)
    yield
    inject.clear()


@pytest.fixture
def run(mock_state, mock_config, mock_ui):
    mock_config.blocked_users = {}
    mock_config.blocked_words = []
    mock_config.block_money_transfer = False
    mock_state.last_private_message_from = None

    def _run(command, params=None):
        CommandUseCase(mock_state, mock_config, mock_ui).execute(
            command, params
        )

    return _run


def _shown(mock_incoming_queue):
    """(kind, text or app event) of everything the command put on the queue."""
    shown = []
    for call in mock_incoming_queue.put_nowait.call_args_list:
        event = call.args[0].event
        if isinstance(event, ErrorEvent):
            shown.append(("error", event.content))
        elif isinstance(event, WarningEvent):
            shown.append(("warning", event.content))
        elif isinstance(event, InformationEvent):
            shown.append(("info", event.content))
        else:
            shown.append(("app", event.what))
    return shown


def _sent(mock_outgoing_queue):
    return [
        call.args[0] for call in mock_outgoing_queue.put_nowait.call_args_list
    ]


async def _cancel_unhook_tasks():
    current = asyncio.current_task()
    for task in asyncio.all_tasks():
        if task is not current:
            task.cancel()
    await asyncio.sleep(0)


# --- dispatch and help ------------------------------------------------------


def test_unknown_command_is_reported(run, mock_incoming_queue):
    run("dance", "now")

    assert _shown(mock_incoming_queue) == [("info", "Unknown command 'now'")]


def test_commands_lists_every_command(run, mock_incoming_queue):
    run("commands")

    ((kind, text),) = _shown(mock_incoming_queue)
    assert kind == "info"
    for command in ("exit", "msg", "pay", "trade", "export", "reply"):
        assert command in text


@pytest.mark.parametrize("params", [None, "", "help", "nosuchcommand"])
def test_help_without_known_command_shows_usage(
    run, mock_incoming_queue, params
):
    run("help", params)

    assert _shown(mock_incoming_queue) == [
        (
            "info",
            "Usage /help <command>, list of available commands: /commands",
        )
    ]


def test_help_for_command_shows_its_description(run, mock_incoming_queue):
    run("help", "nick")

    assert _shown(mock_incoming_queue) == [
        ("info", "Change nick. Usage /nick <nick>")
    ]


# --- app commands -----------------------------------------------------------


@pytest.mark.parametrize("command", ["exit", "quit"])
def test_exit_closes_app(run, mock_incoming_queue, mock_ui, command):
    run(command)

    assert _shown(mock_incoming_queue) == [("app", AppEventEnum.EXIT)]
    mock_ui.on_close.assert_called_once_with()


@pytest.mark.parametrize(
    "params,payload", [(None, None), ("  brb  ", "brb"), ("", None)]
)
def test_afk_toggles_afk(run, mock_incoming_queue, params, payload):
    run("afk", params)

    (call,) = mock_incoming_queue.put_nowait.call_args_list
    event = call.args[0].event
    assert (event.what, event.payload) == (AppEventEnum.TOGGLE_AFK, payload)


def test_nick_changes_and_saves_nick(run, mock_config, mock_incoming_queue):
    run("nick", "Strelok extra words")

    assert mock_config.nick == "Strelok"
    mock_config.save_config.assert_called_once_with()
    assert _shown(mock_incoming_queue) == [
        ("app", AppEventEnum.OPTIONS_UPDATED)
    ]


@pytest.mark.parametrize("params", [None, "", " leading"])
def test_nick_without_name_shows_help(run, mock_config, params):
    with patch.object(CommandUseCase, "handle_help") as help_:
        run("nick", params)

    help_.assert_called_once_with("nick")
    mock_config.save_config.assert_not_called()


@pytest.mark.parametrize(
    "params,export_format",
    [
        (None, None),
        ("md", "md"),
        (" .TXT ", "txt"),
    ],
)
def test_export_opens_export_window(run, mock_ui, params, export_format):
    run("export", params)

    mock_ui.open_export.assert_called_once_with(export_format=export_format)


def test_pay_blocked_by_settings(run, mock_config, mock_incoming_queue):
    mock_config.block_money_transfer = True

    with patch(f"{MODULE}.send_money_use_case") as send:
        run("pay", "Friend 1000")

    send.assert_not_called()
    assert _shown(mock_incoming_queue) == [
        ("warning", "Money transfer is blocked. Check settings.")
    ]


def test_pay_announces_successful_transfer(run, mock_incoming_queue):
    with patch(f"{MODULE}.send_money_use_case", return_value=True):
        run("pay", "Friend 2k")

    assert _shown(mock_incoming_queue) == [
        ("info", "test nick has sent money to Friend: 2000 RUB.")
    ]


# --- private messages -------------------------------------------------------


@pytest.mark.parametrize("command", ["msg", "m", "w", "priv", "dm"])
def test_private_message_is_sent(
    run, mock_state, mock_outgoing_queue, command
):
    with patch(f"{MODULE}.OurPrivMessageUseCase") as our_message:
        run(command, "@Friend hello there")

    (message,) = _sent(mock_outgoing_queue)
    assert isinstance(message, OutgoingMessage)
    assert (message.target, message.content) == ("Friend", "hello there")
    our_message.return_value.execute.assert_called_once_with()
    assert mock_state.last_private_message_from == "Friend"
    mock_state.add_message.assert_called_once()


def test_private_message_takes_nick_from_user_list(
    run, mock_state, mock_outgoing_queue
):
    mock_state.chat_users.add_user("Friend", ChatUser("Friend"))

    with patch(f"{MODULE}.OurPrivMessageUseCase"):
        run("msg", "frIEND hello")

    (message,) = _sent(mock_outgoing_queue)
    assert message.target == "Friend"
    assert mock_state.last_private_message_from == "Friend"


@pytest.mark.parametrize("params", [None, "Friend", "Friend "])
def test_private_message_without_text_shows_help(
    run, mock_outgoing_queue, params
):
    with patch.object(CommandUseCase, "handle_help") as help_:
        run("msg", params)

    help_.assert_called_once_with("msg")
    mock_outgoing_queue.put_nowait.assert_not_called()


@pytest.mark.parametrize("command", ["reply", "r"])
def test_reply_goes_to_last_private_message_author(
    run, mock_state, mock_outgoing_queue, command
):
    mock_state.last_private_message_from = "Friend"

    with patch(f"{MODULE}.OurPrivMessageUseCase"):
        run(command, " ok ")

    (message,) = _sent(mock_outgoing_queue)
    assert (message.target, message.content) == ("Friend", "ok")


def test_reply_without_private_message_is_a_warning(run, mock_incoming_queue):
    run("reply", "hello")

    assert _shown(mock_incoming_queue) == [
        ("warning", "No one has sent you a private message yet.")
    ]


# --- block ------------------------------------------------------------------


def test_block_list_when_empty(run, mock_incoming_queue):
    run("block", "list")

    assert _shown(mock_incoming_queue) == [("info", "No users are blocked.")]


def test_block_add_list_and_del(run, mock_config, mock_incoming_queue):
    run("block", "add @Bandit")
    run("block", "add Bandit")
    run("block", "list")
    run("block", "del Bandit")
    run("block", "del Bandit")

    assert mock_config.blocked_users == {}
    assert _shown(mock_incoming_queue) == [
        ("info", "Blocked messages from 'Bandit'"),
        ("info", "'Bandit' is already blocked."),
        ("info", "Blocked users: Bandit"),
        ("info", "'Bandit' is unblocked."),
        ("info", "'Bandit' is not blocked."),
    ]


def test_block_nick_pattern(run, mock_config, mock_incoming_queue):
    run("block", "add Wolf*")
    run("block", "add *nick")
    run("block", "del Wolf*")

    assert mock_config.blocked_users == {}
    assert _shown(mock_incoming_queue) == [
        ("info", "Blocked messages from 'Wolf*'"),
        ("info", "'*nick' would block you too, pick another one."),
        ("info", "'Wolf*' is unblocked."),
    ]


def test_block_changes_are_saved_and_shown(run, mock_config, mock_ui):
    run("block", "add Wolf")
    run("blockword", "add spam")
    run("block", "del Wolf")
    run("blockword", "del spam")
    run("block", "del Wolf")  # not blocked: nothing changes

    assert mock_config.save_config.call_count == 4
    assert mock_ui.refresh_block_list.call_count == 4


@pytest.mark.parametrize("params", ["add", "ban Bandit"])
def test_block_with_bad_params_shows_help(run, params):
    with patch.object(CommandUseCase, "handle_help") as help_:
        run("block", params)

    help_.assert_called_once_with("block")


def test_blockword_add_list_and_del(run, mock_config, mock_incoming_queue):
    run("blockword", "add  spam ")
    run("blockword", "add spam")
    run("blockword", "add pay")
    run("blockword", "list")
    run("blockword", "del spam")
    run("blockword", "del spam")
    run("blockword", "list")

    assert mock_config.blocked_words == []
    assert _shown(mock_incoming_queue) == [
        ("info", "Blocked messages contaning 'spam'"),
        ("info", "'spam' is already in blocked words."),
        ("info", "'pay' is a command and cannot be blocked."),
        ("info", "Blocked words: spam"),
        ("info", "'spam' was remove from blocked words."),
        ("info", "'spam' is not blocked words list."),
        ("info", "No words are blocked."),
    ]


@pytest.mark.parametrize("params", ["add", "ban spam"])
def test_blockword_with_bad_params_shows_help(run, params):
    with patch.object(CommandUseCase, "handle_help") as help_:
        run("blockword", params)

    help_.assert_called_once_with("blockword")


@pytest.mark.parametrize("command", ["block", "blockword"])
@pytest.mark.parametrize("params", [None, ""])
def test_block_alone_opens_block_list(run, mock_ui, command, params):
    with patch.object(CommandUseCase, "handle_help") as help_:
        run(command, params)

    mock_ui.open_block_list.assert_called_once_with()
    help_.assert_not_called()


# --- IRC queries (MODE, WHOIS, WHO, WHOWAS, KICK) ---------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "command,irc_command,first_listened",
    [
        ("mode", IrcEvents.MODE, IrcEvents.RPL_UMODEIS),
        ("whois", IrcEvents.WHOIS, IrcEvents.ERR_NOSUCHNICK),
        ("who", IrcEvents.WHO, IrcEvents.RPL_WHOREPLY),
        ("whowas", IrcEvents.WHOWAS, IrcEvents.RPL_WHOWASUSER),
    ],
)
async def test_irc_query_is_sent_and_listened_for(
    run,
    irc,
    mock_incoming_queue,
    mock_outgoing_queue,
    command,
    irc_command,
    first_listened,
):
    run(command, "Friend")

    (sent,) = _sent(mock_outgoing_queue)
    assert isinstance(sent, OutgoingCommand)
    assert (sent.command, list(sent.args)) == (irc_command, ["Friend"])
    assert _shown(mock_incoming_queue) == [
        ("info", f"Sending {irc_command.value} Friend")
    ]
    assert irc.register.call_args_list[0].args[0] == first_listened
    await _cancel_unhook_tasks()


@pytest.mark.parametrize("command", ["mode", "whois", "who", "whowas"])
def test_irc_query_without_params_shows_help(
    run, mock_outgoing_queue, command
):
    with patch.object(CommandUseCase, "handle_help") as help_:
        run(command, "  ")

    help_.assert_called_once_with(command)
    mock_outgoing_queue.put_nowait.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "params,reason",
    [("@Bandit", "test nick"), ("Bandit spamming chat", "spamming chat")],
)
async def test_kick_sends_kick_to_current_channel(
    run, mock_state, mock_config, mock_outgoing_queue, params, reason
):
    mock_state.chat_users["Bandit"] = ChatUser("Bandit")
    mock_config.server.previous_channel = "#stalker"

    run("kick", params)

    (sent,) = _sent(mock_outgoing_queue)
    assert sent.command == IrcEvents.KICK
    assert list(sent.args) == ["#stalker", "Bandit", reason]
    await _cancel_unhook_tasks()


def test_kick_unknown_user_is_a_warning(
    run, mock_incoming_queue, mock_outgoing_queue
):
    run("smite", "Nobody")

    mock_outgoing_queue.put_nowait.assert_not_called()
    assert _shown(mock_incoming_queue) == [
        ("warning", "User 'Nobody' not found in chat users.")
    ]


# --- HooksHandler -----------------------------------------------------------


def _irc_message(command, *parameters):
    prefix = Mock(nick="Server", user="s", host="irc")
    return Mock(command=command, prefix=prefix, parameters=parameters)


@pytest.mark.asyncio
async def test_hooks_handler_unhooks_on_end_event(irc, mock_incoming_queue):
    handler = HooksHandler(
        listen_events=[IrcEvents.RPL_WHOISUSER, IrcEvents.RPL_ENDOFWHOIS],
        end_events=[IrcEvents.RPL_ENDOFWHOIS],
        timeout_message="timed out",
        timeout=0,
    )
    with handler:
        pass
    connection = Mock()

    await handler.handler(connection, _irc_message(IrcEvents.RPL_WHOISUSER))
    assert not handler.seen_end
    await handler.handler(
        connection, _irc_message(IrcEvents.RPL_ENDOFWHOIS, "Friend")
    )
    await asyncio.sleep(0.01)

    assert handler.seen_end
    assert connection.unregister.call_count == 2
    irc.unregister.assert_not_called()
    contents = [
        call.args[0].content
        for call in mock_incoming_queue.put_nowait.call_args_list
    ]
    assert contents[-1] == f"{IrcEvents.RPL_ENDOFWHOIS} 'Friend'"
    assert "timed out" not in str(mock_incoming_queue.mock_calls)


@pytest.mark.asyncio
async def test_hooks_handler_unhooks_and_reports_timeout(
    irc, mock_incoming_queue
):
    handler = HooksHandler(
        listen_events=[IrcEvents.RPL_WHOREPLY, IrcEvents.RPL_ENDOFWHO],
        end_events=[IrcEvents.RPL_ENDOFWHO],
        timeout_message="WHO timed out",
        timeout=0,
    )
    with handler:
        pass
    await asyncio.sleep(0.01)

    assert irc.unregister.call_count == 2
    assert _shown(mock_incoming_queue) == [("info", "WHO timed out")]


# --- debug only -------------------------------------------------------------


def test_testnotice_is_unknown_outside_debug_mode(run, mock_incoming_queue):
    with patch(f"{MODULE}.DEBUG", False):
        run("testnotice")

    assert _shown(mock_incoming_queue) == [
        ("info", "Unknown command None"),
    ]


def test_testnotice_shows_all_notice_kinds_in_debug_mode(
    run, mock_incoming_queue
):
    with patch(f"{MODULE}.DEBUG", True):
        run("testnotice")

    assert _shown(mock_incoming_queue) == [
        ("info", "Test information notice."),
        ("warning", "Test warning notice."),
        ("error", "Test error notice."),
    ]
