from datetime import datetime, timedelta
from unittest.mock import Mock, patch

import pytest

from pysaic.entities import ChatUser
from pysaic.state import TradeItem, TradeSession, TradeStatus
from pysaic.use_cases.trade import TradeUseCase


@pytest.fixture
def trade_state():
    state = Mock()
    state.nick = "Actor_A"
    state.is_game_running = True
    user_b = ChatUser("Actor_B", in_game=True)
    state.chat_users = {
        "Actor_B": user_b,
        "Actor_A": ChatUser("Actor_A", in_game=True),
    }
    state.trade = None
    state.pending_incoming_trades = {}
    state.pending_outgoing_trades = {}
    state.clean_expired_trades = Mock()
    return state


def test_initiate_trade_not_in_game(
    trade_state, mock_incoming_queue, mock_outgoing_queue
):
    trade_state.is_game_running = False

    result = TradeUseCase.initiate_trade(
        "Actor_B",
        state=trade_state,
        incoming_queue=mock_incoming_queue,
        outgoing_queue=mock_outgoing_queue,
    )

    assert result is False
    assert mock_outgoing_queue.put_nowait.call_count == 0
    mock_incoming_queue.put_nowait.assert_called_once()
    event = mock_incoming_queue.put_nowait.call_args[0][0]
    assert "You need to be in game to trade" in event.event.content


def test_initiate_trade_with_self(
    trade_state, mock_incoming_queue, mock_outgoing_queue
):
    result = TradeUseCase.initiate_trade(
        "Actor_A",
        state=trade_state,
        incoming_queue=mock_incoming_queue,
        outgoing_queue=mock_outgoing_queue,
    )

    assert result is False
    event = mock_incoming_queue.put_nowait.call_args[0][0]
    assert "You cannot trade with yourself" in event.event.content


def test_initiate_trade_target_not_in_chat(
    trade_state, mock_incoming_queue, mock_outgoing_queue
):
    result = TradeUseCase.initiate_trade(
        "Unknown_Player",
        state=trade_state,
        incoming_queue=mock_incoming_queue,
        outgoing_queue=mock_outgoing_queue,
    )

    assert result is False
    event = mock_incoming_queue.put_nowait.call_args[0][0]
    assert "not in the chat" in event.event.content


def test_initiate_trade_target_not_in_game(
    trade_state, mock_incoming_queue, mock_outgoing_queue
):
    trade_state.chat_users["Actor_B"].in_game = False

    result = TradeUseCase.initiate_trade(
        "Actor_B",
        state=trade_state,
        incoming_queue=mock_incoming_queue,
        outgoing_queue=mock_outgoing_queue,
    )

    assert result is False
    event = mock_incoming_queue.put_nowait.call_args[0][0]
    assert "not in game" in event.event.content


def test_initiate_trade_first_time_sends_silent_req(
    trade_state, mock_incoming_queue, mock_outgoing_queue
):
    result = TradeUseCase.initiate_trade(
        "Actor_B",
        state=trade_state,
        incoming_queue=mock_incoming_queue,
        outgoing_queue=mock_outgoing_queue,
    )

    assert result is True
    assert "Actor_B" in trade_state.pending_outgoing_trades
    assert mock_outgoing_queue.put_nowait.call_count == 1
    ctcp = mock_outgoing_queue.put_nowait.call_args[0][0]
    assert ctcp.target == "Actor_B"
    assert "SAICTRADE.REQ" in ctcp.content


@patch("pysaic.controllers.game.send_trade_open_to_game")
def test_initiate_trade_mutual_match_accepts(
    mock_open_game, trade_state, mock_incoming_queue, mock_outgoing_queue
):
    # Given Actor_B already sent an incoming request with session FF1A
    trade_state.pending_incoming_trades["Actor_B"] = (
        "FF1A",
        datetime.now() + timedelta(seconds=20),
    )

    result = TradeUseCase.initiate_trade(
        "Actor_B",
        state=trade_state,
        incoming_queue=mock_incoming_queue,
        outgoing_queue=mock_outgoing_queue,
    )

    assert result is True
    assert trade_state.trade is not None
    assert trade_state.trade.session_id == "FF1A"
    assert trade_state.trade.partner_nick == "Actor_B"
    assert trade_state.trade.status == TradeStatus.ACTIVE
    assert "Actor_B" not in trade_state.pending_incoming_trades

    mock_open_game.assert_called_once_with("FF1A", "Actor_B")
    ctcp = mock_outgoing_queue.put_nowait.call_args[0][0]
    assert ctcp.target == "Actor_B"
    assert "SAICTRADE.ACCEPT_REQ 2/FF1A" in ctcp.content


