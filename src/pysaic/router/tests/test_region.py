"""
The map region (smart terrain id) travels: game -> app -> other players
(SAICREGION CTCP) -> their app -> their in-game user list.
"""

import asyncio
import contextlib
from unittest.mock import AsyncMock, patch

import pytest

from pysaic.controllers.game import serialize_chat_user, short_map_name
from pysaic.entities import ChatUser, IncomingEvent, IncomingMessage, IrcUser
from pysaic.enums import GameEvents, LocationEnum
from pysaic.router.game_event_router import GameEventRouter
from pysaic.router.incoming_router import IncomingRouter
from pysaic.script_reader import router as script_router
from pysaic.script_reader.entities import Region

ROOKIE_VILLAGE = "esc_smart_terrain_2_12"


def _sent_contents(mock_ui):
    return [
        call.args[0].content.strip("\x01")
        for call in mock_ui.outgoing_queue.put_nowait.call_args_list
    ]


@contextlib.contextmanager
def run_debouncer():
    # the debouncer's coroutine runs on the test's own loop
    with patch(
        "pysaic.router.game_event_router.asyncio.run_coroutine_threadsafe",
        side_effect=lambda coro, loop: asyncio.ensure_future(coro),
    ):
        yield


@pytest.fixture
def game_router(mock_state, mock_config, mock_ui):
    mock_state.player.location = LocationEnum.l01_escape
    mock_state.player.region = ""

    def _route(what, payload):
        router = GameEventRouter(mock_state, mock_config, mock_ui, None)
        router.event = IncomingEvent.create_game_event(what, payload)
        return router

    return _route


@pytest.fixture
def ctcp(mock_state, mock_config, mock_ui):
    mock_config.blocked_users = {}
    mock_config.blocked_words = []

    def _route(author, content):
        message = IncomingMessage(
            author=IrcUser(author, "u", "host"),
            target="#chan",
            content=f"\x01{content}\x01",
        )
        with (
            patch("pysaic.router.incoming_router.add_user_update_to_game"),
            patch.object(IncomingRouter, "_update_ui_user_list"),
        ):
            IncomingRouter(mock_state, mock_config, mock_ui, event=message)()

    return _route


# --- from the game ----------------------------------------------------------


@pytest.mark.asyncio
async def test_region_line_from_game_reaches_app(mock_state):
    mock_state.got_first_handshake.is_set.return_value = True
    with patch(
        "pysaic.script_reader.handlers.region_use_case", new=AsyncMock()
    ) as use_case:
        await script_router.router.dispatch(f"Region/{ROOKIE_VILLAGE}")
    assert use_case.await_args.args[0] == Region(ROOKIE_VILLAGE)


@pytest.mark.asyncio
async def test_empty_region_line_from_game(mock_state):
    mock_state.got_first_handshake.is_set.return_value = True
    with patch(
        "pysaic.script_reader.handlers.region_use_case", new=AsyncMock()
    ) as use_case:
        await script_router.router.dispatch("Region/")
    assert use_case.await_args.args[0] == Region("")


@pytest.mark.asyncio
@patch("pysaic.router.game_event_router.add_user_update_to_game")
async def test_new_region_is_sent_to_channel(
    update_game, game_router, mock_state, mock_ui, chat_users
):
    with run_debouncer():
        game_router(GameEvents.PLAYER_REGION, ROOKIE_VILLAGE).route()
        assert mock_state.player.region == ROOKIE_VILLAGE
        assert chat_users["test nick"].region == ROOKIE_VILLAGE
        update_game.assert_called_once_with(chat_users["test nick"])
        # nothing goes out before the debouncer fires
        assert _sent_contents(mock_ui) == []
        await mock_state.player_update_task

    assert _sent_contents(mock_ui) == [f"SAICREGION 1/{ROOKIE_VILLAGE}"]
    assert mock_state.pending_updates == {}


@pytest.mark.asyncio
@patch("pysaic.router.game_event_router.randint", return_value=2)
@patch("pysaic.router.game_event_router.add_user_update_to_game")
async def test_map_change_sends_location_and_region_in_one_sync(
    _update_game, _randint, game_router, mock_state, mock_ui, chat_users
):
    mock_state.player.get_avatar.return_value = "crc_icon_stalker_1"
    mock_state.get_player_state.return_value = "0"
    chat_users["test nick"].location = LocationEnum.l01_escape
    chat_users["test nick"].region = ROOKIE_VILLAGE
    mock_state.player.region = ROOKIE_VILLAGE
    garbage_region = "gar_smart_terrain_3_5"

    with run_debouncer():
        game_router(GameEvents.PLAYER_LOCATION, "l02_garbage").route()
        game_router(GameEvents.PLAYER_REGION, garbage_region).route()
        await mock_state.player_update_task

    sent = _sent_contents(mock_ui)
    assert len(sent) == 1
    assert sent[0].startswith("SAICSYNC 3/l02_garbage/")
    assert sent[0].endswith(f"/{garbage_region}")
    assert chat_users["test nick"].region == garbage_region


