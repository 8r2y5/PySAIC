"""Trade notices and item handshake states sent to the in-game trade window."""

from datetime import datetime
from unittest.mock import AsyncMock, Mock, call, patch

import pytest

from pysaic.entities import OutgoingCTCP
from pysaic.state import TradeItem, TradeSession, TradeStatus
from pysaic.tasks.outgoing_queue import handle_outgoing_ctcp
from pysaic.use_cases.trade import TradeUseCase


@pytest.fixture
def trade_state():
    state = Mock()
    state.nick = "Actor_A"
    state.pending_incoming_trades = {}
    state.pending_outgoing_trades = {}
    state.clean_expired_trades = Mock()
    state.trade = TradeSession(
        session_id="A7F2",
        partner_nick="Actor_B",
        is_initiator=True,
        status=TradeStatus.ACTIVE,
        created_at=datetime.now(),
    )
    return state


def _ctcp(content, state, incoming_queue, outgoing_queue):
    TradeUseCase.handle_incoming_ctcp(
        author="Actor_B",
        content=content,
        state=state,
        incoming_queue=incoming_queue,
        outgoing_queue=outgoing_queue,
    )


def _queued(outgoing_queue):
    return [c[0][0] for c in outgoing_queue.put_nowait.call_args_list]


@patch("pysaic.controllers.game.send_trade_notice_to_game")
def test_send_info_goes_to_chat_only_and_to_trade_window(mock_notice):
    incoming_queue = Mock()

    TradeUseCase._send_info(incoming_queue, "Trade session started with B.")

    event = incoming_queue.put_nowait.call_args[0][0]
    assert event.target == "only_chat"
    assert event.event.content == "Trade session started with B."
    mock_notice.assert_called_once_with("Trade session started with B.")


@patch("pysaic.controllers.game.send_trade_partner_pending_to_game")
def test_addcomplex_shows_pending_item_in_game(
    mock_pending, trade_state, mock_incoming_queue, mock_outgoing_queue
):
    _ctcp(
        "SAICTRADE.ADDCOMPLEX 1/A7F2/1/wpn_ak74/1/0.85",
        trade_state,
        mock_incoming_queue,
        mock_outgoing_queue,
    )

    mock_pending.assert_called_once_with("A7F2", "1", "wpn_ak74", "1", "0.85")


@patch("pysaic.controllers.game.send_trade_partner_del_to_game")
def test_rejected_pending_item_is_removed_from_game(
    mock_del, trade_state, mock_incoming_queue, mock_outgoing_queue
):
    trade_state.trade.partial_partner_items["1"] = TradeItem(
        ref_id="1", item_id="wpn_ak74"
    )

    _ctcp(
        "SAICTRADE.MODIFY 1/A7F2/1/parts/barrel:notanumber",
        trade_state,
        mock_incoming_queue,
        mock_outgoing_queue,
    )

    mock_del.assert_called_once_with("A7F2", "1")


@patch("pysaic.controllers.game.send_trade_partner_del_to_game")
@patch("pysaic.controllers.game.send_trade_check_to_game")
def test_failed_detail_check_removes_pending_item_from_game(
    mock_check, mock_del, trade_state, mock_incoming_queue, mock_outgoing_queue
):
    trade_state.trade.partial_partner_items["1"] = TradeItem(
        ref_id="1", item_id="wpn_ak74", upgrades=["up_unknown"]
    )
    _ctcp(
        "SAICTRADE.ITEMDONE 1/A7F2/1",
        trade_state,
        mock_incoming_queue,
        mock_outgoing_queue,
    )

    TradeUseCase.handle_game_check_result(
        payload="A7F2/1/0",
        state=trade_state,
        outgoing_queue=mock_outgoing_queue,
    )

    mock_del.assert_called_once_with("A7F2", "1")


@patch("pysaic.controllers.game.send_trade_item_state_to_game")
def test_simple_item_is_done_once_add_is_sent(
    mock_state_game, trade_state, mock_incoming_queue, mock_outgoing_queue
):
    trade_state.trade.my_items["1"] = TradeItem(ref_id="1", item_id="beer")
    trade_state.trade.awaiting_partner_check.add("1")

    _ctcp(
        "SAICTRADE.CHECK_RESP 1/A7F2/1/1",
        trade_state,
        mock_incoming_queue,
        mock_outgoing_queue,
    )

    (add,) = _queued(mock_outgoing_queue)
    assert "SAICTRADE.ADD " in add.content
    mock_state_game.assert_not_called()  # not before it leaves the queue
    add.on_sent()
    mock_state_game.assert_called_once_with("A7F2", "1", "done", "")


