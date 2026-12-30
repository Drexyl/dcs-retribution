from __future__ import annotations

import logging

from PySide6.QtCore import QUrl
from PySide6.QtWebEngineCore import QWebEnginePage
from PySide6.QtWebEngineWidgets import QWebEngineView

from game.server.auth import AuthContext
from game.server.settings import ServerSettings
from qt_ui.liberation_install import server_port
from qt_ui.models import GameModel


class LoggingWebPage(QWebEnginePage):
    def javaScriptConsoleMessage(
        self,
        level: QWebEnginePage.JavaScriptConsoleMessageLevel,
        message: str,
        line_number: int,
        source: str,
    ) -> None:
        if level == QWebEnginePage.JavaScriptConsoleMessageLevel.ErrorMessageLevel:
            logging.error(message)
        elif level == QWebEnginePage.JavaScriptConsoleMessageLevel.WarningMessageLevel:
            logging.warning(message)
        else:
            logging.info(message)


class QLiberationMap(QWebEngineView):
    def __init__(self, game_model: GameModel, dev: bool, parent) -> None:
        super().__init__(parent)
        self.game_model = game_model
        self.setMinimumSize(800, 600)

        self.page = LoggingWebPage(self)

        # Signs this window in as the admin. The token works once and only on this PC.
        # It's in the fragment because browsers never send that to a server, so it
        # can't end up in a log.
        token = AuthContext.get().sessions.issue_desktop_token()
        if dev:
            url = QUrl("http://localhost:3000/")
        else:
            server_settings = ServerSettings.get(server_port())
            url = QUrl()
            url.setScheme("http")
            url.setHost(server_settings.server_bind_address)
            url.setPort(server_settings.server_port)
            url.setPath("/")
        url.setFragment(f"desktop={token}")
        self.page.load(url)
        self.setPage(self.page)
