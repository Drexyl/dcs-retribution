"""Lets the web server change the game safely, on Qt's main thread."""

from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import datetime

from PySide6.QtCore import QObject, Qt, Signal

from game import Game
from game.commands.command import Command
from game.commands.planning import AtoCommand, PackageCommand
from game.server import EventStream
from game.sim import GameUpdateEvents
from qt_ui.models import GameModel


class QtGameOwner(QObject):
    """Implements game.commands.dispatcher.GameOwner. Create it on the main thread."""

    _posted = Signal(object)

    def __init__(self, game_model: GameModel, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._game_model = game_model
        # Queued, so work always waits for the main thread's event loop.
        self._posted.connect(self._run, Qt.ConnectionType.QueuedConnection)

    def _run(self, work: Callable[[], None]) -> None:
        work()

    def post(self, work: Callable[[], None]) -> None:
        self._posted.emit(work)

    def current_game(self) -> Game | None:
        return self._game_model.game

    def current_time(self) -> datetime:
        return self._game_model.sim_controller.current_time_in_sim

    def locked(self) -> str | None:
        if self._game_model.mission_in_progress:
            return "The mission is being flown, so the plan can't be changed now."
        return None

    def paused(self) -> AbstractContextManager[None]:
        return self._game_model.sim_controller.paused_sim()

    def publish(self, events: GameUpdateEvents) -> None:
        EventStream.put_nowait(events)

    def command_applied(self, command: Command) -> None:
        if not isinstance(command, PackageCommand) or command.side is None:
            return
        if isinstance(command, AtoCommand):
            self._game_model.ato_model_for(command.side).resync()
            self._game_model.init_comms_registry()
            return
        package_model = self._game_model.ato_model_for(
            command.side
        ).find_matching_package_model(command.package)
        if package_model is not None:
            package_model.refresh()
