from unittest.mock import Mock, call, patch

import pytest

from pysaic.config import Channel
from pysaic.entities import ChatUser, IncomingEvent
from pysaic.enums import AppEventEnum
from pysaic.router.app_event_router import AppEventRouter


@pytest.fixture
def mock_ui():
    return Mock()


@pytest.fixture
def app_event_router(mock_state, mock_config, mock_ui):
    return AppEventRouter(mock_state, mock_config, mock_ui, Mock())


@pytest.mark.parametrize("got_password", (True, False))
@patch(
    "pysaic.router.app_event_router.AppEventRouter._handle_nickname_changed_collision"
)
@patch("pysaic.router.app_event_router.AppEventRouter._add_information_text")
@patch("pysaic.router.app_event_router.AppEventRouter._update_ui_user_list")
@patch("pysaic.router.app_event_router.logger")
def test__handle_nickname_changed_nick_conflict_no_password(
    mock_logger,
    mock__update_ui_user_list,
    mock__add_information_text,
    mock__handle_nickname_changed_collision,
    mock_state,
    mock_config,
    app_event_router,
    got_password,
):
    # given
    mock_state.nick = "old_nick"
    mock_config.nick = "old_nick"
    mock_state.chat_users = {
        "old_nick": ChatUser(name="old_nick"),
        "new_nick": ChatUser(name="new_nick"),
    }
    event = IncomingEvent.create_app_event(
        what=AppEventEnum.NICKNAME_CHANGED,
        payload={"nick": "new_nick", "got_password": got_password},
    )

    # when
    app_event_router.event = event
    app_event_router._handle_nickname_changed()

    # then
    assert mock_state.nick == "old_nick"
    assert mock_config.nick == "old_nick"
    assert mock_logger.mock_calls == [
        call.debug("Handling NICKNAME_CHANGED event"),
    ]
    mock_config.save_config.assert_not_called()
    mock__update_ui_user_list.assert_not_called()
    mock__add_information_text.assert_not_called()
    mock__handle_nickname_changed_collision.assert_called_once_with("new_nick")


@patch("pysaic.router.app_event_router.AppEventRouter._add_information_text")
@patch("pysaic.router.app_event_router.AppEventRouter._update_ui_user_list")
@patch("pysaic.router.app_event_router.logger")
def test__handle_nickname_changed_happy_path_with_password_no_other_nick(
    mock_logger,
    mock__update_ui_user_list,
    mock__add_information_text,
    mock_state,
    mock_ui,
    mock_config,
    app_event_router,
):
    # given
    mock_state.nick = "old_nick"
    mock_state.player.create_chat_user.return_value = ChatUser(
        name="test_new_nick"
    )
    mock_config.nick = "old_nick"
    mock_state.chat_users = {
        "old_nick": ChatUser(name="old_nick"),
    }
    event = IncomingEvent.create_app_event(
        what=AppEventEnum.NICKNAME_CHANGED,
        payload={"nick": "test_new_nick", "got_password": True},
    )

    # when
    app_event_router.event = event
    app_event_router._handle_nickname_changed()

    # then
    assert mock_state.nick == "test_new_nick"
    assert mock_config.nick == "old_nick"
    mock_config.save_config.assert_not_called()
    assert mock_logger.mock_calls == [
        call.debug("Handling NICKNAME_CHANGED event"),
        call.debug(
            'Recovering nick to "%s", temporary switching to %r',
            "old_nick",
            "test_new_nick",
        ),
    ]
    mock__update_ui_user_list.assert_called_once_with()
    mock__add_information_text.assert_called_once_with(
        "Nick changed to 'test_new_nick'"
    )
    mock_state.player.create_chat_user.assert_called_once_with()
    assert mock_state.chat_users.keys() == {"test_new_nick"}
    assert mock_state.chat_users["test_new_nick"].name == "test_new_nick"


@patch("pysaic.router.app_event_router.AppEventRouter._add_information_text")
@patch("pysaic.router.app_event_router.AppEventRouter._update_ui_user_list")
@patch("pysaic.router.app_event_router.logger")
def test__handle_nickname_changed_happy_path_no_password_no_other_nick(
    mock_logger,
    mock__update_ui_user_list,
    mock__add_information_text,
    mock_state,
    mock_ui,
    mock_config,
    app_event_router,
):
    # given
    mock_state.nick = "old_nick"
    mock_state.player.create_chat_user.return_value = ChatUser(
        name="test_new_nick"
    )
    mock_config.nick = "old_nick"
    mock_state.chat_users = {
        "old_nick": ChatUser(name="old_nick"),
    }
    event = IncomingEvent.create_app_event(
        what=AppEventEnum.NICKNAME_CHANGED,
        payload={"nick": "test_new_nick", "got_password": False},
    )

    # when
    app_event_router.event = event
    app_event_router._handle_nickname_changed()

    # then
    assert mock_state.nick == "test_new_nick"
    assert mock_config.nick == "old_nick"

    assert mock_logger.mock_calls == [
        call.debug("Handling NICKNAME_CHANGED event"),
        call.debug(
            'Recovering nick to "%s", temporary switching to %r',
            "old_nick",
            "test_new_nick",
        ),
    ]
    mock__update_ui_user_list.assert_called_once_with()
    mock__add_information_text.assert_called_once_with(
        "Nick changed to 'test_new_nick'"
    )
    mock_state.player.create_chat_user.assert_called_once_with()
    assert mock_state.chat_users.keys() == {"test_new_nick"}
    assert mock_state.chat_users["test_new_nick"].name == "test_new_nick"


def _channel_change_router(mock_config, mock_ui):
    mock_config.server.channels = [
        Channel(name="#old", description="Old"),
        Channel(name="#new", description="New", password="secret"),
    ]
    mock_config.server.previous_channel = "#old"
    router = AppEventRouter(Mock(), mock_config, mock_ui, Mock())
    return router, mock_ui.outgoing_queue


@patch("pysaic.router.app_event_router.AppEventRouter._add_information_text")
def test_channel_change_reloads_main_tab_with_new_channel(
    mock__add_information_text, mock_config, mock_ui
):
    # given
    router, outgoing_queue = _channel_change_router(mock_config, mock_ui)
    order = Mock()
    order.attach_mock(mock_ui.reload_main_tab, "reload")
    order.attach_mock(mock__add_information_text, "notice")

    # when
    router._handle_game_channel_change("New")

    # then
    assert mock_config.server.previous_channel == "#new"
    assert order.mock_calls == [
        call.reload(),
        call.notice("Channel changed to New"),
    ]
    assert outgoing_queue.put_nowait.call_count == 2


@patch("pysaic.router.app_event_router.AppEventRouter._add_information_text")
def test_same_channel_does_not_reload_main_tab(
    mock__add_information_text, mock_config, mock_ui
):
    # given
    router, outgoing_queue = _channel_change_router(mock_config, mock_ui)

    # when
    router._handle_game_channel_change("Old")

    # then
    mock_ui.reload_main_tab.assert_not_called()
    mock__add_information_text.assert_not_called()
    outgoing_queue.put_nowait.assert_not_called()
