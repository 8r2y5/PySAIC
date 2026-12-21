"""Incoming messages against /block nick patterns and /blockword patterns."""

from unittest.mock import patch

import pytest

from pysaic.entities import IncomingMessage, IrcUser
from pysaic.router.incoming_router import IncomingRouter

ROUTER = "pysaic.router.incoming_router"


@pytest.fixture
def route(mock_state, mock_config, mock_ui):
    mock_config.blocked_users = {}
    mock_config.blocked_words = []
    mock_state.should_malform_messages = False

    def _route(message):
        with (
            patch.object(IncomingRouter, "_add_channel_message") as shown,
            patch(f"{ROUTER}.CommandUseCase.handle") as command,
        ):
            IncomingRouter(mock_state, mock_config, mock_ui, event=message)()
        return shown.called or command.called

    return _route


def _from(nick, content="hello", host=None):
    return IncomingMessage(
        author=IrcUser(nick, nick.lower(), host or f"{nick.lower()}.host"),
        target="#chan",
        content=content,
    )


@pytest.mark.parametrize(
    "nick, shown", [("Wolf", False), ("wolf_", False), ("BigWolf", True)]
)
def test_nick_pattern_blocks_matching_nicks(route, mock_config, nick, shown):
    mock_config.blocked_users = {"Wolf*": set()}

    assert route(_from(nick)) is shown


def test_nick_pattern_learns_the_address(route, mock_config):
    mock_config.blocked_users = {"Wolf*": set()}

    route(_from("Wolf_", host="den.host"))

    assert mock_config.blocked_users == {"Wolf*": {"den.host"}}
    mock_config.save_config.assert_called_once()
    # the same address under a new nick stays blocked
    assert route(_from("Sheep", host="den.host")) is False


def test_exact_nick_wins_over_pattern(route, mock_config):
    mock_config.blocked_users = {"W*": set(), "Wolf": set()}

    route(_from("Wolf", host="den.host"))

    assert mock_config.blocked_users == {"W*": set(), "Wolf": {"den.host"}}


def test_word_pattern_blocks_message(route, mock_config):
    mock_config.blocked_words = ["free*money"]

    assert route(_from("Fox", "get FREE easy money")) is False
    assert route(_from("Fox", "free time")) is True


def test_own_game_chat_is_never_blocked(route, mock_config):
    mock_config.blocked_users = {"*": set()}
    mock_config.blocked_words = ["*"]
    message = IncomingMessage(
        author=IrcUser("test nick"),
        target="#chan",
        content="/block del *",
        from_game=True,
    )

    assert route(message) is True
