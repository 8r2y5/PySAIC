"""What the outgoing queue actually writes to IRC, and its rate limit."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import pytest

from pysaic.entities import (
    OutgoingCommand,
    OutgoingCTCP,
    OutgoingJoin,
    OutgoingMessage,
    OutgoingPart,
    OutgoingQuery,
    OutgoingQueue,
)
from pysaic.enums import IrcEvents, NetworkDestroyReasonEnum
from pysaic.tasks import outgoing_queue as module
from pysaic.tasks.outgoing_queue import (
    handle_join,
    handle_part,
    outgoing_queue_processing,
)


def _state(in_channel=True):
    welcome, shutdown, in_chan = (
        asyncio.Event(),
        asyncio.Event(),
        asyncio.Event(),
    )
    welcome.set()
    if in_channel:
        in_chan.set()
    return SimpleNamespace(
        got_server_welcome_message=welcome,
        shutting_down=shutdown,
        is_in_channel=in_chan,
        set_not_in_channel=in_chan.clear,
    )


async def _run(events, state=None):
    """Feeds events through the queue loop; returns (irc, incoming)."""
    irc, incoming = Mock(), Mock()
    irc.async_send = AsyncMock()
    incoming.put = AsyncMock()
    queue = OutgoingQueue()
    for event in events:
        queue.put_nowait(event)
    queue.put_nowait(None)
    with patch.object(module.asyncio, "sleep", AsyncMock()) as sleep:
        await asyncio.wait_for(
            outgoing_queue_processing(
                irc,
                queue,
                incoming,
                state or _state(),
                asyncio.get_running_loop(),
            ),
            timeout=2,
        )
    irc.sleep = sleep
    return irc, incoming


def _sent(irc):
    return [c.args[0] for c in irc.async_send.call_args_list]


@pytest.mark.asyncio
async def test_message_and_query_become_privmsg_without_newlines():
    irc, incoming = await _run(
        [
            OutgoingMessage("#chan", "hello\nworld"),
            OutgoingQuery("Friend", "psst"),
        ]
    )
    assert _sent(irc) == [
        "PRIVMSG #chan :helloworld",
        "PRIVMSG Friend :psst",
    ]
    # every chat message we send counts as activity (AFK)
    assert incoming.put.await_count == 2


@pytest.mark.asyncio
async def test_ctcp_is_sent_and_on_sent_runs_after():
    on_sent = Mock()
    irc, _ = await _run(
        [OutgoingCTCP("Friend", "SAICTRADE.ADD 1/AB", on_sent=on_sent)]
    )
    assert _sent(irc) == ["NOTICE Friend :\x01SAICTRADE.ADD 1/AB\x01"]
    on_sent.assert_called_once_with()


@pytest.mark.asyncio
async def test_failing_on_sent_does_not_stop_the_queue():
    irc, _ = await _run(
        [
            OutgoingCTCP("Friend", "A", on_sent=Mock(side_effect=ValueError)),
            OutgoingMessage("#chan", "still sent"),
        ]
    )
    assert _sent(irc)[-1] == "PRIVMSG #chan :still sent"


@pytest.mark.asyncio
async def test_command_is_sent_as_raw_line():
    irc, _ = await _run([OutgoingCommand(IrcEvents.NICK, ["new_nick"])])
    assert _sent(irc) == ["NICK new_nick"]


@pytest.mark.asyncio
async def test_unknown_event_is_skipped():
    irc, _ = await _run(["not an event", OutgoingMessage("#chan", "after")])
    assert _sent(irc) == ["PRIVMSG #chan :after"]


@pytest.mark.asyncio
async def test_messages_are_rate_limited_to_one_per_second():
    irc, _ = await _run(
        [OutgoingMessage("#chan", "one"), OutgoingMessage("#chan", "two")]
    )
    waits = [c.args[0] for c in irc.sleep.call_args_list]
    assert waits and all(0 < wait <= 1 for wait in waits)


@pytest.mark.asyncio
async def test_part_sends_reason_and_leaves_channel():
    state = _state(in_channel=True)
    irc = Mock(async_send=AsyncMock())
    with patch.object(module, "put_disconnected", AsyncMock()) as put:
        await handle_part(
            OutgoingPart("#chan", NetworkDestroyReasonEnum.psy_storm),
            state,
            irc,
        )
    line = irc.async_send.call_args.args[0]
    assert line.startswith("PART #chan")
    assert not state.is_in_channel.is_set()
    put.assert_awaited_once_with(NetworkDestroyReasonEnum.psy_storm)


@pytest.mark.asyncio
async def test_part_when_not_in_channel_sends_nothing():
    irc = Mock(async_send=AsyncMock())
    with patch.object(module, "put_disconnected", AsyncMock()) as put:
        await handle_part(OutgoingPart("#chan"), _state(False), irc)
    irc.async_send.assert_not_called()
    put.assert_not_called()


@pytest.mark.asyncio
async def test_join_with_and_without_key():
    irc = Mock(async_send=AsyncMock())
    await handle_join(OutgoingJoin("#chan"), _state(False), irc)
    await handle_join(OutgoingJoin("#priv", "key"), _state(False), irc)
    assert _sent(irc) == ["JOIN #chan", "JOIN #priv key"]


@pytest.mark.asyncio
async def test_join_when_already_in_channel_sends_nothing():
    irc = Mock(async_send=AsyncMock())
    await handle_join(OutgoingJoin("#chan"), _state(True), irc)
    irc.async_send.assert_not_called()
