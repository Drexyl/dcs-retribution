"""The app's window. Everything in it is the same page that browsers show."""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QCloseEvent, QGuiApplication, QIcon
from PySide6.QtWidgets import QFileDialog, QMainWindow, QMessageBox

from game import APP_NAME, Game, VERSION, persistency
from game.commands.dispatcher import CommandDispatcher
from game.commands.errors import CommandError
from game.server import GameContext
from game.server.dependencies import QtCallbacks, QtContext
from qt_ui import liberation_install
from qt_ui.gameowner import QtCampaignHost
from qt_ui.uiflags import UiFlags
from qt_ui.uncaughtexceptionhandler import UncaughtExceptionHandler
from qt_ui.widgets.map.QLiberationMap import QLiberationMap

SAVE_FILTER = "Campaigns (*.retribution *.liberation)"


class QLiberationWindow(QMainWindow):
    def __init__(self, game: Game | None, ui_flags: UiFlags) -> None:
        super().__init__()
        self._uncaught_exception_handler = UncaughtExceptionHandler(self)

        self.host = QtCampaignHost(liberation_install, self.update_title)
        self.host.show_sim_speed = ui_flags.show_sim_speed_controls
        GameContext.set_host(self.host)
        GameContext.set_dispatcher(CommandDispatcher(self.host))
        QtContext.set_callbacks(
            QtCallbacks(
                pick_folder=self.pick_folder,
                open_elsewhere=self.open_elsewhere,
                save_elsewhere=self.save_elsewhere,
                # Afterwards, so that the page still gets its answer.
                close=lambda: self.host.post(lambda: self.close() and None),
            )
        )

        self.setWindowIcon(QIcon("./resources/icon.png"))
        self.page = QLiberationMap(ui_flags.dev_ui_webserver, self)
        self.page.loadFinished.connect(self.on_page_loaded)
        self.setCentralWidget(self.page)
        self._restore_window_geometry()
        self.update_title()

        if game is not None:
            self.host.use_game(game)
        else:
            self.open_last_save()

    def open_last_save(self) -> None:
        last_save = liberation_install.get_last_save_file()
        if not last_save:
            logging.info("No existing save game")
            return
        logging.info("Loading last saved game: %s", last_save)
        try:
            self.host.open_file(Path(last_save))
        except CommandError as ex:
            self.host.notice = str(ex)

    def update_title(self) -> None:
        parts = [APP_NAME, f"v{VERSION}"]
        game = self.host.game
        if game is not None:
            if game.campaign_name:
                parts.append(game.campaign_name)
            if game.savepath:
                parts.append(Path(game.savepath).stem)
        self.setWindowTitle(" - ".join(parts))

    # What the page can't do by itself. These run on the main thread.

    def pick_folder(self, title: str, current: str) -> str | None:
        return QFileDialog.getExistingDirectory(self, title, current) or None

    def _save_folder(self) -> str:
        game = self.host.game
        if game is not None and game.savepath:
            return game.savepath
        return str(persistency.save_dir())

    def open_elsewhere(self) -> bool:
        path, _ = QFileDialog.getOpenFileName(
            self, "Open a campaign", self._save_folder(), SAVE_FILTER
        )
        if not path:
            return False
        self.host.open_file(Path(path))
        return True

    def save_elsewhere(self) -> bool:
        path, _ = QFileDialog.getSaveFileName(
            self, "Save as", self._save_folder(), "Campaigns (*.retribution)"
        )
        if not path:
            return False
        self.host.save(Path(path))
        return True

    # The window itself.

    def on_page_loaded(self, ok: bool) -> None:
        if ok:
            return
        # Without the page there would be no way to do anything.
        logging.error("The main screen could not be loaded")
        QMessageBox.critical(
            self,
            "The main screen could not be loaded",
            "Another program may be using the app's port, or some of its files are "
            "missing. The log has the details. The port can be changed in "
            f"{liberation_install.PREFERENCES_PATH}.",
        )

    def _qsettings(self) -> QSettings:
        return QSettings("DCS Retribution", "Qt UI")

    def _restore_window_geometry(self) -> None:
        screen = QGuiApplication.primaryScreen().availableSize()
        self.setGeometry(0, 0, screen.width(), screen.height())
        self.setWindowState(Qt.WindowState.WindowMaximized)
        settings = self._qsettings()
        self.restoreGeometry(settings.value("geometry"))

    def _confirm_closing(self) -> bool:
        if self.host.game is None:
            return True
        buttons = QMessageBox.StandardButton
        answer = QMessageBox.question(
            self,
            f"Quit {APP_NAME}?",
            "Would you like to save before quitting?",
            buttons.Yes | buttons.No | buttons.Cancel,
            buttons.Cancel,
        )
        if answer != buttons.Yes:
            return answer == buttons.No
        try:
            if self.host.game.savepath:
                self.host.save()
                return True
            return self.save_elsewhere()
        except CommandError as ex:
            QMessageBox.critical(self, "The campaign wasn't saved", str(ex))
            return False

    def closeEvent(self, event: QCloseEvent) -> None:
        if not self._confirm_closing():
            event.ignore()
            return
        self._qsettings().setValue("geometry", self.saveGeometry())
        self.host.shut_down()
        super().closeEvent(event)