@patch("pysaic.controllers.game.send_trade_item_state_to_game")
def test_complex_item_reports_progress_then_done(
    mock_state_game, trade_state, mock_incoming_queue, mock_outgoing_queue
):
    trade_state.trade.my_items["1"] = TradeItem(
        ref_id="1",
        item_id="wpn_ak74",
        upgrades=["up_a", "up_b"],
        attachments={"sn": "wpn_sil_pbs"},
    )
    trade_state.trade.awaiting_partner_check.add("1")

    _ctcp(
        "SAICTRADE.CHECK_RESP 1/A7F2/1/1",
        trade_state,
        mock_incoming_queue,
        mock_outgoing_queue,
    )

    # ADDCOMPLEX, MODIFY upgrades, MODIFY attach, ITEMDONE
    sent = _queued(mock_outgoing_queue)
    assert len(sent) == 4
    assert mock_state_game.call_args_list == [
        call("A7F2", "1", "sending", "0/4")
    ]
    for ctcp in sent:
        ctcp.on_sent()
    assert mock_state_game.call_args_list == [
        call("A7F2", "1", "sending", "0/4"),
        call("A7F2", "1", "sending", "1/4"),
        call("A7F2", "1", "sending", "2/4"),
        call("A7F2", "1", "sending", "3/4"),
        call("A7F2", "1", "done", ""),
    ]


@pytest.mark.asyncio
async def test_outgoing_ctcp_calls_on_sent_after_sending():
    irc = Mock()
    irc.async_send = AsyncMock()
    on_sent = Mock(side_effect=lambda: irc.async_send.assert_awaited_once())

    await handle_outgoing_ctcp(
        OutgoingCTCP(target="Actor_B", content="X", on_sent=on_sent), irc
    )

    on_sent.assert_called_once()


@pytest.mark.asyncio
async def test_outgoing_ctcp_survives_failing_on_sent():
    irc = Mock()
    irc.async_send = AsyncMock()

    await handle_outgoing_ctcp(
        OutgoingCTCP(
            target="Actor_B", content="X", on_sent=Mock(side_effect=OSError)
        ),
        irc,
    )

    irc.async_send.assert_awaited_once()


def test_on_sent_does_not_affect_equality():
    a = OutgoingCTCP(target="B", content="X", on_sent=Mock())
    b = OutgoingCTCP(target="B", content="X", created_at=a.created_at)
    assert a == b


@patch("pysaic.controllers.game.send_trade_partner_pending_to_game")
@patch("pysaic.controllers.game.send_trade_check_to_game")
def test_check_shows_simple_item_as_pending(
    mock_check,
    mock_pending,
    trade_state,
    mock_incoming_queue,
    mock_outgoing_queue,
):
    _ctcp(
        "SAICTRADE.CHECK 1/A7F2/2/matches/1/1.00/none",
        trade_state,
        mock_incoming_queue,
        mock_outgoing_queue,
    )

    mock_check.assert_called_once_with("A7F2", "2", "matches", "none")
    mock_pending.assert_called_once_with("A7F2", "2", "matches", "1", "1.00")


@patch("pysaic.controllers.game.send_trade_partner_del_to_game")
def test_failed_check_removes_pending_item(
    mock_del, trade_state, mock_outgoing_queue
):
    TradeUseCase.handle_game_check_result(
        payload="A7F2/2/0",
        state=trade_state,
        outgoing_queue=mock_outgoing_queue,
    )

    mock_del.assert_called_once_with("A7F2", "2")
    assert "SAICTRADE.CHECK_RESP 1/A7F2/2/0" in (
        _queued(mock_outgoing_queue)[0].content
    )


@patch("pysaic.controllers.game.send_trade_partner_del_to_game")
def test_passed_check_keeps_pending_item(
    mock_del, trade_state, mock_outgoing_queue
):
    TradeUseCase.handle_game_check_result(
        payload="A7F2/2/1",
        state=trade_state,
        outgoing_queue=mock_outgoing_queue,
    )

    mock_del.assert_not_called()