@patch("pysaic.controllers.game.send_trade_notice_to_game")
def test_handle_incoming_ctcp_req_stores_and_notifies(
    mock_notice_game, trade_state, mock_incoming_queue, mock_outgoing_queue
):
    TradeUseCase.handle_incoming_ctcp(
        author="Actor_B",
        content="SAICTRADE.REQ 2/A7F2",
        state=trade_state,
        incoming_queue=mock_incoming_queue,
        outgoing_queue=mock_outgoing_queue,
    )

    assert "Actor_B" in trade_state.pending_incoming_trades
    session_id, _ = trade_state.pending_incoming_trades["Actor_B"]
    assert session_id == "A7F2"
    # nothing goes back to the sender until we type /trade Actor_B
    assert mock_outgoing_queue.put_nowait.call_count == 0
    # one notice telling us how to accept, in the app and in game
    mock_incoming_queue.put_nowait.assert_called_once()
    event = mock_incoming_queue.put_nowait.call_args[0][0]
    assert "Actor_B wants to trade with you" in event.event.content
    assert "/trade Actor_B" in event.event.content
    mock_notice_game.assert_called_once_with(event.event.content)


@patch("pysaic.controllers.game.send_trade_notice_to_game")
def test_handle_incoming_ctcp_repeated_req_notifies_once(
    mock_notice_game, trade_state, mock_incoming_queue, mock_outgoing_queue
):
    for session_id, author in (
        ("A7F2", "Actor_B"),
        ("B8E3", "Actor_B"),
        ("C9D4", "actor_b"),
    ):
        TradeUseCase.handle_incoming_ctcp(
            author=author,
            content=f"SAICTRADE.REQ 2/{session_id}",
            state=trade_state,
            incoming_queue=mock_incoming_queue,
            outgoing_queue=mock_outgoing_queue,
        )

    # a sender repeating the request while it is pending can't spam popups
    assert mock_incoming_queue.put_nowait.call_count == 1
    assert mock_notice_game.call_count == 1


@patch("pysaic.controllers.game.send_trade_notice_to_game")
def test_handle_incoming_ctcp_req_notifies_again_after_expiry(
    mock_notice_game, trade_state, mock_incoming_queue, mock_outgoing_queue
):
    TradeUseCase.handle_incoming_ctcp(
        author="Actor_B",
        content="SAICTRADE.REQ 2/A7F2",
        state=trade_state,
        incoming_queue=mock_incoming_queue,
        outgoing_queue=mock_outgoing_queue,
    )
    # the first request expired (clean_expired_trades removes it)
    trade_state.pending_incoming_trades.clear()
    TradeUseCase.handle_incoming_ctcp(
        author="Actor_B",
        content="SAICTRADE.REQ 2/B8E3",
        state=trade_state,
        incoming_queue=mock_incoming_queue,
        outgoing_queue=mock_outgoing_queue,
    )

    assert mock_notice_game.call_count == 2


@patch("pysaic.controllers.game.send_trade_open_to_game")
def test_handle_incoming_ctcp_accept_req(
    mock_open_game, trade_state, mock_incoming_queue, mock_outgoing_queue
):
    trade_state.pending_outgoing_trades["Actor_B"] = (
        "A7F2",
        datetime.now() + timedelta(seconds=20),
    )

    TradeUseCase.handle_incoming_ctcp(
        author="Actor_B",
        content="SAICTRADE.ACCEPT_REQ 2/A7F2",
        state=trade_state,
        incoming_queue=mock_incoming_queue,
        outgoing_queue=mock_outgoing_queue,
    )

    assert trade_state.trade is not None
    assert trade_state.trade.session_id == "A7F2"
    assert trade_state.trade.partner_nick == "Actor_B"
    mock_open_game.assert_called_once_with("A7F2", "Actor_B")


