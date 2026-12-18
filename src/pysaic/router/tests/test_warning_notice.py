"""Warnings: their own chat colour (tag), game line and history type."""

from unittest.mock import patch

import pytest

from pysaic.entities import IncomingEvent
from pysaic.enums import HistoryMessageEnum
from pysaic.router.router import Router

ROUTER = "pysaic.router.router"


@pytest.fixture()
def router(mock_state, mock_config, mock_ui):
    return Router(mock_state, mock_config, mock_ui, None)


@pytest.fixture()
def game_lines():
    with (
        patch(f"{ROUTER}.add_information_message_to_game") as information,
        patch(f"{ROUTER}.add_warning_message_to_game") as warning,
        patch(f"{ROUTER}.add_error_message_to_game") as error,
    ):
        yield {"information": information, "warning": warning, "error": error}


def _shown_tags(mock_ui):
    chat_lines = mock_ui.show_chat_lines.call_args.args[0]
    return chat_lines[0].content_tags


@pytest.mark.parametrize(
    ("event", "tag", "game_line"),
    (
        (
            IncomingEvent.create_information_event("hello"),
            "Information",
            "information",
        ),
        (IncomingEvent.create_warning_event("hello"), "Warning", "warning"),
        (IncomingEvent.create_error_event("hello"), "Error", "error"),
    ),
)
def test_notice_gets_its_own_tag_and_game_line(
    router, mock_ui, game_lines, event, tag, game_line
):
    router._add_information_event(event)

    assert _shown_tags(mock_ui) == [tag]
    for name, sender in game_lines.items():
        if name == game_line:
            sender.assert_called_once_with("hello")
        else:
            sender.assert_not_called()


def test_only_chat_warning_is_not_sent_to_game(router, mock_ui, game_lines):
    event = IncomingEvent.create_warning_event("hello")
    event.target = "only_chat"

    router._add_information_event(event)

    assert _shown_tags(mock_ui) == ["Warning"]
    game_lines["warning"].assert_not_called()


def test_warning_text_is_kept_as_warning_in_game_history(
    router, mock_state, mock_ui, game_lines
):
    router._add_warning_text("Seek shelter")

    assert _shown_tags(mock_ui) == ["Warning"]
    game_lines["warning"].assert_called_once_with("Seek shelter")
    assert (
        mock_state.add_message.call_args.args[0] == HistoryMessageEnum.warning
    )
    assert mock_state.add_message.call_args.args[2] == "Seek shelter"
