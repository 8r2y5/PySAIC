"""The app's local sockets: the focus command and the game message pump."""

import asyncio
import logging
from unittest.mock import AsyncMock, Mock, patch

import pytest

from pysaic.entities import IncomingQueue
from pysaic.enums import AppEventEnum
from pysaic.use_cases import local_server
from pysaic.use_cases.local_server import (
    PySAICClientProtocol,
    ask_instance_to_focus,
    game_message_processor,
)


def _connected_protocol():
    incoming_queue = IncomingQueue()
    protocol = PySAICClientProtocol(incoming_queue)
    transport = Mock()
    protocol.connection_made(transport)
    return protocol, transport, incoming_queue


def _queued_events(incoming_queue):
    events = []
    while not incoming_queue.empty():
        events.append(incoming_queue.get_nowait().event)
    return events


def test_focus_command_asks_app_to_focus_and_answers_ok():
    protocol, transport, incoming_queue = _connected_protocol()

    protocol.data_received(b"focus\n")

    events = _queued_events(incoming_queue)
    assert [event.what for event in events] == [AppEventEnum.FOCUS]
    transport.write.assert_called_once_with(b"OK\n")


def test_focus_command_ignores_case_blank_lines_and_spaces():
    protocol, transport, incoming_queue = _connected_protocol()

    protocol.data_received(b"\n  FOCUS  \r\n\nFocus\n")

    events = _queued_events(incoming_queue)
    assert [event.what for event in events] == [AppEventEnum.FOCUS] * 2
    assert transport.write.call_count == 2


def test_unknown_command_is_only_logged(caplog):
    protocol, transport, incoming_queue = _connected_protocol()

    with caplog.at_level(logging.WARNING):
        protocol.data_received(b"exit\n")

    assert incoming_queue.empty()
    transport.write.assert_not_called()
    assert "Unknown command received: 'exit'" in caplog.text


def test_connection_lost_forgets_transport():
    protocol, _transport, _incoming_queue = _connected_protocol()

    protocol.connection_lost(None)

    assert protocol.transport is None


@pytest.mark.asyncio
async def test_game_message_processor_parses_lines_until_sentinel():
    message_queue = asyncio.Queue()
    incoming_queue = IncomingQueue()
    for line in ("Handshake/1", "Status/afk", None, "never read"):
        message_queue.put_nowait(line)

    with (
        patch.object(local_server, "game_message_queue", message_queue),
        patch.object(local_server, "parse_line", AsyncMock()) as parse_line,
    ):
        await asyncio.wait_for(
            game_message_processor(incoming_queue=incoming_queue), timeout=1
        )

    assert [call.args for call in parse_line.call_args_list] == [
        ("Handshake/1", incoming_queue),
        ("Status/afk", incoming_queue),
    ]
    assert message_queue.get_nowait() == "never read"


@pytest.mark.asyncio
async def test_ask_instance_to_focus_reaches_running_instance():
    incoming_queue = IncomingQueue()
    loop = asyncio.get_running_loop()
    server = await loop.create_server(
        lambda: PySAICClientProtocol(incoming_queue), "127.0.0.1", 0
    )
    port = server.sockets[0].getsockname()[1]
    try:
        with patch.object(local_server, "PORT", port):
            await ask_instance_to_focus()
        for _attempt in range(50):
            if not incoming_queue.empty():
                break
            await asyncio.sleep(0.01)
    finally:
        server.close()
        await server.wait_closed()

    events = _queued_events(incoming_queue)
    assert [event.what for event in events] == [AppEventEnum.FOCUS]


@pytest.mark.asyncio
async def test_ask_instance_to_focus_without_instance_only_logs(caplog):
    refused = AsyncMock(side_effect=ConnectionRefusedError)

    with (
        patch.object(local_server.asyncio, "open_connection", refused),
        caplog.at_level(logging.INFO),
    ):
        await ask_instance_to_focus()

    assert "Could not connect to existing instance to focus." in caplog.text