@patch("pysaic.controllers.game.send_trade_check_to_game")
def test_handle_incoming_ctcp_check(
    mock_check_game, trade_state, mock_incoming_queue, mock_outgoing_queue
):
    trade_state.trade = TradeSession(
        session_id="A7F2",
        partner_nick="Actor_B",
        is_initiator=True,
        status=TradeStatus.ACTIVE,
        created_at=datetime.now(),
    )

    TradeUseCase.handle_incoming_ctcp(
        author="Actor_B",
        content="SAICTRADE.CHECK 2/A7F2/1/beer/3/1",
        state=trade_state,
        incoming_queue=mock_incoming_queue,
        outgoing_queue=mock_outgoing_queue,
    )

    # Older clients send no extra sections field -> defaults to "none"
    mock_check_game.assert_called_once_with("A7F2", "1", "beer", "none")


@patch("pysaic.controllers.game.send_trade_partner_add_to_game")
@patch("pysaic.controllers.game.send_trade_reset_accept_to_game")
def test_handle_incoming_ctcp_add_simple_item(
    mock_reset, mock_add, trade_state, mock_incoming_queue, mock_outgoing_queue
):
    trade_state.trade = TradeSession(
        session_id="A7F2",
        partner_nick="Actor_B",
        is_initiator=True,
        status=TradeStatus.ACTIVE,
        created_at=datetime.now(),
        # our game confirmed "beer" when the partner's CHECK came in
        my_game_known_sections={"beer"},
    )

    TradeUseCase.handle_incoming_ctcp(
        author="Actor_B",
        content="SAICTRADE.ADD 2/A7F2/1/beer/3/1",
        state=trade_state,
        incoming_queue=mock_incoming_queue,
        outgoing_queue=mock_outgoing_queue,
    )

    assert "1" in trade_state.trade.partner_items
    item = trade_state.trade.partner_items["1"]
    assert item.item_id == "beer"
    assert item.amount == 3
    mock_add.assert_called_once_with(
        session_id="A7F2",
        ref_id="1",
        item_id="beer",
        amount="3",
        condition="1",
    )
    mock_reset.assert_called_once_with("A7F2")


@patch("pysaic.controllers.game.send_trade_check_to_game")
@patch("pysaic.controllers.game.send_trade_partner_add_to_game")
def test_handle_incoming_ctcp_complex_streaming(
    mock_add, mock_check, trade_state, mock_incoming_queue, mock_outgoing_queue
):
    trade_state.trade = _active_session()

    # 1. ADDCOMPLEX
    _ctcp(
        "SAICTRADE.ADDCOMPLEX 2/A7F2/1/wpn_ak74/1/0.85",
        trade_state,
        mock_incoming_queue,
        mock_outgoing_queue,
    )
    assert "1" in trade_state.trade.partial_partner_items
    assert mock_add.call_count == 0

    # 2. MODIFY parts
    _ctcp(
        "SAICTRADE.MODIFY 2/A7F2/1/parts/barrel:0.65,trigger:0.90",
        trade_state,
        mock_incoming_queue,
        mock_outgoing_queue,
    )
    partial_item = trade_state.trade.partial_partner_items["1"]
    assert partial_item.parts == {"barrel": 0.65, "trigger": 0.90}

    # 3. MODIFY upgrades
    _ctcp(
        "SAICTRADE.MODIFY 2/A7F2/1/upgrades/up_firsta_ak74",
        trade_state,
        mock_incoming_queue,
        mock_outgoing_queue,
    )
    assert partial_item.upgrades == ["up_firsta_ak74"]

    # 4. ITEMDONE -> our game is asked to verify parts/upgrades first
    _ctcp(
        "SAICTRADE.ITEMDONE 2/A7F2/1",
        trade_state,
        mock_incoming_queue,
        mock_outgoing_queue,
    )
    mock_check.assert_called_once_with(
        "A7F2", "1", "wpn_ak74", "barrel,trigger,up_firsta_ak74"
    )
    assert "1" in trade_state.trade.awaiting_detail_check
    assert "1" not in trade_state.trade.partner_items
    assert mock_add.call_count == 0

    # 5. Our game confirms every section exists -> item is shown
    TradeUseCase.handle_game_check_result(
        payload="A7F2/1/1",
        state=trade_state,
        outgoing_queue=mock_outgoing_queue,
    )
    assert "1" in trade_state.trade.partner_items
    assert "1" not in trade_state.trade.partial_partner_items
    assert "1" not in trade_state.trade.awaiting_detail_check
    mock_add.assert_called_once()
    # The detail check answer must not be forwarded to the partner
    assert mock_outgoing_queue.put_nowait.call_count == 0


