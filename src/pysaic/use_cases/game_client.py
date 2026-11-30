import asyncio
import logging

import inject

from pysaic.entities import IncomingQueue
from pysaic.enums import AppEventEnum

logger = logging.getLogger(__name__)


class PySAICTransportProxy:
    def __init__(self, transport):
        self.__dict__["_transport"] = transport

    def close(self):
        logger.debug(
            "Closing connection with %s",
            self._transport.get_extra_info("peername"),
        )
        self._transport.close()

    def __getattr__(self, name):
        return getattr(self._transport, name)

    def __setattr__(self, name, value):
        setattr(self._transport, name, value)


# A single line from the game should never get anywhere near this; it only
# guards against a runaway sender filling memory with an unterminated line.
MAX_BUFFERED_BYTES = 1024 * 1024


class GameClientProtocol(asyncio.Protocol):
    def __init__(self, message_queue):
        self.message_queue = message_queue
        self.transport: None | PySAICTransportProxy = None
        self.logger = logger.getChild("game")
        # TCP is a byte stream: a line can arrive split across several
        # data_received calls, so keep the unfinished tail until its "\n".
        self._buffer = b""

    @inject.autoparams()
    def connection_made(
        self, transport: asyncio.BaseTransport, incoming_queue: IncomingQueue
    ):
        self.transport = PySAICTransportProxy(transport)
        incoming_queue.create_app_event(
            AppEventEnum.GAME_TRANSPORT_CREATED, self.transport
        )
        self.logger.debug(
            "Game connection made from %s",
            self.transport.get_extra_info("peername"),
        )

    def data_received(self, data):
        self.logger.debug("Game data received: %r", data)
        self._buffer += data
        *lines, self._buffer = self._buffer.split(b"\n")
        if len(self._buffer) > MAX_BUFFERED_BYTES:
            self.logger.warning(
                "Dropping %d bytes from game without a line end",
                len(self._buffer),
            )
            self._buffer = b""

        for raw_line in lines:
            line = self._decode(raw_line).strip()
            if not line:
                continue
            self.message_queue.put_nowait(line)

    def _decode(self, raw_line: bytes) -> str:
        # The game's strings are not guaranteed to be UTF-8 (Russian
        # localisation uses cp1251); one bad byte must not kill the socket.
        try:
            return raw_line.decode("utf-8")
        except UnicodeDecodeError:
            try:
                return raw_line.decode("cp1251")
            except UnicodeDecodeError:
                return raw_line.decode("utf-8", errors="replace")

    @inject.autoparams()
    def connection_lost(self, exc, incoming_queue: IncomingQueue):
        self.logger.debug("Game connection lost")
        # tell which connection died, so a newer one isn't dropped with it
        incoming_queue.create_app_event(
            AppEventEnum.GAME_TRANSPORT_DELETED, self.transport
        )
        self.transport = None
        self._buffer = b""
