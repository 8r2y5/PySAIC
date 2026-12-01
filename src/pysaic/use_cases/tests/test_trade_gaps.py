"""
Trade paths that had no tests: the partner's game rejecting our item,
removing items from the window, failed inventory checks, timeouts,
malformed partner messages and payloads for an old session.
"""

from datetime import datetime, timedelta
from unittest.mock import AsyncMock, patch

import inject
import pytest

from pysaic.entities import IncomingQueue, OutgoingQueue
from pysaic.state import State
from pysaic.use_cases import trade as trade_module
from pysaic.use_cases.tests.test_trade_safety import (  # noqa: F401 fixtures
    Side,
    deliver,
    game,
    pump,
    sides,
)
from pysaic.use_cases.trade import (
    TRADE_INACTIVITY_TIMEOUT_SECONDS,
    TradeUseCase,
)


def _contents(side: Side):
    return [c for _, c in side.take_ctcps()]


def _accept_both(a: Side, b: Side, game):
    pump(a, b, game)
    a.game_accept()
    b.game_accept()
    pump(a, b, game)
    assert a.state.trade.my_accepted and a.state.trade.partner_accepted


@pytest.fixture
def bind_side():
    """Points inject at one Side, for code that injects its own state."""

    def _bind(side: Side):
        def binder(b):
            b.bind(State, side.state)
            b.bind(IncomingQueue, side.incoming)
            b.bind(OutgoingQueue, side.outgoing)

        inject.clear_and_configure(binder)

    return _bind


# --- partner's game rejects our item (CHECK_RESP 0) -------------------------


def test_partner_rejecting_our_item_drops_it_from_offer(sides, game):
    a, b = sides
    a.game_add("1", "mod_only_item")
    sid = a.state.trade.session_id
    a.take_ctcps()  # the CHECK

    a.receive("Actor_B", f"SAICTRADE.CHECK_RESP 1/{sid}/1/0")

    assert "1" not in a.state.trade.my_items
    assert "1" not in a.state.trade.awaiting_partner_check
    game.send_trade_check_failed_to_game.assert_called_once_with(
        sid, "1", "mod_only_item"
    )
    # the item must never be offered with ADD
    assert not [c for c in _contents(a) if "SAICTRADE.ADD" in c]


def test_check_resp_for_unknown_item_is_ignored(sides, game):
    a, _ = sides
    sid = a.state.trade.session_id
    a.receive("Actor_B", f"SAICTRADE.CHECK_RESP 1/{sid}/99/1")
    assert a.take_ctcps() == []
    game.send_trade_check_failed_to_game.assert_not_called()


# --- removing an item from the trade window ---------------------------------


def test_removing_item_tells_partner_and_resets_acceptance(sides, game):
    a, b = sides
    a.game_add("1", "beer")
    _accept_both(a, b, game)
    assert "1" in b.state.trade.partner_items

    TradeUseCase.handle_game_del_item(
        f"{a.state.trade.session_id}/1", **a.kwargs()
    )

    assert "1" not in a.state.trade.my_items
    assert a.state.trade.my_accepted is False
    pump(a, b, game)
    assert "1" not in b.state.trade.partner_items
    assert b.state.trade.my_accepted is False


def test_removing_item_after_finalize_aborts(sides, game):
    a, b = sides
    a.game_add("1", "beer")
    _accept_both(a, b, game)
    a.game_finalize()
    assert a.state.trade.my_finalized

    TradeUseCase.handle_game_del_item(
        f"{a.state.trade.session_id}/1", **a.kwargs()
    )

    assert a.state.trade is None
    game.send_trade_abort_to_game.assert_called()
    assert any("SAICTRADE.CANCEL" in c for c in _contents(a))


def test_adding_item_after_finalize_aborts(sides, game):
    a, b = sides
    a.game_add("1", "beer")
    _accept_both(a, b, game)
    a.game_finalize()
    assert a.state.trade.my_finalized

    a.game_add("2", "vodka")

    assert a.state.trade is None
    game.add_item_to_inventory.assert_not_called()


# --- final inventory check --------------------------------------------------


def test_failed_inventory_check_cancels_trade_for_both(sides, game):
    a, b = sides
    a.game_add("1", "beer")
    _accept_both(a, b, game)

    TradeUseCase.handle_game_verify_result(
        f"{a.state.trade.session_id}/0", **a.kwargs()
    )

    assert a.state.trade is None
    cancel = [c for c in _contents(a) if "SAICTRADE.CANCEL" in c]
    assert cancel and cancel[0].endswith("/inventory_verification_failed")
    game.add_item_to_inventory.assert_not_called()


def test_finalize_without_both_accepts_does_not_commit(sides, game):
    a, b = sides
    a.game_add("1", "beer")
    pump(a, b, game)
    a.game_accept()  # B never accepts

    a.game_finalize()

    assert a.state.trade.my_finalized is False
    assert not [c for c in _contents(a) if "SAICTRADE.COMMIT" in c]


# --- payloads from the game for an older trade window -----------------------


@pytest.mark.parametrize(
    "handler,payload",
    [
        ("handle_game_add_item", "DEAD/1/beer/1/single/1.00"),
        ("handle_game_del_item", "DEAD/1"),
        ("handle_game_accept", "DEAD"),
        ("handle_game_verify_result", "DEAD/1"),
    ],
)
def test_game_payload_for_old_session_is_ignored(
    sides, game, handler, payload
):
    a, _ = sides
    before = (dict(a.state.trade.my_items), a.state.trade.my_accepted)
    getattr(TradeUseCase, handler)(payload, **a.kwargs())
    assert a.state.trade is not None
    assert (dict(a.state.trade.my_items), a.state.trade.my_accepted) == before
    assert a.take_ctcps() == []