def _active_session(**kwargs):
    return TradeSession(
        session_id="A7F2",
        partner_nick="Actor_B",
        is_initiator=True,
        status=TradeStatus.ACTIVE,
        created_at=datetime.now(),
        **kwargs,
    )


def _ctcp(content, state, incoming_queue, outgoing_queue):
    TradeUseCase.handle_incoming_ctcp(
        author="Actor_B",
        content=content,
        state=state,
        incoming_queue=incoming_queue,
        outgoing_queue=outgoing_queue,
    )


def _sent_ctcp_contents(outgoing_queue):
    """Sent CTCP payloads without the \\x01 CTCP delimiters."""
    return [
        c[0][0].content.strip("\x01")
        for c in outgoing_queue.put_nowait.call_args_list
    ]


@patch("pysaic.controllers.game.send_trade_check_to_game")
def test_handle_incoming_ctcp_check_passes_attachment_sections(
    mock_check_game, trade_state, mock_incoming_queue, mock_outgoing_queue
):
    trade_state.trade = _active_session()

    _ctcp(
        "SAICTRADE.CHECK 2/A7F2/1/wpn_ak12_acog/1/1.00/"
        "wpn_sil_tgp-a,wpn_addon_grenade_launcher",
        trade_state,
        mock_incoming_queue,
        mock_outgoing_queue,
    )

    mock_check_game.assert_called_once_with(
        "A7F2",
        "1",
        "wpn_ak12_acog",
        "wpn_sil_tgp-a,wpn_addon_grenade_launcher",
    )


def test_handle_game_add_item_sends_attachments_in_check(
    trade_state, mock_outgoing_queue
):
    trade_state.trade = _active_session()

    TradeUseCase.handle_game_add_item(
        payload=(
            "A7F2/1/wpn_ak12_acog/1/single/1.00/none/none/"
            "sn:wpn_sil_tgp-a|gl:wpn_addon_grenade_launcher"
        ),
        state=trade_state,
        outgoing_queue=mock_outgoing_queue,
    )

    item = trade_state.trade.my_items["1"]
    assert item.attachments == {
        "sn": "wpn_sil_tgp-a",
        "gl": "wpn_addon_grenade_launcher",
    }
    assert _sent_ctcp_contents(mock_outgoing_queue) == [
        "SAICTRADE.CHECK 2/A7F2/1/wpn_ak12_acog/1/1.00/"
        "wpn_sil_tgp-a,wpn_addon_grenade_launcher"
    ]


def test_handle_game_add_item_without_attachments_sends_none(
    trade_state, mock_outgoing_queue
):
    trade_state.trade = _active_session()

    TradeUseCase.handle_game_add_item(
        payload="A7F2/1/wpn_ump45_custom_ac10632/1/single/1.00/"
        "prt_w_bolt_16:99/up_fourta_ump45/none",
        state=trade_state,
        outgoing_queue=mock_outgoing_queue,
    )

    # Parts and upgrades are NOT part of CHECK (IRC 512-byte limit)
    assert _sent_ctcp_contents(mock_outgoing_queue) == [
        "SAICTRADE.CHECK 2/A7F2/1/wpn_ump45_custom_ac10632/1/1.00/none"
    ]


