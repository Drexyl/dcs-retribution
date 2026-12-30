import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from threading import Thread
from typing import Optional

import uvicorn
from uvicorn import Config

from game.server import EventStream, GameContext
from game.server.app import app
from game.server.auth import AuthContext
from game.server.listener import LOOPBACK_HOSTS, ListenerGuard, ListenerKind
from game.server.network import NetworkManager
from game.server.settings import ServerSettings
from game.server.storage import default_data_dir
from game.server.tls import CertificateManager
from game.sim import GameUpdateEvents

# Upper bound (seconds) on uvicorn's graceful shutdown; without it, it can wait
# forever for the long-lived /eventstream websocket task to drain on exit.
GRACEFUL_SHUTDOWN_TIMEOUT_SECONDS = 3


class Server(uvicorn.Server):
    """The private localhost server behind the Qt window, and optional web access."""

    def __init__(self, port: Optional[int], data_dir: Path | None = None) -> None:
        settings = ServerSettings.get(port)
        host = settings.server_bind_address
        if host not in LOOPBACK_HOSTS:
            # This connection has no encryption or address checks. Other machines use
            # the listener that NetworkManager runs instead.
            logging.warning(
                "Ignoring SERVER_BIND_ADDRESS=%s. Turn on web access in the app "
                "instead.",
                host,
            )
            settings.server_bind_address = "::1"
        data_dir = data_dir or default_data_dir()
        AuthContext.set(AuthContext(data_dir))
        self.network = NetworkManager(
            data_dir,
            app,
            AuthContext.get().accounts,
            CertificateManager(data_dir),
            settings.server_port,
        )
        NetworkManager.set(self.network)
        super().__init__(
            Config(
                app=ListenerGuard(app, ListenerKind.DESKTOP),
                host=settings.server_bind_address,
                port=settings.server_port,
                # Configured explicitly with default_logging.yaml or logging.yaml.
                log_config=None,
                proxy_headers=False,
                timeout_graceful_shutdown=GRACEFUL_SHUTDOWN_TIMEOUT_SECONDS,
            )
        )

    @contextmanager
    def run_in_thread(self) -> Iterator[None]:
        # This relies on undocumented behavior, but it is what the developer recommends:
        # https://github.com/encode/uvicorn/issues/742
        thread = Thread(target=self.run)
        thread.start()
        try:
            while not self.started:
                time.sleep(1e-3)
            self.network.start()
            yield
        finally:
            self.should_exit = True
            GameContext.close_dispatcher()
            EventStream.put_nowait(GameUpdateEvents().shut_down())
            self.network.stop()
            thread.join(timeout=GRACEFUL_SHUTDOWN_TIMEOUT_SECONDS + 2)
            if thread.is_alive():
                # Graceful shutdown stalled anyway; force uvicorn to stop waiting
                # so the process can exit instead of hanging on join() forever.
                self.force_exit = True
                thread.join(timeout=GRACEFUL_SHUTDOWN_TIMEOUT_SECONDS)
