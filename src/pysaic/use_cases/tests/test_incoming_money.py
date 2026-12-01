"""Checks before money from another player is added in game."""

from unittest.mock import Mock, patch

import pytest

from pysaic.entities import ChatUser, ChatUsers, IncomingMessage, IrcUser
from pysaic.settings import END_OF_ACTOR_CHARACTER
from pysaic.use_cases.money_transfer import IncomingMoneyTransferUseCase

MODULE = "pysaic.use_cases.money_transfer"
VALID = f"actor_stalker pay {END_OF_ACTOR_CHARACTER} 1500"


@pytest.fixture
def run(mock_state, mock_config):
    mock_state.is_game_running = True
    mock_state.nick = "me"
    mock_state.chat_users = ChatUsers(
        {"me": ChatUser("me"), "Friend": ChatUser("Friend")}
    )
    mock_config.block_money_transfer = False

    def _run(content, author="Friend"):
        event = IncomingMessage(
            author=IrcUser(author, "u", "host"), target="me", content=content
        )
        with (
            patch(f"{MODULE}.add_money_to_user") as add_money,
            patch(f"{MODULE}.enable_disable"),
            patch.object(IncomingMoneyTransferUseCase, "_add_message_to_ui"),
        ):
            IncomingMoneyTransferUseCase(
                mock_state, mock_config, Mock(), event
            ).execute()
        return add_money

    return _run


def test_valid_transfer_adds_money(run, mock_state):
    add_money = run(VALID)
    add_money.assert_called_once()
    assert add_money.call_args.args[0] == "Friend"
    assert add_money.call_args.args[3] == "1500"
    mock_state.add_message.assert_called_once()


def test_transfer_from_unknown_user_still_works(run):
    add_money = run(VALID, author="Stranger")
    assert add_money.call_args.args[0] == "Stranger"


def test_not_in_game_adds_nothing(run, mock_state):
    mock_state.is_game_running = False
    run(VALID).assert_not_called()


def test_blocked_setting_adds_nothing(run, mock_config):
    mock_config.block_money_transfer = True
    run(VALID).assert_not_called()


@pytest.mark.parametrize(
    "content",
    [
        "pay 1500",
        f"actor_stalker pay {END_OF_ACTOR_CHARACTER} lots",
        f"actor_stalker give {END_OF_ACTOR_CHARACTER} 1500",
        f"actor_stalker pay {END_OF_ACTOR_CHARACTER} -100",
    ],
)
def test_malformed_transfer_adds_nothing(run, content):
    run(content).assert_not_called()