def test_handle_game_check_result_forwards_regular_check(
    trade_state, mock_outgoing_queue
):
    trade_state.trade = _active_session()

    TradeUseCase.handle_game_check_result(
        payload="A7F2/3/0",
        state=trade_state,
        outgoing_queue=mock_outgoing_queue,
    )

    assert _sent_ctcp_contents(mock_outgoing_queue) == [
        "SAICTRADE.CHECK_RESP 2/A7F2/3/0"
    ]


@patch("pysaic.controllers.game.send_trade_check_to_game")
@patch("pysaic.controllers.game.send_trade_partner_add_to_game")
def test_itemdone_detail_check_failure_rejects_item(
    mock_add, mock_check, trade_state, mock_incoming_queue, mock_outgoing_queue
):
    trade_state.trade = _active_session(
        partial_partner_items={
            "1": TradeItem(
                ref_id="1",
                item_id="wpn_ak74",
                parts={"prt_w_barrel_1": 0.9},
                upgrades=["up_unknown_modpack_upgrade"],
                attachments={"sn": "wpn_sil_pbs"},
            )
        }
    )

    _ctcp(
        "SAICTRADE.ITEMDONE 2/A7F2/1",
        trade_state,
        mock_incoming_queue,
        mock_outgoing_queue,
    )
    mock_check.assert_called_once_with(
        "A7F2",
        "1",
        "wpn_ak74",
        "prt_w_barrel_1,up_unknown_modpack_upgrade,wpn_sil_pbs",
    )

    # Our game is missing one of the sections
    TradeUseCase.handle_game_check_result(
        payload="A7F2/1/0",
        state=trade_state,
        outgoing_queue=mock_outgoing_queue,
    )

    mock_add.assert_not_called()
    assert "1" not in trade_state.trade.partner_items
    assert "1" not in trade_state.trade.partial_partner_items
    assert "1" not in trade_state.trade.awaiting_detail_check
    # Partner is told to drop it, same as a failed CHECK
    assert _sent_ctcp_contents(mock_outgoing_queue) == [
        "SAICTRADE.CHECK_RESP 2/A7F2/1/0"
    ]


@patch("pysaic.controllers.game.send_trade_check_to_game")
@patch("pysaic.controllers.game.send_trade_partner_add_to_game")
def test_itemdone_without_details_skips_detail_check(
    mock_add, mock_check, trade_state, mock_incoming_queue, mock_outgoing_queue
):
    # Only the item itself listed as a part (Anomaly does this) -> nothing
    # extra to verify, item_id was already covered by CHECK
    trade_state.trade = _active_session(
        partial_partner_items={
            "1": TradeItem(
                ref_id="1",
                item_id="wpn_pm",
                parts={"wpn_pm": 1.0},
            )
        },
        my_game_known_sections={"wpn_pm"},
    )

    _ctcp(
        "SAICTRADE.ITEMDONE 2/A7F2/1",
        trade_state,
        mock_incoming_queue,
        mock_outgoing_queue,
    )

    mock_check.assert_not_called()
    mock_add.assert_called_once()
    assert "1" in trade_state.trade.partner_items


@patch("pysaic.controllers.game.send_trade_partner_del_to_game")
@patch("pysaic.controllers.game.send_trade_check_to_game")
@patch("pysaic.controllers.game.send_trade_partner_add_to_game")
def test_del_during_detail_check_ignores_late_result(
    mock_add,
    mock_check,
    mock_del,
    trade_state,
    mock_incoming_queue,
    mock_outgoing_queue,
):
    trade_state.trade = _active_session(
        partial_partner_items={
            "1": TradeItem(
                ref_id="1", item_id="wpn_ak74", upgrades=["up_firsta_ak74"]
            )
        }
    )
    _ctcp(
        "SAICTRADE.ITEMDONE 2/A7F2/1",
        trade_state,
        mock_incoming_queue,
        mock_outgoing_queue,
    )
    assert "1" in trade_state.trade.awaiting_detail_check

    # Partner removes the item before our game answered
    _ctcp(
        "SAICTRADE.DEL 2/A7F2/1",
        trade_state,
        mock_incoming_queue,
        mock_outgoing_queue,
    )
    assert "1" not in trade_state.trade.awaiting_detail_check
    assert "1" not in trade_state.trade.partial_partner_items

    mock_outgoing_queue.put_nowait.reset_mock()
    TradeUseCase.handle_game_check_result(
        payload="A7F2/1/1",
        state=trade_state,
        outgoing_queue=mock_outgoing_queue,
    )

    # Late OK is forwarded as a normal CHECK_RESP; the partner ignores it
    # because the ref is no longer in their offer. Nothing is shown here.
    mock_add.assert_not_called()
    assert "1" not in trade_state.trade.partner_items


