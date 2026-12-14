import asyncio
import threading
from unittest.mock import Mock, patch

import inject
import pytest

from pysaic.config import Channel, Config, Server
from pysaic.entities import ChatUser, ChatUsers, IncomingQueue, OutgoingQueue
from pysaic.state import State
from pysaic.ui.app import App


@pytest.fixture()
def fallback_loop():
    """
    Loop injected into code under test when the test itself is synchronous
    (no running loop). Closed after the test so nothing leaks.
    """
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


def _current_loop(fallback: asyncio.AbstractEventLoop):
    # async tests: the loop pytest-asyncio is running the test in
    try:
        return asyncio.get_running_loop()
    except RuntimeError:
        return fallback


@pytest.fixture()
def user():
    return ChatUser("test nick")


@pytest.fixture()
def chat_users(user):
    return ChatUsers({"test nick": user})


@pytest.fixture()
def mock_state(chat_users):
    mock_state = Mock()
    mock_state.nick = "test nick"
    mock_state.chat_users = chat_users
    mock_state.is_in_channel.is_set.return_value = True
    mock_state.pending_updates = {}
    mock_state.sent_achievements = set()
    mock_state.game_location = None
    mock_state.player_update_task = None
    mock_state.last_synced_hazard = None
    mock_state.is_under_network_destruction = False
    mock_state.state_lock = threading.Lock()
    mock_state.player.in_game = True
    mock_state.player.afk = False
    mock_state.pending_travel = None
    return mock_state


@pytest.fixture()
def mock_ui():
    mock_ui = Mock()
    mock_ui.users_list_scroll.get.return_value = (0.0, 0.0)
    return mock_ui


@pytest.fixture()
def mock_incoming_queue():
    return Mock()


@pytest.fixture()
def mock_outgoing_queue():
    return Mock()


@pytest.fixture(scope="session")
def mock_server():
    with patch.object(Server, "save_config", return_value=None):
        config = Server.create_default()
        config["channels"] = [Channel(**data) for data in config["channels"]]
        yield Server(**config)


@pytest.fixture()
def mock_config():
    mock_config = Mock()
    mock_config.nick = "test nick"
    mock_config.current_faction = "test faction"
    mock_config.sync_hazards = True
    mock_config.sync_hazards_cooldown = 5
    mock_config.block_trades = False
    return mock_config


@pytest.fixture(scope="function", autouse=True)
def setup_injector(
    mock_ui,
    mock_state,
    mock_incoming_queue,
    mock_outgoing_queue,
    mock_config,
    fallback_loop,
):
    def binder(binder):
        binder.bind(App, mock_ui)
        binder.bind(State, mock_state)
        binder.bind(IncomingQueue, mock_incoming_queue)
        binder.bind(OutgoingQueue, mock_outgoing_queue)
        binder.bind(Config, mock_config)
        binder.bind_to_provider(
            asyncio.AbstractEventLoop, lambda: _current_loop(fallback_loop)
        )

    if inject.is_configured():
        inject.clear()

    return inject.configure(binder)
