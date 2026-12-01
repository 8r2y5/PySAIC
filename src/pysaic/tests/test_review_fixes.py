"""Regression tests for the fixes from the 2026-11 code review."""

import asyncio
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from pysaic.entities import ErrorEvent, IncomingEvent, OutgoingMessage
from pysaic.log.utils import mask_secrets
from pysaic.script_reader.entities import AttachmentEnum, InventoryItem


@pytest.mark.parametrize(
    "line,secret",
    [
        (">> PRIVMSG NickServ :IDENTIFY hunter2", "hunter2"),
        (">> PRIVMSG NickServ :RECOVER nick hunter2", "hunter2"),
        (">> PRIVMSG NickServ :RELEASE nick hunter2", "hunter2"),
        (">> PASS hunter2", "hunter2"),
        (
            "Processing event: OutgoingMessage(target='NickServ', content='IDENTIFY hunter2', created_at=...)",
            "hunter2",
        ),
    ],
)
def test_mask_secrets_hides_passwords(line, secret):
    masked = mask_secrets(line)
    assert secret not in masked
    assert "****" in masked


def test_mask_secrets_leaves_normal_chat_alone():
    line = ">> PRIVMSG #chan :hello, the pass is closed today"
    assert mask_secrets(line) == line


def test_irc_protocol_keeps_pong_handler_and_overrides_ping():
    from pysaic import irc_protocol

    loop = asyncio.new_event_loop()
    try:
        irc = irc_protocol.PySaicIrcProtocol([], nick="x", loop=loop)
        handlers = {cmd: handler for cmd, handler in irc.handlers.values()}
        assert handlers["PING"] is irc_protocol._internal_ping
        assert handlers["PONG"] is not irc_protocol._internal_ping
        irc.close()
        loop.run_until_complete(asyncio.sleep(0))
    finally:
        loop.close()


def test_irc_send_strips_line_breaks_and_masks_log():
    from pysaic.irc_protocol import PySaicIrcProtocol

    loop = asyncio.new_event_loop()
    try:
        irc = PySaicIrcProtocol([], nick="x", loop=loop)
        irc._connected = True
        irc._transport = Mock()
        irc.logger = Mock()
        loop.run_until_complete(
            irc._send("PRIVMSG NickServ :IDENTIFY pw\r\nQUIT :bye")
        )
        written = irc._transport.write.call_args.args[0]
        assert written == b"PRIVMSG NickServ :IDENTIFY pwQUIT :bye\r\n"
        assert "pw" not in irc.logger.info.call_args.args[1]
        irc.close()
        loop.run_until_complete(asyncio.sleep(0))
    finally:
        loop.close()


def _game_protocol():
    from pysaic.use_cases.game_client import GameClientProtocol

    queue = Mock()
    return GameClientProtocol(queue), queue


def test_game_protocol_joins_lines_split_across_packets():
    protocol, queue = _game_protocol()
    protocol.data_received(b"Money/10")
    protocol.data_received(b"0\nRank/nov")
    protocol.data_received(b"ice\n")
    lines = [c.args[0] for c in queue.put_nowait.call_args_list]
    assert lines == ["Money/100", "Rank/novice"]


def test_game_protocol_survives_non_utf8_bytes():
    protocol, queue = _game_protocol()
    protocol.data_received("Message/stalker/Привет\n".encode("cp1251"))
    protocol.data_received("Message/stalker/Привет\n".encode("utf-8"))
    lines = [c.args[0] for c in queue.put_nowait.call_args_list]
    assert lines == ["Message/stalker/Привет", "Message/stalker/Привет"]


def test_game_protocol_handles_split_multibyte_character():
    protocol, queue = _game_protocol()
    data = "Message/stalker/żółw\n".encode("utf-8")
    protocol.data_received(data[:18])
    protocol.data_received(data[18:])
    assert queue.put_nowait.call_args.args[0] == "Message/stalker/żółw"


