"""
Faster trading of identical items: no repeated CHECK for sections the
partner's game already confirmed, item counts (AMOUNT) and the refusal of
trades with clients on another trade protocol version (beta clients).
"""

from datetime import timedelta

import pytest

from pysaic.entities import OutgoingCTCP, OutgoingMessage
from pysaic.use_cases.tests.test_trade_safety import (  # noqa: F401
    Side,
    deliver,
    game,
    pump,
    sides,
)
from pysaic.use_cases.trade import TradeUseCase


def set_amount(side: Side, ref_id: str, amount: str):
    TradeUseCase.handle_game_set_amount(
        f"{side.state.trade.session_id}/{ref_id}/{amount}", **side.kwargs()
    )


def actions(ctcps) -> list[str]:
    """['CHECK', 'ADD', ...] from take_ctcps() output."""
    return [content.split(" ", 1)[0].split(".", 1)[1] for _, content in ctcps]


def mark_all_sent(side: Side):
    """The outgoing queue sent every queued line: run their on_sent hooks."""
    for ctcp in side.sent_ctcps():
        if ctcp.on_sent is not None:
            ctcp.on_sent()


# -----------------------------------------------------------------------------
# Protocol version
# -----------------------------------------------------------------------------


def test_trade_ctcps_use_protocol_2(game):
    a = Side("Actor_A", "Actor_B")
    TradeUseCase.initiate_trade("Actor_B", **a.kwargs())
    [(_, req)] = a.take_ctcps()
    assert req.startswith("SAICTRADE.REQ 2/")


def info_texts(side: Side) -> list[str]:
    return [
        call.args[0].event.content
        for call in side.incoming.put_nowait.call_args_list
    ]


def sent_messages(side: Side) -> list[OutgoingMessage]:
    return [
        call.args[0]
        for call in side.outgoing.put_nowait.call_args_list
        if isinstance(call.args[0], OutgoingMessage)
    ]


@pytest.mark.parametrize("action", ["REQ", "ACCEPT_REQ"])
def test_older_client_request_is_refused_with_notice_and_dm(game, action):
    b = Side("Actor_B", "Actor_A")
    b.receive("Actor_A", f"SAICTRADE.{action} 1/ABCD")
    assert b.state.trade is None
    assert "Actor_A" not in b.state.pending_incoming_trades
    assert any(
        "Actor_A uses an older PySAIC version" in text
        for text in info_texts(b)
    )
    [dm] = sent_messages(b)
    assert dm.target == "Actor_A"
    assert "your PySAIC version is older" in dm.content


def test_newer_client_request_gets_newer_notice(game):
    b = Side("Actor_B", "Actor_A")
    b.receive("Actor_A", "SAICTRADE.REQ 3/ABCD")
    assert any(
        "Actor_A uses a newer PySAIC version" in text for text in info_texts(b)
    )
    [dm] = sent_messages(b)
    assert "my PySAIC version is older" in dm.content


def test_version_notice_is_rate_limited_per_nick(game):
    b = Side("Actor_B", "Actor_A")
    b.receive("Actor_A", "SAICTRADE.REQ 1/ABCD")
    b.receive("Actor_A", "SAICTRADE.REQ 1/ABCE")
    assert len(sent_messages(b)) == 1
    b.state.trade_version_notices["Actor_A"] -= timedelta(seconds=31)
    b.receive("Actor_A", "SAICTRADE.REQ 1/ABCF")
    assert len(sent_messages(b)) == 2


def test_old_version_session_messages_are_ignored_silently(sides, game):
    a, b = sides
    session_id = b.state.trade.session_id
    b.receive("Actor_A", f"SAICTRADE.ADD 1/{session_id}/1/bandage/1/1.00")
    assert sent_messages(b) == []
    assert b.state.trade.partner_items == {}


# -----------------------------------------------------------------------------
# Part 1: no repeated CHECK
# -----------------------------------------------------------------------------


