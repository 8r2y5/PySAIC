from unittest.mock import patch

import pytest

from pysaic.controllers.game import (
    _get_message_metadata,
    send_trade_check_to_game,
    send_trade_item_state_to_game,
    send_trade_notice_to_game,
    send_trade_partner_pending_to_game,
)
from pysaic.entities import ChatUser
from pysaic.enums import HistoryMessageEnum


@pytest.mark.parametrize(
    ("message_type,additional_param,expected_result"),
    (
        (HistoryMessageEnum.dm_to, None, "dm_to,test_nick"),
        (HistoryMessageEnum.dm_from, None, "dm_from,test_nick"),
        (HistoryMessageEnum.money_recv, None, "money_recv,None"),
        (HistoryMessageEnum.money_sent, None, "money_sent,None"),
        (HistoryMessageEnum.info, None, "info,"),
        (HistoryMessageEnum.warning, None, "warning,"),
        (HistoryMessageEnum.error, None, "error,"),
        (HistoryMessageEnum.dm_to, 1337, "dm_to,test_nick"),
        (HistoryMessageEnum.dm_from, 1337, "dm_from,test_nick"),
        (HistoryMessageEnum.money_recv, 80085, "money_recv,80085"),
        (HistoryMessageEnum.money_sent, 1337, "money_sent,1337"),
        (HistoryMessageEnum.info, 1337, "info,"),
        (HistoryMessageEnum.error, 80085, "error,"),
    ),
)
def test__get_message_medatada_with_param(
    message_type, additional_param, expected_result
):
    chat_user = ChatUser(name="@test_nick")

    assert (
        _get_message_metadata(message_type, chat_user, additional_param)
        == expected_result
    )


@pytest.mark.parametrize(
    ("message_type,expected_result"),
    (
        (HistoryMessageEnum.dm_to, "dm_to,test_nick"),
        (HistoryMessageEnum.dm_from, "dm_from,test_nick"),
        (HistoryMessageEnum.money_recv, "money_recv,None"),
        (HistoryMessageEnum.money_sent, "money_sent,None"),
        (HistoryMessageEnum.info, "info,"),
        (HistoryMessageEnum.error, "error,"),
    ),
)
def test__get_message_medatada_no_param(message_type, expected_result):
    chat_user = ChatUser(name="@test_nick")

    assert _get_message_metadata(message_type, chat_user) == expected_result


@pytest.mark.parametrize(
    ("extra_args,expected_line"),
    (
        ((), "Trade/Check/A7F2/1/wpn_ak74/none"),
        (
            ("wpn_sil_pbs,up_firsta_ak74",),
            "Trade/Check/A7F2/1/wpn_ak74/wpn_sil_pbs,up_firsta_ak74",
        ),
    ),
)
@patch("pysaic.controllers.game.add_to_crc_input_file")
def test_send_trade_check_to_game(
    mock_add_to_file, mock_state, extra_args, expected_line
):
    mock_state.game_location = "l01_escape"

    send_trade_check_to_game("A7F2", "1", "wpn_ak74", *extra_args)

    mock_add_to_file.assert_called_once_with(expected_line)


@pytest.mark.parametrize(
    ("args,expected_line"),
    (
        (("A7F2", "1", "done"), "Trade/ItemState/A7F2/1/done"),
        (
            ("A7F2", "1", "sending", "2/5"),
            "Trade/ItemState/A7F2/1/sending/2/5",
        ),
    ),
)
@patch("pysaic.controllers.game.add_to_crc_input_file")
def test_send_trade_item_state_to_game(
    mock_add_to_file, mock_state, args, expected_line
):
    mock_state.game_location = "l01_escape"

    send_trade_item_state_to_game(*args)

    mock_add_to_file.assert_called_once_with(expected_line)


@patch("pysaic.controllers.game.add_to_crc_input_file")
def test_send_trade_partner_pending_to_game(mock_add_to_file, mock_state):
    mock_state.game_location = "l01_escape"

    send_trade_partner_pending_to_game("A7F2", "1", "wpn_ak74", "1", "0.85")

    mock_add_to_file.assert_called_once_with(
        "Trade/PartnerPending/A7F2/1/wpn_ak74/1/0.85"
    )


@patch("pysaic.controllers.game.time_now", return_value="08:15")
@patch("pysaic.controllers.game.add_to_crc_input_file")
def test_send_trade_notice_to_game(mock_add_to_file, _time, mock_state):
    mock_state.game_location = "l01_escape"

    send_trade_notice_to_game("Waiting for partner/verification")

    mock_add_to_file.assert_called_once_with(
        "Trade/Notice/08:15/Waiting for partner/verification"
    )
