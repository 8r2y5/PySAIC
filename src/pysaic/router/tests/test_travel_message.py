"""
Travel message timing: the roll happens on the map change, the message
waits for the region of the new map (or goes out without it).
"""

import asyncio
from unittest.mock import Mock, patch

import pytest

from pysaic.config import (
    TRAVEL_MESSAGE_DEFAULT_CHANCE,
    TRAVEL_MESSAGE_MIN_CHANCE,
    clamp_travel_message_chance,
)
from pysaic.entities import ChatUser, IncomingEvent, TravelInfo
from pysaic.enums import GameEvents, LocationEnum
from pysaic.router import game_event_router
from pysaic.router.game_event_router import GameEventRouter

ROOKIE_VILLAGE = "esc_smart_terrain_2_12"
VEHICLE_GRAVEYARD = "gar_smart_terrain_3_7"


@pytest.fixture
def route(mock_state, mock_config, mock_ui, chat_users):
    mock_state.is_game_running = False
    mock_state.player.location = LocationEnum.l01_escape
    mock_state.player.region = ROOKIE_VILLAGE
    chat_users["test nick"] = ChatUser(
        "test nick", location=LocationEnum.l01_escape
    )
    mock_config.travel_message_chance = 50

    def _route(what, payload):
        router = GameEventRouter(mock_state, mock_config, mock_ui, None)
        router.event = IncomingEvent.create_game_event(what, payload)
        return router

    return _route


@pytest.fixture
def drop_debouncer():
    # the region goes through the player-update debouncer; no loop runs it
    # in these sync tests, so do not leave its coroutine pending
    def _drop(coro, loop):
        coro.close()
        return Mock()

    with patch(
        "pysaic.router.game_event_router.asyncio.run_coroutine_threadsafe",
        side_effect=_drop,
    ):
        yield


def _change_map(route, mock_state, to="l02_garbage"):
    router = route(GameEvents.PLAYER_LOCATION, to)
    with (
        patch.object(router, "_handle_player_generic_field_update"),
        patch.object(router, "_start_travel_message") as start,
    ):
        router._handle_player_location()
    # what _handle_player_generic_field_update would do
    mock_state.player.location = LocationEnum[to]
    if start.called:
        mock_state.pending_travel = start.call_args.args[0]
    return start


def _chat_lines(mock_ui):
    return [
        call.args[0].content
        for call in mock_ui.outgoing_queue.put_nowait.call_args_list
        if not call.args[0].content.startswith("\x01")
    ]


@patch.object(game_event_router, "randint", return_value=1)
def test_roll_waits_for_region(_randint, route, mock_state, mock_ui):
    start = _change_map(route, mock_state)
    assert start.call_args.args[0] == TravelInfo(
        "l01_escape", "l02_garbage", ROOKIE_VILLAGE
    )
    assert _chat_lines(mock_ui) == []


@patch.object(game_event_router, "randint", return_value=2)
def test_no_message_when_roll_misses(_randint, route, mock_state):
    assert not _change_map(route, mock_state).called


@patch("pysaic.router.game_event_router.add_user_update_to_game")
@patch.object(game_event_router, "randint", return_value=1)
def test_region_sends_waiting_message(
    _randint, _update, route, mock_state, mock_ui, drop_debouncer
):
    _change_map(route, mock_state)
    route(GameEvents.PLAYER_REGION, VEHICLE_GRAVEYARD).route()

    lines = _chat_lines(mock_ui)
    assert len(lines) == 1
    assert "test nick" in lines[0]
    assert mock_state.pending_travel is None
    mock_ui.incoming_queue.put_nowait.assert_called_once()


@patch("pysaic.router.game_event_router.add_user_update_to_game")
def test_region_fills_message(
    _update, route, mock_state, mock_ui, drop_debouncer
):
    mock_state.player.location = LocationEnum.l02_garbage
    mock_state.pending_travel = TravelInfo(
        "l01_escape", "l02_garbage", ROOKIE_VILLAGE
    )
    with patch(
        "pysaic.router.game_event_router.TravelMessageUseCase"
    ) as use_case:
        use_case.return_value.execute.return_value = "msg"
        route(GameEvents.PLAYER_REGION, VEHICLE_GRAVEYARD).route()
    travel = use_case.call_args.args[3]
    assert travel.to_region == VEHICLE_GRAVEYARD
    assert travel.from_region == ROOKIE_VILLAGE


