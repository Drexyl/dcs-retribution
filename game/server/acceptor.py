"""Accepts connections from other machines without letting a stranger use them all up.

asyncio's own server isn't enough here. On Windows it stops listening for good when a
client disconnects at the wrong moment, as port scanners do, and neither it nor uvicorn
limits how many connections one address holds or how long they sit idle.
"""

from __future__ import annotations

import asyncio
import logging
import socket
import time
from collections.abc import Callable
from dataclasses import dataclass
from ssl import SSLContext
from typing import Any

import uvicorn
from uvicorn.protocols.http.h11_impl import H11Protocol

from .auth.ratelimit import address_key

MAX_CONNECTIONS = 500
#: Room for several browsers behind one router, each with a handful of connections.
MAX_CONNECTIONS_PER_ADDRESS = 60
#: How long a client may take to finish the TLS handshake, or to send a request.
REQUEST_TIMEOUT_SECONDS = 10.0
#: How long a client may go without taking any of a response that is ready for it.
#: Windows itself holds about 2 MB, so progress only shows that often.
DOWNLOAD_STALL_SECONDS = 120.0
WRITE_BUFFER_BYTES = 64 * 1024
SWEEP_SECONDS = 2.0


@dataclass(eq=False)
class _Connection:
    address: str
    socket: socket.socket
    transport: asyncio.BaseTransport | None = None
    protocol: Any = None
    #: The request last seen, and since when the client has kept us waiting after it.
    cycle: Any = None
    waiting_since: float | None = None
    #: How much of its responses the client hasn't taken, and since when that hasn't
    #: changed. The size alone isn't enough, as a buffer can refill to the same size.
    unsent: tuple[int, int] = (0, 0)
    unsent_since: float = 0.0

    @property
    def closed(self) -> bool:
        # Not the transport's own answer: an encrypted one doesn't say when the client
        # hangs up. The transport closes the socket in either case.
        return self.socket.fileno() == -1

    def is_stalled(self, now: float) -> bool:
        if not isinstance(self.transport, asyncio.Transport):
            # Still in the TLS handshake, which has its own time limit.
            return False
        current: Any = self.transport.get_protocol()
        if current is not self.protocol:
            # Now a websocket, which checks for itself that the client is there.
            return False
        unsent = (self.transport.get_write_buffer_size(), self.protocol.refills)
        if unsent != self.unsent:
            self.unsent = unsent
            self.unsent_since = now
        if unsent[0]:
            # Slow downloads are fine as long as they move.
            self.waiting_since = None
            return now - self.unsent_since > DOWNLOAD_STALL_SECONDS

        cycle = self.protocol.cycle
        waiting = cycle is None or cycle.response_complete or cycle.more_body
        if not waiting:
            self.waiting_since = None
        elif self.waiting_since is None or cycle is not self.cycle:
            self.waiting_since = now
        self.cycle = cycle
        return (
            self.waiting_since is not None
            and now - self.waiting_since > REQUEST_TIMEOUT_SECONDS
        )


class _Protocol(H11Protocol):
    #: How often the client has taken enough of a response for more to be sent.
    refills = 0

    def resume_writing(self) -> None:
        self.refills += 1
        super().resume_writing()


class Acceptor:
    """Stands in for asyncio.Server inside uvicorn."""

    def __init__(
        self,
        sockets: list[socket.socket],
        make_protocol: Callable[[], asyncio.Protocol],
        context: SSLContext | None,
    ) -> None:
        self._make_protocol = make_protocol
        self._context = context
        self._connections: set[_Connection] = set()
        self._handshakes: set[asyncio.Task[None]] = set()
        self._tasks = [asyncio.create_task(self._accept(s)) for s in sockets]
        self._tasks.append(asyncio.create_task(self._sweep()))

    def close(self) -> None:
        for task in [*self._tasks, *self._handshakes]:
            task.cancel()

    async def wait_closed(self) -> None:
        await asyncio.gather(*self._tasks, *self._handshakes, return_exceptions=True)

    async def _accept(self, listener: socket.socket) -> None:
        loop = asyncio.get_running_loop()
        while True:
            try:
                sock, address = await loop.sock_accept(listener)
            except OSError:
                # The client gave up before we answered. The pause keeps a lasting
                # problem, such as running out of memory, from using a whole core.
                await asyncio.sleep(0.01)
                continue
            connection = self._admit(sock, address[0])
            if connection is None:
                sock.close()
                continue
            task = asyncio.create_task(self._serve(sock, connection))
            self._handshakes.add(task)
            task.add_done_callback(self._handshakes.discard)

    def _admit(self, sock: socket.socket, address: str) -> _Connection | None:
        self._connections = {c for c in self._connections if not c.closed}
        key = address_key(address)
        held = sum(1 for c in self._connections if c.address == key)
        if (
            held >= MAX_CONNECTIONS_PER_ADDRESS
            or len(self._connections) >= MAX_CONNECTIONS
        ):
            return None
        connection = _Connection(key, sock)
        self._connections.add(connection)
        return connection

    async def _serve(self, sock: socket.socket, connection: _Connection) -> None:
        loop = asyncio.get_running_loop()
        try:
            transport, protocol = await loop.connect_accepted_socket(
                self._make_protocol,
                sock,
                ssl=self._context,
                ssl_handshake_timeout=(
                    None if self._context is None else REQUEST_TIMEOUT_SECONDS
                ),
            )
        except (OSError, asyncio.TimeoutError):
            self._connections.discard(connection)
            sock.close()
        except BaseException:
            self._connections.discard(connection)
            sock.close()
            raise
        else:
            if isinstance(transport, asyncio.Transport):
                # Encrypted connections otherwise hold so much that progress on a slow
                # one is rarely seen.
                transport.set_write_buffer_limits(WRITE_BUFFER_BYTES)
            connection.protocol = protocol
            connection.transport = transport

    async def _sweep(self) -> None:
        while True:
            await asyncio.sleep(SWEEP_SECONDS)
            now = time.monotonic()
            for connection in list(self._connections):
                try:
                    if not connection.closed and connection.is_stalled(now):
                        assert isinstance(connection.transport, asyncio.Transport)
                        connection.transport.abort()
                except Exception:
                    logging.exception("Could not check a web connection")


def _log_unexpected(loop: asyncio.AbstractEventLoop, context: dict[str, Any]) -> None:
    """Leaves out broken connections, or strangers could fill the log with them."""
    if not isinstance(context.get("exception"), OSError):
        loop.default_exception_handler(context)


class RemoteUvicorn(uvicorn.Server):
    async def startup(self, sockets: list[socket.socket] | None = None) -> None:
        assert sockets is not None
        asyncio.get_running_loop().set_exception_handler(_log_unexpected)
        await self.lifespan.startup()
        if self.lifespan.should_exit:
            self.should_exit = True
            return

        def make_protocol() -> asyncio.Protocol:
            return _Protocol(
                config=self.config,
                server_state=self.server_state,
                app_state=self.lifespan.state,
            )

        acceptor: Any = Acceptor(sockets, make_protocol, self.config.ssl)
        self.servers = [acceptor]
        self.started = True
