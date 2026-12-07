from dataclasses import asdict
from unittest.mock import Mock, patch

import pytest

from pysaic.config import ColorsConfig, Config, FontConfig
from pysaic.history.service import ChatHistory


@pytest.fixture
def mock_state():
    state = Mock()
    # no database: every history call does nothing and returns nothing
    state.history = ChatHistory()
    return state


@pytest.fixture(scope="session")
def mock_config(mock_server):
    with patch("pysaic.config.random_name") as mock_random_name:
        mock_random_name.return_value = "test_user"

        with patch.object(Config, "save_config", return_value=None):
            config_dict = Config.default_config()
            config_dict["server"] = mock_server
            config_dict["colors"] = asdict(ColorsConfig())
            config_dict["font"] = asdict(FontConfig())

            config = Config.create_instance_from_config(config_dict)
            yield config


@pytest.fixture
def mock_incoming_queue():
    return Mock()


@pytest.fixture
def mock_outgoing_queue():
    return Mock()


@pytest.fixture(scope="function")
def ui_app(mock_state, mock_config, mock_incoming_queue, mock_outgoing_queue):
    from pysaic.ui.app import App

    app = App(
        state=mock_state,
        config=mock_config,
        incoming_queue=mock_incoming_queue,
        outgoing_queue=mock_outgoing_queue,
    )
    app.enable_input()
    yield app
    app.quit()
    app.destroy()


def test_nick_autocomplete_empty_input(ui_app):
    ui_app.pysaic_state.chat_users = {"foo": None, "bar": None}

    ui_app._nick_auto_complete(None)

    assert ui_app.input_message.get() == ""


def test_nick_autocomplete_input_start_with_one_letter_of_user_name(ui_app):
    ui_app.pysaic_state.chat_users = {"foo": None, "bar": None}
    ui_app.input_message.insert(0, "f")

    ui_app._nick_auto_complete(None)

    assert ui_app.input_message.get() == "f"


@pytest.mark.parametrize(
    "input_value, expected_result", (("@fo", "@foo"), ("fo", "foo"))
)
def test_nick_autocomplete_input_start_with_two_letters_of_user_name(
    ui_app, input_value, expected_result
):
    ui_app.pysaic_state.chat_users = {"foo": None, "bar": None}
    ui_app.input_message.insert(0, input_value)

    ui_app._nick_auto_complete(None)

    assert ui_app.input_message.get() == expected_result


@pytest.mark.parametrize(
    "input_value, expected_result",
    (("something @fo", "something @foo"), ("something fo", "something foo")),
)
def test_nick_autocomplete_input_start_with_something_and_two_letters_of_user_name(
    ui_app, input_value, expected_result
):
    ui_app.pysaic_state.chat_users = {"foo": None, "bar": None}
    ui_app.input_message.insert(0, input_value)
    ui_app.input_message.index("end")

    ui_app._nick_auto_complete(None)

    assert ui_app.input_message.get() == expected_result


@pytest.mark.parametrize(
    "input_value, expected_result",
    (
        (
            "something @foo and @ba",
            "something @foo and @bar",
        ),
        (
            "something foo and ba",
            "something foo and bar",
        ),
        (
            "something foo and @ba",
            "something foo and @bar",
        ),
        (
            "something @foo and ba",
            "something @foo and bar",
        ),
    ),
)
def test_nick_autocomplete_another_nick_at_the_end(
    ui_app, input_value, expected_result
):
    ui_app.pysaic_state.chat_users = {"foo": None, "bar": None}
    ui_app.input_message.insert(0, input_value)
    ui_app.input_message.index("end")

    ui_app._nick_auto_complete(None)

    assert ui_app.input_message.get() == expected_result


@pytest.mark.parametrize(
    "input_value, index_position, expected_result",
    (
        (
            "something @fo and @bar",
            13,
            "something @foo and @bar",
        ),
        (
            "something fo and bar",
            12,
            "something foo and bar",
        ),
        (
            "something fo and @bar",
            12,
            "something foo and @bar",
        ),
        (
            "something @fo and bar",
            13,
            "something @foo and bar",
        ),
    ),
)
def test_nick_autocomplete_another_nick_at_the_beginning(
    ui_app, input_value, index_position, expected_result
):
    ui_app.pysaic_state.chat_users = {"foo": None, "bar": None}
    ui_app.input_message.insert(0, input_value)
    ui_app.input_message.icursor(index_position)

    ui_app._nick_auto_complete(None)

    assert ui_app.input_message.get() == expected_result


def test_show_chat_lines_adds_lines_to_main_chat(ui_app):
    from datetime import datetime

    from pysaic.ui.history.renderer import ChatLine

    ui_app.show_chat_lines(
        [ChatLine(created_at=datetime(2026, 12, 7, 13, 5), content="hello")]
    )

    assert "hello" in ui_app.messages_list.get("1.0", "end")


def test_scroll_chat_to_end_shows_last_line(ui_app):
    with patch.object(ui_app.messages_list, "see") as see:
        ui_app.scroll_chat_to_end()

    see.assert_called_once_with("end")


def test_append_irc_log_writes_to_irc_window(ui_app):
    from tkinter import Text

    # the real window only exists with PYSAIC_DEBUG=1
    ui_app.irc_messages_list = Text(ui_app, state="disabled")

    ui_app.append_irc_log("[13:05:00] PING :server")

    text = ui_app.irc_messages_list.get("1.0", "end")
    assert "[13:05:00] PING :server" in text
    assert ui_app.irc_messages_list.cget("state") == "disabled"