@patch("pysaic.controllers.game.add_item_to_inventory")
@patch("pysaic.controllers.game.send_trade_success_to_game")
def test_handle_incoming_ctcp_commit_swaps_items(
    mock_success,
    mock_add_item,
    trade_state,
    mock_incoming_queue,
    mock_outgoing_queue,
):
    trade_state.trade = TradeSession(
        session_id="A7F2",
        partner_nick="Actor_B",
        is_initiator=True,
        status=TradeStatus.COMMITTING,
        created_at=datetime.now(),
        partner_items={
            "1": TradeItem(ref_id="1", item_id="beer", amount=3, condition=1.0)
        },
        my_accepted=True,
        partner_accepted=True,
        my_finalized=True,
    )
    offer_hash = TradeUseCase._offer_hash(trade_state.trade)

    TradeUseCase.handle_incoming_ctcp(
        author="Actor_B",
        content=f"SAICTRADE.COMMIT 2/A7F2/{offer_hash}",
        state=trade_state,
        incoming_queue=mock_incoming_queue,
        outgoing_queue=mock_outgoing_queue,
    )

    mock_add_item.assert_called_once_with(
        item_id="beer",
        amount="3",
        amount_type="single",
        condition="1.0",
        parts_string="none",
        upgrades_string="none",
        attachments_string="none",
    )
    mock_success.assert_called_once_with("A7F2")
    assert trade_state.trade is None


@patch("pysaic.controllers.game.add_item_to_inventory")
@patch("pysaic.controllers.game.send_trade_success_to_game")
def test_commit_requires_both_finalized(
    mock_success,
    mock_add_item,
    trade_state,
    mock_incoming_queue,
    mock_outgoing_queue,
):
    trade_state.trade = TradeSession(
        session_id="A7F2",
        partner_nick="Actor_B",
        is_initiator=True,
        status=TradeStatus.ACCEPTED,
        created_at=datetime.now(),
        partner_items={
            "1": TradeItem(ref_id="1", item_id="beer", amount=3, condition=1.0)
        },
        my_accepted=True,
        partner_accepted=True,
        my_finalized=False,
    )
    offer_hash = TradeUseCase._offer_hash(trade_state.trade)

    # Partner commits first
    TradeUseCase.handle_incoming_ctcp(
        author="Actor_B",
        content=f"SAICTRADE.COMMIT 2/A7F2/{offer_hash}",
        state=trade_state,
        incoming_queue=mock_incoming_queue,
        outgoing_queue=mock_outgoing_queue,
    )

    # Should NOT swap yet because local user hasn't finalized
    mock_add_item.assert_not_called()
    mock_success.assert_not_called()
    assert trade_state.trade.partner_finalized is True
    assert trade_state.trade.my_finalized is False

    # Now local user finalizes (game verifies inventory)
    TradeUseCase.handle_game_verify_result(
        payload="A7F2/1",
        state=trade_state,
        outgoing_queue=mock_outgoing_queue,
        incoming_queue=mock_incoming_queue,
    )

    # Now both finalized, swap must execute
    mock_add_item.assert_called_once()
    mock_success.assert_called_once_with("A7F2")
    assert trade_state.trade is None


