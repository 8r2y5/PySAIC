"""Which path a ConnLost line from the game takes (emission, psy storm...)."""

from unittest.mock import AsyncMock, Mock, patch

import pytest

from pysaic.enums import AppEventEnum
from pysaic.enums import NetworkDestroyReasonEnum as Reason
from pysaic.script_reader.entities import ConnectionLost
from pysaic.use_cases.game import ConnectionLostUseCase

GAME = "pysaic.use_cases.game"


@pytest.fixture
def use_case(mock_config):
    def _make(lost, reason):
        case = ConnectionLostUseCase(
            mock_config, ConnectionLost(lost, reason), Mock(), AsyncMock()
        )
        case._do_full_disconnect = Mock()
        case._do_only_malform_messages = Mock()
        case._dont_disconnect = Mock()
        return case

    return _make


@pytest.fixture
def game_calls():
    with patch(f"{GAME}.add_signal_state") as signal:
        yield signal


@pytest.mark.asyncio
async def test_no_reason_while_in_channel_is_ignored(
    use_case, mock_state, game_calls
):
    mock_state.is_in_channel.is_set.return_value = True
    mock_state.network_destruction_reason = Reason.psy_storm
    case = use_case(False, Reason.none)

    await case.execute(state=mock_state)

    assert mock_state.network_destruction_reason == Reason.none
    case._dont_disconnect.assert_not_called()
    case._do_full_disconnect.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("was_active", [True, False])
async def test_end_of_hazard_in_channel_is_told_to_others_once(
    use_case, mock_state, game_calls, was_active
):
    mock_state.is_in_channel.is_set.return_value = True
    mock_state.is_under_network_destruction = was_active
    case = use_case(False, Reason.none)

    with patch(f"{GAME}.send_saic_state") as send_state:
        await case.execute(state=mock_state)

    assert send_state.call_count == int(was_active)
    assert case.incoming_queue.create_app_event.call_count == int(was_active)


@pytest.mark.asyncio
async def test_start_of_hazard_refreshes_user_list(
    use_case, mock_state, game_calls
):
    mock_state.network_destruction_reason = Reason.none
    case = use_case(True, Reason.psy_storm)

    await case.execute(state=mock_state)

    case.incoming_queue.create_app_event.assert_called_once_with(
        AppEventEnum.UPDATE_UI_USERS_LIST, None
    )


@pytest.mark.asyncio
async def test_lost_with_fake_disconnect_parts_channel(
    use_case, mock_state, game_calls
):
    mock_state.network_destruction_reason = Reason.none
    mock_state.fake_disconnect = True
    case = use_case(True, Reason.psy_storm)

    await case.execute(state=mock_state)

    assert mock_state.network_destruction_reason == Reason.psy_storm
    case._do_full_disconnect.assert_called_once()
    case._do_only_malform_messages.assert_not_called()


@pytest.mark.asyncio
async def test_lost_with_malform_only_garbles_messages(
    use_case, mock_state, game_calls
):
    mock_state.network_destruction_reason = Reason.none
    mock_state.fake_disconnect = False
    mock_state.should_malform_messages = True
    case = use_case(True, Reason.psy_storm)

    await case.execute(state=mock_state)

    case._do_only_malform_messages.assert_called_once()
    case._do_full_disconnect.assert_not_called()


@pytest.mark.asyncio
async def test_connection_back_rejoins(use_case, mock_state, game_calls):
    mock_state.is_in_channel.is_set.return_value = False
    mock_state.network_destruction_reason = Reason.psy_storm
    case = use_case(False, Reason.none)

    await case.execute(state=mock_state)

    case._dont_disconnect.assert_called_once()


@pytest.mark.asyncio
async def test_same_reason_again_while_offline_does_nothing(
    use_case, mock_state, game_calls
):
    mock_state.is_in_channel.is_set.return_value = False
    mock_state.network_destruction_reason = Reason.psy_storm
    mock_state.fake_disconnect = True
    case = use_case(True, Reason.psy_storm)

    await case.execute(state=mock_state)

    case._do_full_disconnect.assert_not_called()


@pytest.mark.asyncio
async def test_same_reason_again_while_online_retries(
    use_case, mock_state, game_calls
):
    # e.g. we rejoined during the storm: the next ConnLost must part again
    mock_state.is_in_channel.is_set.return_value = True
    mock_state.network_destruction_reason = Reason.psy_storm
    mock_state.fake_disconnect = True
    case = use_case(True, Reason.psy_storm)

    await case.execute(state=mock_state)

    case._do_full_disconnect.assert_called_once()


def test_full_disconnect_skipped_when_already_offline(mock_config, mock_state):
    mock_state.is_in_channel.is_set.return_value = False
    loop = Mock()
    case = ConnectionLostUseCase(
        mock_config, ConnectionLost(True, Reason.psy_storm), Mock(), Mock()
    )
    case._do_full_disconnect(state=mock_state, loop=loop)
    loop.create_task.assert_not_called()


@pytest.mark.parametrize(
    "line,expected",
    [
        ("true/psy_storm", ConnectionLost(True, Reason.psy_storm)),
        ("False/none", ConnectionLost(False, Reason.none)),
    ],
)
def test_conn_lost_line_parsing(line, expected):
    assert ConnectionLost.from_line(line) == expected


def test_conn_lost_line_with_unknown_reason_raises():
    with pytest.raises(ValueError):
        ConnectionLost.from_line("true/meteor")