@patch("pysaic.router.game_event_router.add_user_update_to_game")
def test_region_of_other_map_does_not_send(
    _update, route, mock_state, mock_ui, drop_debouncer
):
    mock_state.player.location = LocationEnum.l01_escape
    travel = TravelInfo("l01_escape", "l02_garbage")
    mock_state.pending_travel = travel
    route(GameEvents.PLAYER_REGION, ROOKIE_VILLAGE).route()
    assert _chat_lines(mock_ui) == []
    assert mock_state.pending_travel is travel


@patch.object(game_event_router, "randint", return_value=2)
def test_next_map_change_drops_waiting_message(_randint, route, mock_state):
    mock_state.pending_travel = TravelInfo("l01_escape", "l02_garbage")
    _change_map(route, mock_state, to="l02_garbage")
    assert mock_state.pending_travel is None


@pytest.mark.asyncio
async def test_message_goes_out_without_region(route, mock_state, mock_ui):
    travel = TravelInfo("l01_escape", "l02_garbage")
    mock_state.pending_travel = travel
    mock_state.player.location = LocationEnum.l02_garbage
    router = route(GameEvents.PLAYER_LOCATION, "l02_garbage")
    with patch.object(game_event_router, "TRAVEL_REGION_WAIT_SECONDS", 0):
        await router._send_travel_message_without_region(travel)
    assert len(_chat_lines(mock_ui)) == 1
    assert mock_state.pending_travel is None


@pytest.mark.asyncio
async def test_timeout_does_nothing_when_already_sent(
    route, mock_state, mock_ui
):
    travel = TravelInfo("l01_escape", "l02_garbage")
    mock_state.pending_travel = None  # region already sent it
    router = route(GameEvents.PLAYER_LOCATION, "l02_garbage")
    with patch.object(game_event_router, "TRAVEL_REGION_WAIT_SECONDS", 0):
        await router._send_travel_message_without_region(travel)
    assert _chat_lines(mock_ui) == []


@pytest.mark.asyncio
async def test_start_schedules_timeout(route, mock_state, mock_ui):
    travel = TravelInfo("l01_escape", "l02_garbage")
    mock_state.player.location = LocationEnum.l02_garbage
    router = route(GameEvents.PLAYER_LOCATION, "l02_garbage")
    with patch.object(game_event_router, "TRAVEL_REGION_WAIT_SECONDS", 0):
        router._start_travel_message(travel)
        assert mock_state.pending_travel is travel
        for _ in range(5):
            await asyncio.sleep(0)
    assert len(_chat_lines(mock_ui)) == 1


@pytest.mark.parametrize(
    "configured, used",
    [(5, TRAVEL_MESSAGE_MIN_CHANCE), (20, 20), (100, 100)],
)
def test_chance_never_below_minimum(
    route, mock_state, mock_config, configured, used
):
    mock_config.travel_message_chance = configured
    with patch.object(game_event_router, "randint", return_value=2) as roll:
        _change_map(route, mock_state)
    roll.assert_called_once_with(1, used)


@pytest.mark.parametrize(
    "value, expected",
    [
        (1, TRAVEL_MESSAGE_MIN_CHANCE),
        (0, TRAVEL_MESSAGE_MIN_CHANCE),
        (-3, TRAVEL_MESSAGE_MIN_CHANCE),
        ("40", 40),
        (200, 200),
        ("abc", TRAVEL_MESSAGE_DEFAULT_CHANCE),
        (None, TRAVEL_MESSAGE_DEFAULT_CHANCE),
    ],
)
def test_clamp_travel_message_chance(value, expected):
    assert clamp_travel_message_chance(value) == expected
