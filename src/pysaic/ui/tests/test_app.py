from dataclasses import asdict
from unittest.mock import Mock, patch

import pytest

from pysaic.config import ColorsConfig, Config, FontConfig
from pysaic.entities import ChatUser, ChatUsers, OutgoingMessage
from pysaic.history.service import ChatHistory
from pysaic.use_cases.ui.our_priv_message import OurPrivMessageUseCase


@pytest.fixture
def mock_state():
    state = Mock()
    # no database: every history call does nothing and returns nothing
    state.history = ChatHistory()
    state.chat_users = ChatUsers({})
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


def _type_and_send(app, text):
    app.input_message.delete(0, "end")
    app.input_message.insert(0, text)
    app._send_message(input_entry=app.input_message)


def _queued_events(app):
    return [
        call.args[0].event
        for call in app.incoming_queue.put_nowait.call_args_list
    ]


def test_input_mode_starts_in_say(ui_app):
    assert ui_app.input_mode_label.cget("text") == "[Say]"


def test_whisper_switches_to_private_tab_without_sending(ui_app):
    _type_and_send(ui_app, "/w Zib")

    assert ui_app.tabbed_chat.get_current_tab_id() == "Zib"
    assert ui_app.input_mode_label.cget("text") == "[Zib]"
    assert ui_app.input_message.get() == ""
    ui_app.incoming_queue.put_nowait.assert_not_called()


def test_whisper_mode_sends_plain_text_to_the_nick(ui_app):
    from pysaic.enums import AppEventEnum

    _type_and_send(ui_app, "/w Zib hi")
    _type_and_send(ui_app, "and more")

    events = _queued_events(ui_app)
    assert [event.what for event in events] == [AppEventEnum.OUR_MESSAGE] * 2
    assert [event.payload for event in events] == [
        {"content": "hi", "target": "Zib"},
        {"content": "and more", "target": "Zib"},
    ]


def test_whisper_mode_still_runs_other_commands(ui_app):
    from pysaic.enums import AppEventEnum

    _type_and_send(ui_app, "/w Zib")
    _type_and_send(ui_app, "/trade Zib")

    (event,) = _queued_events(ui_app)
    assert event.what == AppEventEnum.COMMAND
    assert event.payload == "trade Zib"


def test_say_goes_back_to_channel(ui_app):
    _type_and_send(ui_app, "/w Zib")
    _type_and_send(ui_app, "/s hello all")

    assert ui_app.tabbed_chat.get_current_tab_id() == "main"
    assert ui_app.input_mode_label.cget("text") == "[Say]"
    (event,) = _queued_events(ui_app)
    assert event.payload == {"content": "hello all", "target": ""}


def test_whisper_reuses_open_tab_whatever_the_case(ui_app):
    _type_and_send(ui_app, "/w Zib")
    _type_and_send(ui_app, "/s")
    _type_and_send(ui_app, "/w zib")

    assert ui_app.tabbed_chat.get_current_tab_id() == "Zib"
    assert list(ui_app.tabbed_chat.tabs) == ["main", "Zib"]


def test_bad_whisper_nick_is_refused(ui_app):
    _type_and_send(ui_app, "/w %c[255,0,0,0]x hi")

    assert ui_app.tabbed_chat.get_current_tab_id() == "main"
    assert list(ui_app.tabbed_chat.tabs) == ["main"]
    (event,) = _queued_events(ui_app)
    assert "valid nick" in str(vars(event))


def test_switching_tab_updates_input_mode(ui_app):
    _type_and_send(ui_app, "/w Zib")
    ui_app.tabbed_chat.notebook.select(ui_app.tabbed_chat.get_tab("main"))
    ui_app.update()

    assert ui_app.input_mode_label.cget("text") == "[Say]"


def _type_then_space(app, text):
    app.input_message.delete(0, "end")
    app.input_message.insert(0, text)
    return app._switch_input_mode_on_space(None)


def test_space_after_whisper_nick_switches_right_away(ui_app):
    result = _type_then_space(ui_app, "/w Popov")

    assert result == "break"
    assert ui_app.input_message.get() == ""
    assert ui_app.tabbed_chat.get_current_tab_id() == "Popov"
    assert ui_app.input_mode_label.cget("text") == "[Popov]"
    ui_app.incoming_queue.put_nowait.assert_not_called()


def test_space_after_say_switches_back(ui_app):
    _type_then_space(ui_app, "/w Popov")
    result = _type_then_space(ui_app, "/s")

    assert result == "break"
    assert ui_app.tabbed_chat.get_current_tab_id() == "main"
    assert ui_app.input_mode_label.cget("text") == "[Say]"


@pytest.mark.parametrize(
    "text", ("/w", "/w Popov hi", "hello", "/trade Popov", "/w bad%nick")
)
def test_space_elsewhere_types_a_space(ui_app, text):
    assert _type_then_space(ui_app, text) is None
    assert ui_app.input_message.get() == text
    assert ui_app.tabbed_chat.get_current_tab_id() == "main"


