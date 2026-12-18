import asyncio
import concurrent.futures
import logging
import socket
import ssl
from asyncio import AbstractEventLoop
from itertools import cycle
from typing import Optional, Sequence, Tuple, Union, cast

import inject
from asyncirc.protocol import IrcProtocol, SASLMechanism
from asyncirc.server import BaseServer, ConnectedServer, Server
from asyncirc.util.backoff import AsyncDelayer
from irclib.parser import Message

from pysaic.entities import IncomingEvent, IncomingQueue
from pysaic.enums import AppEventEnum, InformationType
from pysaic.log.utils import mask_secrets

SEND_TYPE = Union[str, bytes]

# Python's default cipher list plus RSA+AESGCM (AES256-GCM-SHA384,
# AES128-GCM-SHA256). Some IRC servers, e.g. irc.slashnet.org, offer only
# those, and Python's default leaves them out, so the handshake failed with
# SSLV3_ALERT_HANDSHAKE_FAILURE. Forward-secret ciphers stay preferred;
# TLS 1.2 minimum and certificate checks are unchanged.
IRC_TLS_CIPHERS = (
    "@SECLEVEL=2:ECDH+AESGCM:ECDH+CHACHA20:ECDH+AES:DHE+AES:RSA+AESGCM"
    ":!aNULL:!eNULL:!aDSS:!SHA1:!AESCCM"
)


def create_irc_ssl_context() -> ssl.SSLContext:
    ssl_context = ssl.create_default_context()
    ssl_context.minimum_version = ssl.TLSVersion.TLSv1_2
    ssl_context.set_ciphers(IRC_TLS_CIPHERS)
    return ssl_context


logger = logging.getLogger(__name__)


async def _internal_ping(conn: "PySaicIrcProtocol", message: Message) -> None:
    # difference between asyncirc and pysaic this uses await to send PONG
    await conn.async_send(f"PONG {message.parameters}")


