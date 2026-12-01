"""Server refused our nick: switch to a random one and move our user."""

from unittest.mock import Mock, patch

from pysaic.entities import ChatUser, IncomingEvent, IrcEvent, OutgoingCommand
from pysaic.enums import IrcEvents
from pysaic.router.irc_event_router import IrcEventRouter

IRC = "pysaic.router.irc_event_router"


def test_nick_error_picks_random_nick_and_moves_user(
    mock_state, mock_config, mock_ui, chat_users
):
    me = ChatUser("test nick")
    chat_users["test nick"] = me
    event = IncomingEvent(
        author="server",
        target="",
        event=IrcEvent(IrcEvents.ERROR_IN_NICKNAME, {"nick": "test nick"}),
    )
    irc = Mock()
    router = IrcEventRouter(mock_state, mock_config, mock_ui, event)
    with (
        patch(f"{IRC}.random_name", return_value="Sly Fox"),
        patch(f"{IRC}.remove_user_from_game") as removed,
        patch(f"{IRC}.add_user_update_to_game"),
        patch.object(IrcEventRouter, "_add_error_text"),
    ):
        router._handle_error_in_nickname(irc=irc)

    assert mock_state.nick == mock_config.nick == irc.nick == "Sly_Fox"
    mock_config.save_config.assert_called_once()
    mock_ui.disable_input.assert_called_once()
    sent = mock_ui.outgoing_queue.put_nowait.call_args.args[0]
    assert str(sent) == str(OutgoingCommand.create_nick_command("Sly_Fox"))
    assert "test nick" not in chat_users
    assert chat_users["Sly_Fox"] is me and me.name == "Sly_Fox"
    removed.assert_called_once_with("test nick")