def test_whisper_prefix_uses_direct_message_color(ui_app):
    _type_and_send(ui_app, "/w Popov")
    colors = ui_app.pysaic_config.colors

    assert ui_app.input_mode_label.cget("foreground") == (
        colors.content.direct_message
    )
    assert ui_app.input_mode_label.cget("background") == (
        colors.background.content
    )


def test_prefix_sits_inside_the_input_box(ui_app):
    assert ui_app.input_mode_label.master is ui_app.input_box
    assert ui_app.input_message.master is ui_app.input_box


def test_reply_whispers_last_sender(ui_app):
    ui_app.pysaic_state.last_private_message_from = "Popov"

    _type_and_send(ui_app, "/r")

    assert ui_app.tabbed_chat.get_current_tab_id() == "Popov"
    assert ui_app.input_mode_label.cget("text") == "[Popov]"


def test_reply_with_message_sends_it(ui_app):
    ui_app.pysaic_state.last_private_message_from = "Popov"

    _type_and_send(ui_app, "/reply on my way")

    (event,) = _queued_events(ui_app)
    assert event.payload == {"content": "on my way", "target": "Popov"}


def test_reply_on_space_switches(ui_app):
    ui_app.pysaic_state.last_private_message_from = "Popov"

    assert _type_then_space(ui_app, "/r") == "break"
    assert ui_app.tabbed_chat.get_current_tab_id() == "Popov"


@pytest.mark.parametrize("last_partner", (None, "", "bad%nick"))
def test_reply_without_partner_goes_to_reply_command(ui_app, last_partner):
    from pysaic.enums import AppEventEnum

    ui_app.pysaic_state.last_private_message_from = last_partner

    _type_and_send(ui_app, "/r hi")

    assert ui_app.tabbed_chat.get_current_tab_id() == "main"
    (event,) = _queued_events(ui_app)
    assert event.what == AppEventEnum.COMMAND
    assert event.payload == "r hi"


SPECIAL_NICK = "AnatoliY-[DEADCITYSNIPERFORCE]"


@pytest.mark.parametrize(
    "input_value, expected_result",
    (
        ("hi Anat", f"hi {SPECIAL_NICK}"),
        ("hi @Anat", f"hi @{SPECIAL_NICK}"),
        ("hi AnatoliY-[DEAD", f"hi {SPECIAL_NICK}"),
        ("hi @AnatoliY-[", f"hi @{SPECIAL_NICK}"),
    ),
)
def test_nick_autocomplete_nick_with_special_characters(
    ui_app, input_value, expected_result
):
    ui_app.pysaic_state.chat_users = {SPECIAL_NICK: None, "bar": None}
    ui_app.input_message.insert(0, input_value)

    ui_app._nick_auto_complete(None)

    assert ui_app.input_message.get() == expected_result


def test_nick_autocomplete_cycles_through_nick_with_special_characters(ui_app):
    ui_app.pysaic_state.chat_users = {SPECIAL_NICK: None, "Boris": None}
    ui_app.input_message.insert(0, "hi @Anat")

    seen = []
    for _ in range(3):
        ui_app._nick_auto_complete(None)
        seen.append(ui_app.input_message.get())

    assert seen == [
        f"hi @{SPECIAL_NICK}",
        "hi @Boris",
        f"hi @{SPECIAL_NICK}",
    ]


def _tab_text(app, tab_id):
    return app.tabbed_chat.get_tab(tab_id).messages_list.get("1.0", "end-1c")


def _send_from_game(app, target, content):
    me = ChatUser("brzys")
    OurPrivMessageUseCase(
        ChatUsers({"brzys": me}), app, OutgoingMessage(target, content), me
    ).execute()


def test_message_sent_from_game_goes_to_private_tab(ui_app):
    _send_from_game(ui_app, "Kovboy", "coooo xDDDD")

    assert "brzys -> Kovboy: coooo xDDDD" in _tab_text(ui_app, "Kovboy")
    assert "coooo" not in _tab_text(ui_app, "main")
    assert ui_app.tabbed_chat.get_current_tab_id() == "main"


def test_private_tab_is_shared_whatever_the_case(ui_app):
    _send_from_game(ui_app, "kovboy", "first")
    tab, created = ui_app.tabbed_chat.add_tab("Kovboy", "Kovboy")
    ui_app.tabbed_chat.notify_new_message("Kovboy")

    assert not created
    assert tab is ui_app.tabbed_chat.get_tab("kovboy")
    assert list(ui_app.tabbed_chat.tabs) == ["main", "kovboy"]
    assert ui_app.tabbed_chat.tabs["kovboy"]["has_unread_messages"]


def test_private_tab_takes_nick_from_user_list(ui_app):
    ui_app.pysaic_state.chat_users = ChatUsers({"Kovboy": ChatUser("Kovboy")})
    _type_and_send(ui_app, "/w kovBOY hi")

    assert list(ui_app.tabbed_chat.tabs) == ["main", "Kovboy"]
    assert ui_app.input_mode_label.cget("text") == "[Kovboy]"
    (event,) = _queued_events(ui_app)
    assert event.payload == {"content": "hi", "target": "Kovboy"}
