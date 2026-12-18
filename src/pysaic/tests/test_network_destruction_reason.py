"""One source of truth for "why is our network down".

These tests loop over every NetworkDestroyReasonEnum member, so adding a
new reason without wiring it everywhere fails here instead of in game.
"""

from unittest.mock import AsyncMock, Mock, patch

import pytest

from pysaic.entities import IncomingEvent, OutgoingPart
from pysaic.enums import (
    AppEventEnum,
    DisconnectOnNetworkDestructionSetting,
    NetworkDestroyReasonEnum,
    SAICStateEnum,
)
from pysaic.handlers import handle_part_event
from pysaic.router.app_event_router import AppEventRouter
from pysaic.state import (
    AlwaysNetworkDestructionStrategy,
    MalformOnlyNetworkDestructionStrategy,
    State,
)

ALL_REASONS = list(NetworkDestroyReasonEnum)
ACTIVE_REASONS = [r for r in ALL_REASONS if r.is_active]


@pytest.mark.parametrize("reason", ALL_REASONS)
def test_every_reason_has_all_representations(reason):
    assert isinstance(reason.part_reason, str)
    assert reason.left_message
    assert isinstance(reason.saic_state, SAICStateEnum)


@pytest.mark.parametrize("reason", ALL_REASONS)
def test_part_reason_round_trip(reason):
    assert (
        NetworkDestroyReasonEnum.from_part_reason(reason.part_reason) is reason
    )


@pytest.mark.parametrize("reason", ALL_REASONS)
def test_saic_state_round_trip(reason):
    assert (
        NetworkDestroyReasonEnum.from_saic_state(reason.saic_state) is reason
    )


def test_part_reasons_are_unchanged_on_the_wire():
    # other (older) clients parse these, don't change them
    assert NetworkDestroyReasonEnum.surge.part_reason == "Surge"
    assert NetworkDestroyReasonEnum.psy_storm.part_reason == "PsyStorm"
    assert NetworkDestroyReasonEnum.underground.part_reason == "Underground"
    assert NetworkDestroyReasonEnum.none.part_reason == ""


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Psy_Storm", NetworkDestroyReasonEnum.psy_storm),  # old bug
        (" PsyStorm ", NetworkDestroyReasonEnum.psy_storm),
        ("None", NetworkDestroyReasonEnum.none),
        ("bye all", NetworkDestroyReasonEnum.none),
        ("", NetworkDestroyReasonEnum.none),
        (None, NetworkDestroyReasonEnum.none),
    ],
)
def test_from_part_reason_other_values(text, expected):
    assert NetworkDestroyReasonEnum.from_part_reason(text) is expected


def test_is_hazard():
    assert {r for r in ALL_REASONS if r.is_hazard} == {
        NetworkDestroyReasonEnum.surge,
        NetworkDestroyReasonEnum.psy_storm,
    }


@pytest.mark.parametrize("reason", ALL_REASONS)
def test_outgoing_part_content_comes_from_reason(reason):
    assert OutgoingPart(channel="#c", reason=reason).content == (
        reason.part_reason
    )


# --- State


@pytest.fixture
def real_state():
    config = Mock()
    config.nick = "me"
    config.disconnect_when_emission = (
        DisconnectOnNetworkDestructionSetting.Always
    )
    config.disconnect_when_underground = (
        DisconnectOnNetworkDestructionSetting.MalformSignalOnly
    )
    return State(config)


def test_state_defaults_to_no_destruction(real_state):
    assert (
        real_state.network_destruction_reason is NetworkDestroyReasonEnum.none
    )
    assert real_state.is_under_network_destruction is False
    assert real_state.network_destruction_handler is None
    assert real_state.get_player_state() is SAICStateEnum.ok


@pytest.mark.parametrize(
    "reason, strategy",
    [
        (NetworkDestroyReasonEnum.surge, AlwaysNetworkDestructionStrategy),
        (NetworkDestroyReasonEnum.psy_storm, AlwaysNetworkDestructionStrategy),
        (
            NetworkDestroyReasonEnum.underground,
            MalformOnlyNetworkDestructionStrategy,
        ),
    ],
)
def test_state_picks_strategy_and_player_state(real_state, reason, strategy):
    real_state.network_destruction_reason = reason

    assert real_state.is_under_network_destruction is True
    assert isinstance(real_state.network_destruction_handler, strategy)
    assert real_state.get_player_state() is reason.saic_state

    real_state.network_destruction_reason = NetworkDestroyReasonEnum.none
    assert real_state.is_under_network_destruction is False
    assert real_state.network_destruction_handler is None


def test_state_accepts_enum_value_string(real_state):
    real_state.network_destruction_reason = "psy_storm"
    assert (
        real_state.network_destruction_reason
        is NetworkDestroyReasonEnum.psy_storm
    )


@pytest.mark.parametrize("bad", ["PsyStorm", "Psy_Storm", "Surge", ""])
def test_state_rejects_strings_that_are_not_reasons(real_state, bad):
    with pytest.raises(ValueError):
        real_state.network_destruction_reason = bad


# --- disconnect info in our own chat


@pytest.fixture
def app_event_router(mock_state, mock_config):
    return AppEventRouter(mock_state, mock_config, Mock(), Mock())


@pytest.mark.parametrize("reason", ALL_REASONS)
@patch("pysaic.router.app_event_router.AppEventRouter._add_warning_text")
def test_lost_connection_shown_for_every_active_reason(
    mock_add_warning_text, app_event_router, reason
):
    app_event_router.event = IncomingEvent.create_app_event(
        what=AppEventEnum.DISCONNECTED_FROM_PDA_NETWORK, payload=reason
    )

    app_event_router._handle_disconnected_from_channel()

    if reason.is_active:
        mock_add_warning_text.assert_called_once_with(
            "Lost connection to the network."
        )
    else:
        mock_add_warning_text.assert_not_called()


# --- other players parting


@pytest.mark.asyncio
@pytest.mark.parametrize("reason", ALL_REASONS)
async def test_handle_part_event_parses_every_reason(reason):
    message = Mock()
    message.prefix = Mock(nick="Other", user="u", host="h")
    message.parameters = ["#chan", reason.part_reason]
    queue = AsyncMock()

    await handle_part_event(None, message, queue)

    payload = queue.put.call_args.args[0].event.payload
    assert payload["destroy_reason"] is reason
    assert payload["reason"] == reason.left_message
