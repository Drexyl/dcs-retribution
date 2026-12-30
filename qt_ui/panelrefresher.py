"""Tells web clients when to fetch their packages and status cards again."""

from __future__ import annotations

from PySide6.QtCore import QObject, QTimer
from PySide6.QtWidgets import QApplication

from game.server import EventStream
from game.sim import GameUpdateEvents
from game.theater import Player
from qt_ui.models import AtoModel, GameModel
from qt_ui.windows.GameUpdateSignal import GameUpdateSignal

#: One action often causes a burst of signals. They are announced together.
SETTLE_MS = 100
#: While the simulation runs, the clock and flights change many times a second.
SIMULATION_MS = 1000

BOTH_SIDES = (Player.BLUE, Player.RED)


class PanelRefresher(QObject):
    """Announces changes that Qt code makes without publishing events itself.

    Many dialogs change the campaign directly. Rather than relying on each of them, this
    listens to the signals they already send, and also announces a change whenever the
    focus moves between the app's windows, which covers dialogs that send none.
    """

    def __init__(self, game_model: GameModel, parent: QObject) -> None:
        super().__init__(parent)
        self._game_model = game_model
        # A side isn't told about the other's changes where the signal says whose it was.
        self._ato: set[Player] = set()
        self._status: set[Player] = set()
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._publish)

        signals = GameUpdateSignal.get_instance()
        signals.gameupdated.connect(self.refresh_everything)
        signals.budgetupdated.connect(self.refresh_status)
        signals.ato_changed.connect(self.refresh_everything)
        self._watch(game_model.ato_model, Player.BLUE)
        self._watch(game_model.red_ato_model, Player.RED)
        sim_controller = game_model.sim_controller
        sim_controller.sim_update.connect(self._on_sim_update)
        sim_controller.sim_speed_reset.connect(self.refresh_status)
        application = QApplication.instance()
        if isinstance(application, QApplication):
            application.focusWindowChanged.connect(self.refresh_everything)

    def _watch(self, model: AtoModel, side: Player) -> None:
        def on_changed(*_args: object) -> None:
            self._ato.add(side)
            self._start(SETTLE_MS)

        for signal in (
            model.rowsInserted,
            model.rowsRemoved,
            model.modelReset,
            model.layoutChanged,
            model.client_slots_changed,
            model.package_edited,
        ):
            signal.connect(on_changed)

    def refresh_everything(self, *_args: object) -> None:
        self._ato.update(BOTH_SIDES)
        self.refresh_status()

    def refresh_status(self, *_args: object) -> None:
        self._status.update(BOTH_SIDES)
        self._start(SETTLE_MS)

    def _on_sim_update(self, _events: GameUpdateEvents) -> None:
        self._ato.update(BOTH_SIDES)
        self._status.update(BOTH_SIDES)
        self._start(SIMULATION_MS)

    def _start(self, delay: int) -> None:
        # An earlier deadline is kept, or a steady stream of changes would never end it.
        if not self._timer.isActive() or self._timer.remainingTime() > delay:
            self._timer.start(delay)

    def _publish(self) -> None:
        events = GameUpdateEvents(ato_changed=self._ato, status_changed=self._status)
        self._ato, self._status = set(), set()
        EventStream.put_nowait(events)