def test_game_check_result_for_old_session_is_ignored(sides, game):
    a, _ = sides
    TradeUseCase.handle_game_check_result(
        "DEAD/1/1", state=a.state, outgoing_queue=a.outgoing
    )
    assert a.take_ctcps() == []


# --- timeouts ---------------------------------------------------------------


@pytest.mark.asyncio
async def test_idle_trade_times_out(sides, game, bind_side):
    a, _ = sides
    bind_side(a)
    a.state.trade.last_activity = datetime.now() - timedelta(
        seconds=TRADE_INACTIVITY_TIMEOUT_SECONDS + 1
    )
    # the abort runs with the injected state, so its chat notice is the
    # one game call the `game` fixture doesn't cover
    with (
        patch.object(trade_module.asyncio, "sleep", AsyncMock()),
        patch("pysaic.use_cases.trade.send_trade_notice_to_game"),
    ):
        await TradeUseCase._watch_inactivity(a.state.trade.session_id)

    assert a.state.trade is None
    game.send_trade_abort_to_game.assert_called()
    assert any(c.endswith("/timeout") for c in _contents(a))


@pytest.mark.asyncio
async def test_watchdog_stops_when_trade_was_replaced(sides, game, bind_side):
    a, _ = sides
    bind_side(a)
    a.state.trade.last_activity = datetime.now() - timedelta(days=1)
    with patch.object(trade_module.asyncio, "sleep", AsyncMock()):
        await TradeUseCase._watch_inactivity("OLD1")

    assert a.state.trade is not None


@pytest.mark.asyncio
async def test_unanswered_trade_request_expires(game):
    a = Side("Actor_A", "Actor_B")
    TradeUseCase.initiate_trade("Actor_B", **a.kwargs())
    session_id = a.state.pending_outgoing_trades["Actor_B"][0]

    with patch.object(trade_module.asyncio, "sleep", AsyncMock()):
        await TradeUseCase._schedule_handshake_timeout(
            "Actor_B",
            session_id,
            state=a.state,
            incoming_queue=a.incoming,
        )

    assert "Actor_B" not in a.state.pending_outgoing_trades


@pytest.mark.asyncio
async def test_old_request_timeout_keeps_newer_request(game):
    a = Side("Actor_A", "Actor_B")
    TradeUseCase.initiate_trade("Actor_B", **a.kwargs())
    newer = a.state.pending_outgoing_trades["Actor_B"]

    with patch.object(trade_module.asyncio, "sleep", AsyncMock()):
        await TradeUseCase._schedule_handshake_timeout(
            "Actor_B",
            "OLD1",
            state=a.state,
            incoming_queue=a.incoming,
        )

    assert a.state.pending_outgoing_trades["Actor_B"] == newer


# --- malformed messages from the partner ------------------------------------


@pytest.mark.parametrize(
    "content",
    [
        "SAICTRADE.ADD",  # no parameters at all
        "SAICTRADE.ADD 1",  # no session id
        "SAICTRADE.CANCEL 2/{sid}/user_cancelled",  # other protocol version
        "SAICTRADE.NOPE 1/{sid}/x",  # unknown action
    ],
)
def test_malformed_partner_message_changes_nothing(sides, game, content):
    a, _ = sides
    sid = a.state.trade.session_id
    a.receive("Actor_B", content.format(sid=sid))
    assert a.state.trade is not None and a.state.trade.session_id == sid
    assert a.take_ctcps() == []


@pytest.mark.parametrize("condition", ["abc", "", "inf"])
def test_partner_item_with_bad_condition_is_rejected(sides, game, condition):
    a, _ = sides
    sid = a.state.trade.session_id
    a.receive("Actor_B", f"SAICTRADE.ADD 1/{sid}/7/beer/1/{condition}")
    assert "7" not in a.state.trade.partner_items
    assert ("Actor_B", f"SAICTRADE.CHECK_RESP 1/{sid}/7/0") in a.take_ctcps()


def test_streamed_attachments_and_upgrades_are_kept(sides, game):
    a, _ = sides
    sid = a.state.trade.session_id
    a.receive("Actor_B", f"SAICTRADE.ADDCOMPLEX 1/{sid}/3/wpn_ak74/1/0.5")
    a.receive("Actor_B", f"SAICTRADE.MODIFY 1/{sid}/3/upgrades/up_a,,up_b")
    a.receive(
        "Actor_B",
        f"SAICTRADE.MODIFY 1/{sid}/3/attach/wpn_addon_scope:s,garbage",
    )
    item = a.state.trade.partial_partner_items["3"]
    assert item.upgrades == ["up_a", "up_b"]
    assert item.attachments == {"s": "wpn_addon_scope"}


def test_modify_for_unknown_item_is_ignored(sides, game):
    a, _ = sides
    sid = a.state.trade.session_id
    a.receive("Actor_B", f"SAICTRADE.MODIFY 1/{sid}/42/upgrades/up_a")
    assert "42" not in a.state.trade.partial_partner_items
    assert a.take_ctcps() == []


# --- delivery of traded items -----------------------------------------------


def test_failed_redelivery_keeps_items_queued(game):
    a = Side("Actor_A", "Actor_B")
    delivery = dict(item_id="beer", amount=1, condition=1.0)
    a.state.pending_trade_deliveries = [delivery]
    game.add_item_to_inventory.return_value = False

    TradeUseCase.deliver_pending_items(state=a.state)

    assert a.state.pending_trade_deliveries == [delivery]