@patch("pysaic.router.game_event_router.add_user_update_to_game")
def test_same_region_is_not_sent_again(
    _update_game, game_router, mock_ui, chat_users
):
    chat_users["test nick"].region = ROOKIE_VILLAGE
    game_router(GameEvents.PLAYER_REGION, ROOKIE_VILLAGE).route()
    assert not any("SAICREGION" in c for c in _sent_contents(mock_ui))


@pytest.mark.asyncio
@patch("pysaic.router.game_event_router.add_user_update_to_game")
async def test_region_is_not_sent_outside_channel(
    _update_game, game_router, mock_state, mock_ui, chat_users
):
    mock_state.is_in_channel.is_set.return_value = False
    with run_debouncer():
        game_router(GameEvents.PLAYER_REGION, ROOKIE_VILLAGE).route()
        await mock_state.player_update_task
    assert chat_users["test nick"].region == ROOKIE_VILLAGE
    assert not any("SAICREGION" in c for c in _sent_contents(mock_ui))


@pytest.mark.parametrize("bad", ["a b", "x/y", "a" * 65, "Деревня"])
@patch("pysaic.router.game_event_router.add_user_update_to_game")
def test_invalid_region_from_game_is_ignored(
    _update_game, game_router, mock_ui, chat_users, bad
):
    game_router(GameEvents.PLAYER_REGION, bad).route()
    assert chat_users["test nick"].region == ""
    assert not any("SAICREGION" in c for c in _sent_contents(mock_ui))


def test_map_change_forgets_old_region(game_router, mock_state, chat_users):
    mock_state.player.region = ROOKIE_VILLAGE
    chat_users["test nick"].region = ROOKIE_VILLAGE
    router = game_router(GameEvents.PLAYER_LOCATION, "l02_garbage")
    with patch.object(router, "_handle_player_generic_field_update"):
        router._handle_player_location()
    assert mock_state.player.region == ""
    assert chat_users["test nick"].region == ""


def test_same_map_keeps_region(game_router, mock_state, chat_users):
    mock_state.player.region = ROOKIE_VILLAGE
    chat_users["test nick"].region = ROOKIE_VILLAGE
    router = game_router(GameEvents.PLAYER_LOCATION, "l01_escape")
    with patch.object(router, "_handle_player_generic_field_update"):
        router._handle_player_location()
    assert mock_state.player.region == ROOKIE_VILLAGE
    assert chat_users["test nick"].region == ROOKIE_VILLAGE


def test_full_sync_carries_region(
    game_router, mock_state, mock_ui, chat_users
):
    mock_state.player.get_avatar.return_value = "crc_icon_stalker_1"
    mock_state.get_player_state.return_value = "0"
    chat_users["test nick"].region = ROOKIE_VILLAGE
    game_router(
        GameEvents.PLAYER_REGION, ROOKIE_VILLAGE
    )._send_saicsync_message()
    sent = _sent_contents(mock_ui)
    assert len(sent) == 1
    assert sent[0].startswith("SAICSYNC 3/")
    assert sent[0].endswith(f"/0/{ROOKIE_VILLAGE}")


def test_full_sync_without_region(game_router, mock_state, mock_ui):
    mock_state.player.get_avatar.return_value = "crc_icon_stalker_1"
    mock_state.get_player_state.return_value = "0"
    game_router(GameEvents.PLAYER_REGION, "")._send_saicsync_message()
    sent = _sent_contents(mock_ui)
    assert len(sent) == 1
    assert sent[0].startswith("SAICSYNC 3/")
    assert sent[0].endswith("/0/")


# --- from other players -----------------------------------------------------


def test_saicsync_v3_sets_region(ctcp, chat_users):
    ctcp(
        "Other",
        f"SAICSYNC 3/l01_escape/random/veteran/Good/0/0/{ROOKIE_VILLAGE}",
    )
    assert chat_users["Other"].location == LocationEnum.l01_escape
    assert chat_users["Other"].region == ROOKIE_VILLAGE
    # same map, region left
    ctcp("Other", "SAICSYNC 3/l01_escape/random/veteran/Good/0/0/")
    assert chat_users["Other"].region == ""


def test_saicsync_v3_new_map_replaces_region(ctcp, chat_users):
    chat_users["Other"] = ChatUser(
        "Other",
        in_game=True,
        location=LocationEnum.l01_escape,
        region=ROOKIE_VILLAGE,
    )
    ctcp(
        "Other",
        "SAICSYNC 3/l02_garbage/random/veteran/Good/0/0/gar_smart_terrain_3_5",
    )
    assert chat_users["Other"].location == LocationEnum.l02_garbage
    assert chat_users["Other"].region == "gar_smart_terrain_3_5"