def test_second_identical_item_skips_check(sides, game):
    a, b = sides
    a.game_add("1", "ammo_9x18_fmj", amount="30")
    assert [c.content.split(" ")[0] for c in a.sent_ctcps()] == [
        "\x01SAICTRADE.CHECK"
    ]
    pump(a, b, game)
    assert "1" in b.state.trade.partner_items

    a.game_add("2", "ammo_9x18_fmj", amount="17")
    ctcps = a.take_ctcps()
    assert actions(ctcps) == ["ADD"]
    assert "2" not in a.state.trade.awaiting_partner_check

    for _target, content in ctcps:
        b.receive("Actor_A", content)
    # B's game already confirmed the section: shown at once, no game check
    game.send_trade_check_to_game.assert_not_called()
    assert b.state.trade.partner_items["2"].amount == 17


def test_refused_section_is_dropped_without_asking_again(sides, game):
    a, b = sides
    a.game_add("1", "modded_item")
    deliver(a, b)  # B's game is asked, answers "missing"
    TradeUseCase.handle_game_check_result(
        f"{b.state.trade.session_id}/1/0",
        state=b.state,
        outgoing_queue=b.outgoing,
    )
    deliver(b, a)
    assert "1" not in a.state.trade.my_items

    game.send_trade_check_failed_to_game.reset_mock()
    a.game_add("2", "modded_item")
    assert a.take_ctcps() == []
    assert "2" not in a.state.trade.my_items
    game.send_trade_check_failed_to_game.assert_called_once_with(
        a.state.trade.session_id, "2", "modded_item"
    )


def test_late_detail_check_failure_does_not_mark_section_refused(sides, game):
    a, b = sides
    a.game_add("1", "beer")
    pump(a, b, game)
    # a CHECK_RESP 0 for an item that wasn't waiting for CHECK (the reply to
    # the parts/upgrades check after ITEMDONE) says nothing about the section
    a.receive(
        "Actor_B", f"SAICTRADE.CHECK_RESP 2/{a.state.trade.session_id}/1/0"
    )
    assert a.state.trade.partner_refused_items == set()
    assert "beer" in a.state.trade.partner_known_sections


def test_attachment_sections_must_be_known_too(sides, game):
    a, b = sides
    weapon = "/none/none/s:wpn_addon_scope"
    a.game_add("1", "wpn_ak74", extra=weapon)
    pump(a, b, game)

    a.game_add("2", "wpn_ak74", extra=weapon)
    assert actions(a.take_ctcps())[0] == "ADDCOMPLEX"

    a.game_add("3", "wpn_ak74", extra="/none/none/s:wpn_addon_scope_x")
    assert actions(a.take_ctcps()) == ["CHECK"]


def test_unchecked_add_is_verified_by_our_game_first(sides, game):
    a, b = sides
    session_id = b.state.trade.session_id
    # a (misbehaving) partner sends ADD for a section we never checked
    b.receive("Actor_A", f"SAICTRADE.ADD 2/{session_id}/1/strange_item/1/1")
    assert "1" not in b.state.trade.partner_items
    assert "1" in b.state.trade.partial_partner_items
    game.send_trade_check_to_game.assert_called_once_with(
        session_id, "1", "strange_item", "none"
    )

    TradeUseCase.handle_game_check_result(
        f"{session_id}/1/0", state=b.state, outgoing_queue=b.outgoing
    )
    assert "1" not in b.state.trade.partial_partner_items
    assert "1" not in b.state.trade.partner_items
    assert b.take_ctcps() == [
        ("Actor_A", f"SAICTRADE.CHECK_RESP 2/{session_id}/1/0")
    ]


def test_unchecked_add_is_shown_once_our_game_confirms(sides, game):
    a, b = sides
    session_id = b.state.trade.session_id
    b.receive("Actor_A", f"SAICTRADE.ADD 2/{session_id}/1/bread/2/1")
    TradeUseCase.handle_game_check_result(
        f"{session_id}/1/1", state=b.state, outgoing_queue=b.outgoing
    )
    assert b.state.trade.partner_items["1"].amount == 2
    assert "bread" in b.state.trade.my_game_known_sections


# -----------------------------------------------------------------------------
# Part 2: item counts (AMOUNT)
# -----------------------------------------------------------------------------


