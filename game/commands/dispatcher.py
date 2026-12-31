"""Runs commands from other threads one at a time on the thread that owns the game."""

from __future__ import annotations

import logging
from collections.abc import Callable
from concurrent.futures import CancelledError, Future, TimeoutError as FutureTimeout
from contextlib import AbstractContextManager
from threading import Lock
from typing import Any, Protocol, TYPE_CHECKING, TypeVar

from game.viewer import Viewer
from .command import Command, CommandContext
from .errors import BusyError, NotFoundError, StaleRevisionError
from .revisions import REVISIONS

if TYPE_CHECKING:
    from datetime import datetime

    from game import Game
    from game.sim import GameUpdateEvents

C = TypeVar("C", bound=Command)
T = TypeVar("T")

#: Long enough to sit out an ordinary pause, short of a browser giving up.
DEFAULT_TIMEOUT_SECONDS = 20.0


class GameOwner(Protocol):
    """What the dispatcher needs from the application that owns the game."""

    def post(self, work: Callable[[], None]) -> None:
        """Queues work on the owning thread and returns immediately."""

    def current_game(self) -> Game | None: ...

    def current_time(self) -> datetime: ...

    def locked(self) -> str | None:
        """Why the campaign can't be changed at the moment, or None if it can."""

    def paused(self) -> AbstractContextManager[None]: ...

    def publish(self, events: GameUpdateEvents) -> None: ...

    def command_applied(self, command: Command) -> None:
        """Refreshes any views of what the command changed."""


class CommandDispatcher:
    def __init__(
        self, owner: GameOwner, timeout: float = DEFAULT_TIMEOUT_SECONDS
    ) -> None:
        self._owner = owner
        self._timeout = timeout
        self._lock = Lock()
        self._waiting: set[Future[Any]] = set()
        self._closed = False

    def close(self) -> None:
        """Refuses waiting and later commands, because the owning thread has stopped."""
        with self._lock:
            self._closed = True
            waiting = list(self._waiting)
        for future in waiting:
            future.cancel()

    def locked(self) -> str | None:
        return self._owner.locked()

    def current_time(self) -> datetime | None:
        """The time in the simulation, or None while a campaign is being replaced."""
        try:
            return self._owner.current_time()
        except RuntimeError:
            return None

    def execute(
        self,
        build: Callable[[Game], C],
        viewer: Viewer,
        expected_revision: str | None,
    ) -> tuple[C, str]:
        """Runs a command on the owning thread, returning it and its description.

        `build` looks its targets up in the game it is given, since another game may
        have been loaded while the command was waiting.
        """
        return self.call(lambda: self._run(build, viewer, expected_revision))

    def call(self, function: Callable[[], T]) -> T:
        """Runs something else on the owning thread, such as opening a campaign.

        Unlike `execute`, this doesn't check whether the campaign may be changed. Must
        not be called from the owning thread, which would wait for itself.
        """
        future: Future[T] = Future()

        def work() -> None:
            if not future.set_running_or_notify_cancel():
                return
            try:
                future.set_result(function())
            except Exception as ex:
                future.set_exception(ex)

        with self._lock:
            if self._closed:
                raise BusyError("The app is closing. Nothing was changed.")
            self._waiting.add(future)
        try:
            self._owner.post(work)
            return future.result(self._timeout)
        except CancelledError:
            raise BusyError("The app is closing. Nothing was changed.")
        except FutureTimeout:
            if future.cancel():
                raise BusyError("The game is busy. Nothing was changed; try again.")
            # It started just as we gave up, so it will finish: report what happens.
            return future.result()
        finally:
            with self._lock:
                self._waiting.discard(future)

    def _run(
        self,
        build: Callable[[Game], C],
        viewer: Viewer,
        expected_revision: str | None,
    ) -> tuple[C, str]:
        game = self._owner.current_game()
        if game is None:
            raise NotFoundError("No campaign is loaded.")
        if (reason := self._owner.locked()) is not None:
            raise BusyError(reason)
        command = build(game)
        if command.target_id is not None and expected_revision != REVISIONS.of(
            command.target_id
        ):
            raise StaleRevisionError(
                "Someone else changed this first. Check the update, then try again."
            )
        description = command.describe()
        with self._owner.paused():
            context = CommandContext(game, viewer, self._owner.current_time())
            command.run(context)
            self._owner.publish(context.events)
        try:
            self._owner.command_applied(command)
        except Exception:
            # The change is made and announced. A view that failed to refresh must not
            # tell the user otherwise.
            logging.exception("Could not refresh the window after: %s", description)
        return command, description