def test_saicsync_v3_bad_region_keeps_rest(ctcp, chat_users):
    ctcp("Other", "SAICSYNC 3/l02_garbage/random/veteran/Good/0/0/bad id!")
    assert chat_users["Other"].location == LocationEnum.l02_garbage
    assert chat_users["Other"].region == ""


def test_saicsync_v2_keeps_region(ctcp, chat_users):
    chat_users["Other"] = ChatUser(
        "Other",
        in_game=True,
        location=LocationEnum.l01_escape,
        region=ROOKIE_VILLAGE,
    )
    ctcp("Other", "SAICSYNC 2/l01_escape/random/veteran/Good/0/0")
    assert chat_users["Other"].region == ROOKIE_VILLAGE


def test_other_player_region(ctcp, chat_users):
    chat_users["Other"] = ChatUser("Other", in_game=True)
    ctcp("Other", f"SAICREGION 1/{ROOKIE_VILLAGE}")
    assert chat_users["Other"].region == ROOKIE_VILLAGE
    ctcp("Other", "SAICREGION 1/")
    assert chat_users["Other"].region == ""


@pytest.mark.parametrize(
    "content",
    [
        "SAICREGION 2/esc_x",
        "SAICREGION 1/bad id",
        "SAICREGION",
        "SAICREGION 1",
    ],
)
def test_bad_region_from_other_player_is_ignored(ctcp, chat_users, content):
    chat_users["Other"] = ChatUser("Other", in_game=True, region="keep_me")
    ctcp("Other", content)
    assert chat_users["Other"].region == "keep_me"


def test_region_from_unknown_user_is_ignored(ctcp, chat_users):
    ctcp("Stranger", f"SAICREGION 1/{ROOKIE_VILLAGE}")
    assert "Stranger" not in chat_users


def test_other_player_map_change_forgets_region(ctcp, chat_users):
    chat_users["Other"] = ChatUser(
        "Other",
        in_game=True,
        location=LocationEnum.l01_escape,
        region=ROOKIE_VILLAGE,
    )
    ctcp("Other", "SAICLOC 1/l02_garbage")
    assert chat_users["Other"].location == LocationEnum.l02_garbage
    assert chat_users["Other"].region == ""


# --- to the in-game user list ------------------------------------------------


@pytest.mark.parametrize(
    "map_id,expected",
    [
        ("l01_escape", "Co"),
        ("l07_military", "AW"),
        ("l05_bar", "Ro"),
        ("l12_stancia", "SC"),
        ("l12u_control_monolith", "MCC"),
        ("jupiter_underground", "JU"),
        ("l04u_labx18", "X18"),
        ("promzona", "PZ"),
    ],
)
def test_short_map_name(map_id, expected):
    assert short_map_name(LocationEnum[map_id]) == expected


def test_short_map_names_do_not_clash():
    names = [
        short_map_name(loc) for loc in LocationEnum if loc.name != "unknown"
    ]
    assert len(names) == len(set(names))


@pytest.mark.parametrize(
    "show_region,expected",
    [(True, f"l01_escape:{ROOKIE_VILLAGE}:Co"), (False, "l01_escape")],
)
def test_game_user_list_gets_region_only_when_turned_on(
    mock_state, show_region, expected
):
    mock_state.config.in_game_show_region = show_region
    user = ChatUser(
        "Other",
        in_game=True,
        location=LocationEnum.l01_escape,
        region=ROOKIE_VILLAGE,
    )
    assert serialize_chat_user(user).endswith(f" = {expected}")


def test_game_user_list_without_region(mock_state):
    mock_state.config.in_game_show_region = True
    user = ChatUser("Other", in_game=True, location=LocationEnum.l01_escape)
    assert serialize_chat_user(user).endswith(" = l01_escape")


def test_game_user_list_not_in_game(mock_state):
    mock_state.config.in_game_show_region = True
    user = ChatUser("Other", in_game=False, region=ROOKIE_VILLAGE)
    assert serialize_chat_user(user).endswith(" = False")


# --- desktop app tooltip -----------------------------------------------------


def test_tooltip_shows_map_and_region():
    from pysaic.ui.tooltip import UserListToolTip

    user = ChatUser(
        "Other", location=LocationEnum.l01_escape, region=ROOKIE_VILLAGE
    )
    with patch("pysaic.ui.tooltip.region_name", return_value="Rookie Village"):
        assert (
            UserListToolTip._get_location_text(user)
            == "Cordon, Rookie Village"
        )
    with patch("pysaic.ui.tooltip.region_name", return_value=None):
        assert UserListToolTip._get_location_text(user) == "Cordon"
