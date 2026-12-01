"""Parsing of the /trade and /pay commands."""

from unittest.mock import patch

import pytest

from pysaic.use_cases.command import CommandUseCase

MODULE = "pysaic.use_cases.command"


@pytest.fixture
def command(mock_state, mock_config, mock_ui):
    mock_config.block_money_transfer = False

    def _run(name, params):
        CommandUseCase(mock_state, mock_config, mock_ui).execute(name, params)

    return _run


@pytest.mark.parametrize("params", ["Friend", "  Friend  ", "@Friend"])
def test_trade_starts_trade_with_target(command, params):
    with patch(f"{MODULE}.TradeUseCase") as trade:
        command("trade", params)
    trade.initiate_trade.assert_called_once_with(params.strip())


@pytest.mark.parametrize("params", ["cancel", "CANCEL", " Cancel "])
def test_trade_cancel(command, params):
    with patch(f"{MODULE}.TradeUseCase") as trade:
        command("trade", params)
    trade.cancel_active_trade.assert_called_once_with()
    trade.initiate_trade.assert_not_called()


@pytest.mark.parametrize("params", ["", "   ", None])
def test_trade_without_target_shows_help(command, params):
    with (
        patch(f"{MODULE}.TradeUseCase") as trade,
        patch.object(CommandUseCase, "handle_help") as help_,
    ):
        command("trade", params)
    help_.assert_called_once_with("trade")
    trade.initiate_trade.assert_not_called()


@pytest.mark.parametrize(
    "params,amount",
    [("Friend 1000", 1000), ("Friend 1.5k", 1500), ("Friend 2kk", 2_000_000)],
)
def test_pay_sends_parsed_amount(command, params, amount):
    with patch(f"{MODULE}.send_money_use_case", return_value=True) as send:
        command("pay", params)
    send.assert_called_once_with("Friend", amount)


@pytest.mark.parametrize("params", ["Friend 0", "Friend -5", "Friend abc"])
def test_pay_rejects_bad_amount(command, params, mock_incoming_queue):
    with patch(f"{MODULE}.send_money_use_case") as send:
        command("pay", params)
    send.assert_not_called()
    mock_incoming_queue.put_nowait.assert_called()


def test_pay_without_amount_shows_help(command):
    with (
        patch(f"{MODULE}.send_money_use_case") as send,
        patch.object(CommandUseCase, "handle_help") as help_,
    ):
        command("pay", "Friend")
    help_.assert_called_once_with("pay")
    send.assert_not_called()


def test_pay_blocked_by_setting(command, mock_config):
    mock_config.block_money_transfer = True
    with patch(f"{MODULE}.send_money_use_case") as send:
        command("pay", "Friend 1000")
    send.assert_not_called()


def test_unknown_command_does_not_raise(command):
    with patch.object(CommandUseCase, "handle_unknown") as unknown:
        command("definitely_not_a_command", "")
    unknown.assert_called_once()
