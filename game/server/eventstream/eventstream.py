from __future__ import annotations

import asyncio
from collections import deque
from collections.abc import Iterator
from contextlib import contextmanager
from threading import Lock
from typing import Any

from game.commands.revisions import REVISIONS
from game.sim import GameUpdateEvents

#: A client this far behind is told to reconnect and reload instead of catching up.
MAX_BACKLOG = 2000


class PublishedEvents:
    """One batch of events, with the filtered versions already built for it.

    Viewers on the same side see the same thing, so it only needs building once for
    each. The entries are plain JSON data.
    """

    def __init__(self, events: GameUpdateEvents) -> None:
        self.events = events
        self.payloads: dict[object, Any] = {}


class Subscription:
    """One connection's own queue of events. Create it on the connection's loop."""

    def __init__(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._lock = Lock()
        self._backlog: deque[PublishedEvents] = deque()
        self._ready = asyncio.Event()
        self._closed = False

    def _wake(self) -> None:
        try:
            self._loop.call_soon_threadsafe(self._ready.set)
        except RuntimeError:
            # The server that owned this connection has already stopped.
            pass

    def push(self, published: PublishedEvents) -> None:
        """Adds events. May be called from any thread."""
        with self._lock:
            if self._closed:
                return
            if len(self._backlog) >= MAX_BACKLOG:
                self._backlog.clear()
                self._closed = True
            else:
                self._backlog.append(published)
        self._wake()

    def close(self) -> None:
        with self._lock:
            self._backlog.clear()
            self._closed = True
        self._wake()

    def clear(self) -> None:
        with self._lock:
            self._backlog.clear()

    async def next(self) -> PublishedEvents | None:
        """Waits for the next events. None means the connection should be closed."""
        while True:
            self._ready.clear()
            with self._lock:
                if self._closed:
                    return None
                if self._backlog:
                    return self._backlog.popleft()
            await self._ready.wait()


class EventStream:
    """Delivers campaign changes to every connected client.

    Events published while nobody is connected are dropped, because clients load the
    whole campaign when they connect.
    """

    _lock = Lock()
    _subscriptions: set[Subscription] = set()

    @classmethod
    @contextmanager
    def subscribe(cls) -> Iterator[Subscription]:
        """Must be entered from a coroutine."""
        subscription = Subscription()
        with cls._lock:
            cls._subscriptions.add(subscription)
        try:
            yield subscription
        finally:
            with cls._lock:
                cls._subscriptions.discard(subscription)

    @classmethod
    def _current(cls) -> list[Subscription]:
        with cls._lock:
            return list(cls._subscriptions)

    @classmethod
    def drain(cls) -> None:
        """Forgets undelivered events, which refer to a game being replaced."""
        for subscription in cls._current():
            subscription.clear()

    @classmethod
    def put_nowait(cls, events: GameUpdateEvents) -> None:
        """Publishes events. May be called from any thread."""
        if events.empty:
            return
        # Before delivery, so clients are sent the new revisions.
        REVISIONS.record(events)
        published = PublishedEvents(events)
        for subscription in cls._current():
            if events.shutting_down:
                subscription.close()
            else:
                subscription.push(published)

    @staticmethod
    @contextmanager
    def event_context() -> Iterator[GameUpdateEvents]:
        events = GameUpdateEvents()
        yield events
        EventStream.put_nowait(events)
