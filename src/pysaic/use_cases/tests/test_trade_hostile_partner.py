"""
A malicious partner client: messages a real PySAIC never sends, sent to
make our game spawn an unchecked section (CTD), to flood us, or to make
us flood others.
"""

from datetime import timedelta

import pytest

from pysaic.entities import OutgoingMessage
from pysaic.use_cases.tests.test_trade_safety import (  # noqa: F401
    Side,
    game,
    sides,
)
from pysaic.use_cases.trade import TradeUseCase
from pysaic.use_cases.trade.constants import MAX_PARTNER_OFFER_ITEMS


def game_answers(side: Side, ref_id: str, status: str):
    TradeUseCase.handle_game_check_result(
        f"{side.state.trade.session_id}/{ref_id}/{status}",
        state=side.state,
        outgoing_queue=side.outgoing,
    )


def trade_line(side: Side, action: str, *fields: str) -> str:
    return "/".join(
        [f"SAICTRADE.{action} 2", side.state.trade.session_id, *fields]
    )


@pytest.fixture
def victim(sides, game):
    _, b = sides
    b.take_ctcps()
    game.send_trade_check_to_game.reset_mock()
    return b


def test_reused_ref_cannot_slip_a_section_into_a_running_check(victim, game):
    victim.receive(
        "Actor_A", trade_line(victim, "CHECK", "1", "bandage", "1", "1.00")
    )
    # same ref again before our game answered: rejected, not re-checked
    victim.receive(
        "Actor_A", trade_line(victim, "CHECK", "1", "fake_sec", "1", "1.00")
    )
    assert game.send_trade_check_to_game.call_count == 1
    game_answers(victim, "1", "1")
    assert "fake_sec" not in victim.state.trade.my_game_known_sections
    assert "bandage" in victim.state.trade.my_game_known_sections


def test_del_does_not_free_a_ref_while_our_game_checks_it(victim, game):
    victim.receive(
        "Actor_A", trade_line(victim, "ADD", "1", "bandage", "1", "1.00")
    )
    victim.receive("Actor_A", trade_line(victim, "DEL", "1"))
    victim.receive(
        "Actor_A", trade_line(victim, "ADD", "1", "fake_sec", "1", "1.00")
    )
    game_answers(victim, "1", "1")
    assert "fake_sec" not in victim.state.trade.my_game_known_sections
    assert victim.state.trade.partner_items == {}


def test_modify_after_itemdone_is_rejected(victim, game):
    victim.receive(
        "Actor_A",
        trade_line(victim, "ADDCOMPLEX", "1", "wpn_ak74", "1", "1.00"),
    )
    victim.receive(
        "Actor_A", trade_line(victim, "MODIFY", "1", "upgrades", "up_real")
    )
    victim.receive("Actor_A", trade_line(victim, "ITEMDONE", "1"))
    victim.take_ctcps()
    # our game is checking up_real now; a new upgrade would go unchecked
    victim.receive(
        "Actor_A", trade_line(victim, "MODIFY", "1", "upgrades", "up_fake")
    )
    game_answers(victim, "1", "1")
    assert "1" not in victim.state.trade.partner_items
    assert (
        "Actor_A",
        trade_line(victim, "CHECK_RESP", "1", "0"),
    ) in victim.take_ctcps()


def test_modify_on_pending_simple_add_is_rejected(victim, game):
    victim.receive(
        "Actor_A", trade_line(victim, "ADD", "1", "bandage", "1", "1.00")
    )
    victim.receive(
        "Actor_A", trade_line(victim, "MODIFY", "1", "upgrades", "up_fake")
    )
    game_answers(victim, "1", "1")
    assert victim.state.trade.partner_items == {}


def test_repeated_itemdone_starts_one_check(victim, game):
    victim.receive(
        "Actor_A",
        trade_line(victim, "ADDCOMPLEX", "1", "wpn_ak74", "1", "1.00"),
    )
    victim.receive(
        "Actor_A", trade_line(victim, "MODIFY", "1", "upgrades", "up_real")
    )
    for _ in range(5):
        victim.receive("Actor_A", trade_line(victim, "ITEMDONE", "1"))
    assert game.send_trade_check_to_game.call_count == 1


@pytest.mark.parametrize("ref_id", ["a1", "-1", "1.5", "１", "1234567890"])
def test_bad_refs_are_ignored(victim, game, ref_id):
    victim.receive(
        "Actor_A", trade_line(victim, "CHECK", ref_id, "bandage", "1", "1.00")
    )
    victim.receive(
        "Actor_A", trade_line(victim, "ADD", ref_id, "bandage", "1", "1.00")
    )
    assert game.send_trade_check_to_game.call_count == 0
    assert victim.state.trade.partner_items == {}
    assert victim.state.trade.partial_partner_items == {}


def test_offer_size_is_capped(victim, game):
    victim.state.trade.my_game_known_sections.add("bandage")
    for ref in range(MAX_PARTNER_OFFER_ITEMS + 5):
        victim.receive(
            "Actor_A",
            trade_line(victim, "ADD", str(ref), "bandage", "1", "1.00"),
        )
    assert len(victim.state.trade.partner_items) == MAX_PARTNER_OFFER_ITEMS