def test_amount_update_reaches_partner(sides, game):
    a, b = sides
    a.game_add("1", "bandage")
    pump(a, b, game)

    set_amount(a, "1", "5")
    assert a.state.trade.my_items["1"].amount == 5
    mark_all_sent(a)
    deliver(a, b, game)

    assert b.state.trade.partner_items["1"].amount == 5
    last_add = game.send_trade_partner_add_to_game.call_args.kwargs
    assert last_add["ref_id"] == "1" and last_add["amount"] == "5"
    assert TradeUseCase._offer_hash(a.state.trade) == (
        TradeUseCase._offer_hash(b.state.trade)
    )


def test_quick_amount_changes_send_one_line(sides, game):
    a, b = sides
    a.game_add("1", "bandage")
    pump(a, b, game)

    for amount in ("2", "3", "4", "7"):
        set_amount(a, "1", amount)
    queued = a.sent_ctcps()
    assert len(queued) == 1
    assert queued[0].content == "\x01SAICTRADE.AMOUNT 2/{}/1/7\x01".format(
        a.state.trade.session_id
    )

    mark_all_sent(a)
    assert a.state.trade.queued_amount_updates == {}
    deliver(a, b, game)
    assert b.state.trade.partner_items["1"].amount == 7

    # once sent, the next change is a new line again
    set_amount(a, "1", "6")
    assert len(a.sent_ctcps()) == 1


def test_accept_waits_for_queued_amount(sides, game):
    a, b = sides
    a.game_add("1", "bandage")
    pump(a, b, game)
    set_amount(a, "1", "3")
    a.take_ctcps()  # still "in the queue": on_sent not called yet

    a.game_accept()
    assert not a.state.trade.my_accepted
    assert "ACCEPT" not in actions(a.take_ctcps())


def test_amount_while_waiting_for_check_rides_on_the_add(sides, game):
    a, b = sides
    a.game_add("1", "bandage")
    set_amount(a, "1", "4")
    # only the CHECK is queued: the ADD after CHECK_RESP carries the count
    assert len(a.sent_ctcps()) == 1
    pump(a, b, game)
    assert b.state.trade.partner_items["1"].amount == 4


@pytest.mark.parametrize("bad_amount", ["0", "-2", "x", "999999999"])
def test_invalid_partner_amount_rejects_item(sides, game, bad_amount):
    a, b = sides
    a.game_add("1", "bandage")
    pump(a, b, game)
    session_id = b.state.trade.session_id
    b.receive("Actor_A", f"SAICTRADE.AMOUNT 2/{session_id}/1/{bad_amount}")
    assert "1" not in b.state.trade.partner_items
    assert b.take_ctcps() == [
        ("Actor_A", f"SAICTRADE.CHECK_RESP 2/{session_id}/1/0")
    ]


def test_amount_for_removed_item_is_ignored(sides, game):
    a, b = sides
    session_id = b.state.trade.session_id
    b.receive("Actor_A", f"SAICTRADE.AMOUNT 2/{session_id}/9/5")
    assert b.take_ctcps() == []


def test_del_stops_tracking_queued_amount(sides, game):
    a, b = sides
    a.game_add("1", "bandage")
    pump(a, b, game)
    set_amount(a, "1", "3")
    TradeUseCase.handle_game_del_item(
        f"{a.state.trade.session_id}/1", **a.kwargs()
    )
    assert a.state.trade.queued_amount_updates == {}


def test_bundle_trade_swaps_the_whole_count(sides, game):
    a, b = sides
    a.game_add("1", "ammo_9x18_fmj", amount="30")
    pump(a, b, game)
    set_amount(a, "1", "77")
    mark_all_sent(a)
    pump(a, b, game)

    a.game_accept()
    b.game_accept()
    pump(a, b, game)
    a.game_finalize()
    b.game_finalize()
    pump(a, b, game)

    assert a.state.trade is None and b.state.trade is None
    [delivery] = game.add_item_to_inventory.call_args_list
    assert delivery.kwargs["item_id"] == "ammo_9x18_fmj"
    assert delivery.kwargs["amount"] == "77"


def test_queued_line_rewrite_keeps_ctcp_framing():
    event = OutgoingCTCP(target="x", content="SAICTRADE.AMOUNT 2/AB/1/2")
    TradeUseCase._rewrite_queued_ctcp(event, "AMOUNT", "AB", "1", 9)
    assert event.content == "\x01SAICTRADE.AMOUNT 2/AB/1/9\x01"
