"""
Only the local player may run "/" commands. A chat line from another IRC
user that starts with "/" is plain text, never a command.
"""

from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import pytest

from pysaic.entities import IncomingMessage, IrcUser, OutgoingMessage
from pysaic.enums import FactionsEnum
from pysaic.router.incoming_router import IncomingRouter
from pysaic.use_cases.game import GameChannelMessageUseCase

ROUTER = "pysaic.router.incoming_router"


@pytest.fixture
def route(mock_state, mock_config, mock_ui):
    mock_config.blocked_users = {}
    mock_config.blocked_words = []
    mock_state.should_malform_messages = False

    def _route(message):
        IncomingRouter(mock_state, mock_config, mock_ui, event=message)()

    return _route


def _remote(content, target="#chan"):
    return IncomingMessage(
        author=IrcUser("Mallory", "m", "evil.host"),
        target=target,
        content=content,
    )


@pytest.mark.parametrize(
    "content,target",
    [
        ("/exit", "#chan"),
        ("/pay Mallory 1kk", "#chan"),
        ("/trade Mallory", "test nick"),  # private message
        ("/nick hacked", "test nick"),
    ],
)
def test_remote_slash_message_does_not_run_command(route, content, target):
    with (
        patch(f"{ROUTER}.CommandUseCase.handle") as command,
        patch.object(IncomingRouter, "_add_channel_message"),
        patch(f"{ROUTER}.AddDmMessage"),
    ):
        route(_remote(content, target))
    command.assert_not_called()


def test_remote_slash_message_is_shown_as_text(route):
    with (
        patch(f"{ROUTER}.CommandUseCase.handle"),
        patch.object(
            IncomingRouter, "_add_channel_message"
        ) as add_channel_message,
    ):
        route(_remote("/exit"))
    add_channel_message.assert_called_once()


def test_game_chat_slash_message_runs_command(route):
    message = IncomingMessage(
        author=IrcUser("test nick"),
        target="#chan",
        content="/pay Friend 1000",
        from_game=True,
    )
    with patch(f"{ROUTER}.CommandUseCase.handle") as command:
        route(message)
    assert command.call_args.args[3:] == ("pay", "Friend 1000")


@pytest.mark.asyncio
async def test_game_chat_line_is_marked_as_from_game(mock_state, mock_config):
    mock_state.fake_disconnect = False
    mock_state.should_malform_messages = False
    mock_config.server.previous_channel = "#chan"
    incoming, outgoing = AsyncMock(), AsyncMock()
    line = SimpleNamespace(
        sender=SimpleNamespace(name="test nick", type=FactionsEnum.Anonymous),
        message="/trade Friend",
    )

    await GameChannelMessageUseCase(
        mock_config, line, incoming, outgoing
    ).execute(state=mock_state)

    messages = [
        c.args[0]
        for c in incoming.put.call_args_list
        if isinstance(c.args[0], IncomingMessage)
    ]
    assert len(messages) == 1 and messages[0].from_game is True
    # a command is never sent to the channel
    assert not [
        c
        for c in outgoing.put.call_args_list
        if isinstance(c.args[0], OutgoingMessage)
    ]


def test_messages_are_not_from_game_by_default():
    message = IncomingMessage(author=Mock(), target="#chan", content="hi")
    assert message.from_game is False