class PySaicIrcProtocol(IrcProtocol):
    # this is to avoid issues with the `with` statements
    __enter__ = None
    __exit__ = None
    __aenter__ = None
    __aexit__ = None

    def __init__(
        self,
        servers: Sequence[Server],
        nick: str,
        user: Optional[str] = None,
        realname: Optional[str] = None,
        certpath: Optional[str] = None,
        sasl_auth: Optional[Tuple[str, str]] = None,
        sasl_mech: Optional[SASLMechanism] = None,
        logger: Optional[logging.Logger] = None,
        loop: Optional[AbstractEventLoop] = None,
    ) -> None:
        super().__init__(
            servers=servers,
            nick=nick,
            user=user,
            realname=realname,
            certpath=certpath,
            sasl_auth=sasl_auth,
            sasl_mech=sasl_mech,
            logger=logger,
            loop=loop,
        )

        # to not copy whole __init__ method from IrcProtocol and change it:
        # swap the library's PING handler for one that awaits the send.
        # (The PONG handler must stay: it measures lag, which the library's
        # pinger uses to detect a dead connection and reconnect.)
        for hook, (cmd, _handler) in self.handlers.items():
            if cmd == "PING":
                # noinspection PyTypeChecker
                self.handlers[hook] = (
                    cmd,
                    _internal_ping,
                )

    @inject.autoparams()
    async def connect(self, incoming_queue: IncomingQueue) -> None:
        delay_in_sec = 10
        delay_in_sec_on_failure = 300
        delayer = AsyncDelayer(delay_in_sec)
        for server in cycle(self.servers):
            async with delayer:
                server_address = f"{server.host}:{server.port}"
                self.logger.info("Attempting to connect to %s", server_address)
                incoming_queue.put_nowait(
                    IncomingEvent.create_information_event(
                        f"Trying to connect to the server {server_address}.",
                        type=InformationType.debug,
                    )
                )
                if await self._connect(server):
                    incoming_queue.put_nowait(
                        IncomingEvent.create_information_event(
                            f"Connected to the server {server_address}, waiting for response...",
                            type=InformationType.debug,
                        )
                    )
                    self.logger.info(
                        "Connected successfully to %s", server_address
                    )
                    break
                else:
                    incoming_queue.put_nowait(
                        IncomingEvent.create_warning_event(
                            f"Failed to connect to server. Retrying in {delay_in_sec_on_failure} seconds."
                        )
                    )
                    self.logger.warning(
                        "Failed to connect to %s, retrying in %d seconds",
                        server_address,
                        delay_in_sec_on_failure,
                    )
                    await asyncio.sleep(delay_in_sec_on_failure)

    @inject.autoparams()
    def connection_lost(
        self, exc: Optional[Exception], incoming_queue: IncomingQueue
    ) -> None:
        self.logger.warning("Connection lost")
        incoming_queue.put_nowait(
            IncomingEvent.create_app_event(
                AppEventEnum.CONNECTION_TO_SERVER_ISSUE,
                "Connection lost with the server.",
            )
        )
        super().connection_lost(exc)

    @inject.autoparams()
    async def _connect(
        self, server: BaseServer, incoming_queue: IncomingQueue
    ) -> bool:
        self._connected_future = self.loop.create_future()
        self.quit_future = self.loop.create_future()
        self._server = ConnectedServer(server)
        if self.logger:
            connection = self.server.connection
            if self.connected:
                incoming_queue.put_nowait(
                    IncomingEvent.create_information_event(
                        f"Reconnecting to {connection.host}:{connection.port}.",
                        type=InformationType.debug,
                    )
                )
                self.logger.info(
                    "Reconnecting to %s:%s", connection.host, connection.port
                )
            else:
                incoming_queue.put_nowait(
                    IncomingEvent.create_information_event(
                        f"Connecting to {connection.host}:{connection.port}.",
                        type=InformationType.debug,
                    )
                )
                self.logger.info(
                    "Connecting to %s:%s", connection.host, connection.port
                )

        fut = self._server.connection.do_connect(self)
        try:
            await asyncio.wait_for(fut, 60)
        except asyncio.TimeoutError:
            if self.logger:
                self.logger.exception(
                    "Connection timeout occurred while connecting to %s:%s",
                    self.server.connection.host,
                    self.server.connection.port,
                )
            incoming_queue.put_nowait(
                IncomingEvent.create_app_event(
                    AppEventEnum.CONNECTION_TO_SERVER_ISSUE,
                    "Connection timeout.",
                )
            )

            return False
        except ssl.SSLError as error:
            # Must come before ConnectionError: a failed certificate check or
            # TLS handshake is an SSLError (an OSError), which the plain
            # ConnectionError branch would not catch.
            if self.logger:
                self.logger.exception(
                    "Secure (SSL) connection to %s:%s failed (%s)",
                    self.server.connection.host,
                    self.server.connection.port,
                    error,
                )
            incoming_queue.put_nowait(
                IncomingEvent.create_app_event(
                    AppEventEnum.CONNECTION_TO_SERVER_ISSUE,
                    "Secure (SSL) connection failed. Check that the server "
                    "supports SSL on this port and that host is its real name.",
                )
            )

            return False
        except (ConnectionError, socket.gaierror) as error:
            if self.logger:
                self.logger.exception(
                    "Error occurred while connecting to %s:%s (%s)",
                    self.server.connection.host,
                    self.server.connection.port,
                    error,
                )
            incoming_queue.put_nowait(
                IncomingEvent.create_app_event(
                    AppEventEnum.CONNECTION_TO_SERVER_ISSUE,
                    "Could not connect to server.",
                )
            )

            return False

        if self.logger:
            self.logger.info(
                "Connected to %s:%s (%s)",
                self.server.connection.host,
                self.server.connection.port,
                "SSL" if self.server.connection.is_ssl else "plain",
            )
        return True

    async def _send(self, text: SEND_TYPE) -> None:
        # Same as IrcProtocol._send, but never lets CR/LF/NUL from content
        # inject extra IRC commands and never logs passwords.
        if not self.connected:
            await self._connected_future

        if isinstance(text, (bytes, bytearray, memoryview)):
            text = bytes(text).decode("utf-8", errors="replace")
        text = text.replace("\r", "").replace("\n", "").replace("\0", "")

        if self.logger:
            self.logger.info(">> %s", mask_secrets(text))

        if self._transport is None:
            msg = "Can't send to missing transport"
            raise ValueError(msg)

        self._transport.write(text.encode("utf-8") + b"\r\n")

    def send(self, text: SEND_TYPE) -> concurrent.futures.Future:
        """Send a raw line to the server"""
        return asyncio.run_coroutine_threadsafe(self._send(text), self.loop)

    async def async_send(self, text: SEND_TYPE) -> asyncio.Future:
        return asyncio.wrap_future(self.send(text), loop=self.loop)

    def connection_made(self, transport: "asyncio.BaseTransport") -> None:
        """Called by the event loop when the connection has been established"""
        if not self.server:
            msg = "Server not set during connection_made()"
            raise ValueError(msg)

        self._transport = cast(asyncio.Transport, transport)
        self._connected = True
        self._connected_future.set_result(None)
        self.send("CAP LS 302")
        if self.server.password:
            self.send(f"PASS {self.server.password}")

        self.send(f"NICK {self.nick}")
        self.send(f"USER {self.user} 0 * :{self.realname}")