@patch("pysaic.controllers.game.send_trade_abort_to_game")
def test_cancel_code_sanitization(
    mock_abort_game,
    trade_state,
    mock_incoming_queue,
    mock_outgoing_queue,
):
    trade_state.trade = TradeSession(
        session_id="A7F2",
        partner_nick="Actor_B",
        is_initiator=True,
        status=TradeStatus.ACTIVE,
        created_at=datetime.now(),
    )

    # Partner sends offensive string/slur
    TradeUseCase.handle_incoming_ctcp(
        author="Actor_B",
        content="SAICTRADE.CANCEL 2/A7F2/malicious_slur_or_bad_words",
        state=trade_state,
        incoming_queue=mock_incoming_queue,
        outgoing_queue=mock_outgoing_queue,
    )

    # Must be sanitized to trade_aborted
    mock_abort_game.assert_called_once_with("A7F2", "trade_aborted")
    info_event = mock_incoming_queue.put_nowait.call_args[0][0]
    assert "malicious" not in info_event.event.content
    assert "Trade was aborted" in info_event.event.content
    assert trade_state.trade is None


@patch("pysaic.controllers.game.send_trade_open_to_game")
def test_initiate_trade_mutual_match_with_bot_not_in_game_accepts(
    mock_open_game, trade_state, mock_incoming_queue, mock_outgoing_queue
):
    from pysaic.enums import IrcEvents

    trade_state.chat_users["Bot"] = ChatUser("Bot", in_game=False)
    trade_state.pending_incoming_trades["Bot"] = (
        "B001",
        datetime.now() + timedelta(seconds=20),
    )

    result = TradeUseCase.initiate_trade(
        "Bot",
        state=trade_state,
        incoming_queue=mock_incoming_queue,
        outgoing_queue=mock_outgoing_queue,
    )

    assert result is True
    assert trade_state.trade is not None
    assert trade_state.trade.session_id == "B001"
    assert trade_state.trade.partner_nick == "Bot"
    assert "Bot" not in trade_state.pending_incoming_trades

    mock_open_game.assert_called_once_with("B001", "Bot")
    ctcp = mock_outgoing_queue.put_nowait.call_args[0][0]
    assert ctcp.target == "Bot"
    assert "SAICTRADE.ACCEPT_REQ 2/B001" in ctcp.content
    assert ctcp.send_as == IrcEvents.PRIVMSG


@patch("pysaic.controllers.game.send_trade_open_to_game")
def test_initiate_trade_case_insensitive_mutual_match(
    mock_open_game, trade_state, mock_incoming_queue, mock_outgoing_queue
):
    from pysaic.enums import IrcEvents

    trade_state.pending_incoming_trades["BotUser"] = (
        "C002",
        datetime.now() + timedelta(seconds=20),
    )

    result = TradeUseCase.initiate_trade(
        "botuser",
        state=trade_state,
        incoming_queue=mock_incoming_queue,
        outgoing_queue=mock_outgoing_queue,
    )

    assert result is True
    assert trade_state.trade is not None
    assert trade_state.trade.session_id == "C002"
    assert "BotUser" not in trade_state.pending_incoming_trades
    ctcp = mock_outgoing_queue.put_nowait.call_args[0][0]
    assert ctcp.target == "BotUser"
    assert "SAICTRADE.ACCEPT_REQ 2/C002" in ctcp.content
    assert ctcp.send_as == IrcEvents.PRIVMSG


@pytest.mark.asyncio
async def test_handle_query_from_game(
    trade_state, mock_incoming_queue, mock_outgoing_queue
):
    from pysaic.script_reader.handlers import _handle_query

    config = Mock()
    config.nick = "Actor_A"
    trade_state.player = Mock()
    trade_state.player.create_chat_user.return_value = ChatUser("Actor_A")
    trade_state.add_message = Mock()

    # Query from game trade chat: "Query/BotUser hello from trade window"
    await _handle_query(
        "BotUser hello from trade window",
        config=config,
        incoming_queue=mock_incoming_queue,
        outgoing_queue=mock_outgoing_queue,
        state=trade_state,
    )

    mock_outgoing_queue.put_nowait.assert_called_once()
    msg = mock_outgoing_queue.put_nowait.call_args[0][0]
    assert msg.target == "BotUser"
    assert msg.content == "hello from trade window"