def _transport_router(current_transport, closed_transport):
    from pysaic.router.app_event_router import AppEventRouter

    router = AppEventRouter.__new__(AppEventRouter)
    router.state = SimpleNamespace(
        game_transport=current_transport,
        is_game_running=False,
        mark_game_away=Mock(),
    )
    router.event = SimpleNamespace(
        event=SimpleNamespace(payload=closed_transport)
    )
    router._handle_user_state_according_to_game_process = Mock()
    return router


def test_old_game_connection_closing_keeps_new_one():
    new, old = Mock(), Mock()
    router = _transport_router(new, old)
    router._handle_game_transport_deleted()
    assert router.state.game_transport is new


def test_current_game_connection_closing_clears_it():
    current = Mock()
    router = _transport_router(current, current)
    router._handle_game_transport_deleted()
    assert router.state.game_transport is None


def test_outgoing_queue_stops_on_exit_when_never_connected():
    from pysaic.entities import OutgoingQueue
    from pysaic.tasks.outgoing_queue import outgoing_queue_processing

    async def scenario():
        state = SimpleNamespace(
            got_server_welcome_message=asyncio.Event(),
            shutting_down=asyncio.Event(),
        )
        queue = OutgoingQueue()
        task = asyncio.ensure_future(
            outgoing_queue_processing(
                Mock(), queue, Mock(), state, asyncio.get_running_loop()
            )
        )
        await queue.put(OutgoingMessage("#chan", "queued while offline"))
        await asyncio.sleep(0.05)
        assert not task.done()  # waiting for the server, as before

        state.shutting_down.set()
        await asyncio.wait_for(task, timeout=1)

    asyncio.run(scenario())


def test_outgoing_queue_stops_on_none_when_never_connected():
    from pysaic.entities import OutgoingQueue
    from pysaic.tasks.outgoing_queue import outgoing_queue_processing

    async def scenario():
        state = SimpleNamespace(
            got_server_welcome_message=asyncio.Event(),
            shutting_down=asyncio.Event(),
        )
        queue = OutgoingQueue()
        task = asyncio.ensure_future(
            outgoing_queue_processing(
                Mock(), queue, Mock(), state, asyncio.get_running_loop()
            )
        )
        await queue.put(None)
        await asyncio.wait_for(task, timeout=1)

    asyncio.run(scenario())


def test_inventory_item_parses_parts_upgrades_and_attachments():
    item = InventoryItem.from_line(
        "wpn_ak74/123/0.85/1/single/5000"
        "/barrel:0.65:300|bolt:0.9:200"
        "/up_a:100|up_b:150"
        "/s:wpn_addon_scope:800|sn:wpn_sil:400"
        "/true"
    )
    assert item.item_id == "wpn_ak74"
    assert item.condition == Decimal("0.85")
    assert item.estimated_value == Decimal("5000")
    assert [p.item_id for p in item.parts] == ["barrel", "bolt"]
    assert [u.item_id for u in item.upgrades] == ["up_a", "up_b"]
    assert [(a.item_id, a.attachment_type) for a in item.attachments] == [
        ("wpn_addon_scope", AttachmentEnum.scope),
        ("wpn_sil", AttachmentEnum.silencer),
    ]
    assert item.attachments[0].value == Decimal("800")
    assert item.is_equipped is True


def test_error_line_from_game_reaches_the_chat():
    from pysaic.script_reader.handlers import _handle_error

    queue = Mock()

    async def put(event):
        queue.put_nowait(event)

    queue.put = put
    asyncio.run(
        _handle_error("Something broke", Mock(), queue, Mock(), Mock())
    )
    event = queue.put_nowait.call_args.args[0]
    assert isinstance(event, IncomingEvent)
    assert isinstance(event.event, ErrorEvent)
    assert event.event.content == "Something broke"


def test_inventory_end_with_empty_inventory_does_not_crash():
    from pysaic.script_reader.handlers import Inventory
    from pysaic.state import StateInventory

    state = SimpleNamespace(inventory=StateInventory())
    asyncio.run(Inventory._handle_inventory_start("", None, None, None, state))
    asyncio.run(Inventory._handle_inventory_end("", None, None, None, state))