def test_readding_a_shown_ref_is_rejected(victim, game):
    victim.state.trade.my_game_known_sections.update({"bandage", "medkit"})
    victim.receive(
        "Actor_A", trade_line(victim, "ADD", "1", "bandage", "1", "1.00")
    )
    victim.receive(
        "Actor_A", trade_line(victim, "ADD", "1", "medkit", "1", "1.00")
    )
    assert victim.state.trade.partner_items == {}


def test_amount_for_item_with_upgrades_is_rejected(victim, game):
    victim.receive(
        "Actor_A",
        trade_line(victim, "ADDCOMPLEX", "1", "wpn_ak74", "1", "1.00"),
    )
    victim.receive(
        "Actor_A", trade_line(victim, "MODIFY", "1", "upgrades", "up_real")
    )
    victim.receive("Actor_A", trade_line(victim, "ITEMDONE", "1"))
    game_answers(victim, "1", "1")
    assert "1" in victim.state.trade.partner_items
    victim.receive("Actor_A", trade_line(victim, "AMOUNT", "1", "50"))
    assert "1" not in victim.state.trade.partner_items


def test_amount_while_streaming_is_rejected(victim, game):
    victim.receive(
        "Actor_A",
        trade_line(victim, "ADDCOMPLEX", "1", "wpn_ak74", "1", "1.00"),
    )
    victim.receive("Actor_A", trade_line(victim, "AMOUNT", "1", "50"))
    assert victim.state.trade.partial_partner_items == {}


def test_repeated_same_amount_does_not_redraw(victim, game):
    victim.state.trade.my_game_known_sections.add("bandage")
    victim.receive(
        "Actor_A", trade_line(victim, "ADD", "1", "bandage", "1", "1.00")
    )
    victim.receive("Actor_A", trade_line(victim, "AMOUNT", "1", "5"))
    game.send_trade_partner_add_to_game.reset_mock()
    game.send_trade_reset_accept_to_game.reset_mock()
    for _ in range(20):
        victim.receive("Actor_A", trade_line(victim, "AMOUNT", "1", "5"))
    game.send_trade_partner_add_to_game.assert_not_called()
    game.send_trade_reset_accept_to_game.assert_not_called()


def test_unrequested_check_resp_does_not_resend_my_item(sides, game):
    a, b = sides
    a.state.trade.partner_known_sections.add("bandage")
    a.game_add("1", "bandage")
    assert len(a.take_ctcps()) == 1  # the ADD
    for _ in range(10):
        a.receive("Actor_B", trade_line(a, "CHECK_RESP", "1", "1"))
    assert a.take_ctcps() == []


def sent_messages(side: Side) -> list[OutgoingMessage]:
    return [
        call.args[0]
        for call in side.outgoing.put_nowait.call_args_list
        if isinstance(call.args[0], OutgoingMessage)
    ]


def test_version_notice_flood_from_many_nicks_is_limited(game):
    b = Side("Actor_B", "Actor_A")
    for number in range(50):
        b.receive(f"Spam{number}", "SAICTRADE.REQ 1/ABCD")
    assert len(sent_messages(b)) == 1
    # old entries are dropped, so the table can't grow without end
    for nick in b.state.trade_version_notices:
        b.state.trade_version_notices[nick] -= timedelta(seconds=31)
    b.receive("Spam99", "SAICTRADE.REQ 1/ABCD")
    assert list(b.state.trade_version_notices) == ["Spam99"]
    assert len(sent_messages(b)) == 2


# -----------------------------------------------------------------------------
# Block trades option
# -----------------------------------------------------------------------------


@pytest.fixture
def trades_blocked(mock_config):
    mock_config.block_trades = True
    return mock_config


def info_texts(side: Side) -> list[str]:
    return [
        call.args[0].event.content
        for call in side.incoming.put_nowait.call_args_list
    ]


def test_blocked_trades_ignore_requests_silently(game, trades_blocked):
    b = Side("Actor_B", "Actor_A")
    b.receive("Actor_A", "SAICTRADE.REQ 2/ABCD")
    assert b.state.pending_incoming_trades == {}
    assert info_texts(b) == []
    assert b.outgoing.put_nowait.call_count == 0


def test_blocked_trades_ignore_accept_req(game, trades_blocked):
    a = Side("Actor_A", "Actor_B")
    a.state.pending_outgoing_trades["Actor_B"] = ("ABCD", None)
    a.receive("Actor_B", "SAICTRADE.ACCEPT_REQ 2/ABCD")
    assert a.state.trade is None


def test_blocked_trades_refuse_trade_command(game, trades_blocked):
    a = Side("Actor_A", "Actor_B")
    assert TradeUseCase.initiate_trade("Actor_B", **a.kwargs()) is False
    assert a.outgoing.put_nowait.call_count == 0
    assert info_texts(a) == [
        "Trades are blocked. Change it in Options > Gameplay."
    ]
