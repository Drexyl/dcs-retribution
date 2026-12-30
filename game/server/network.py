"""Makes the web interface available to other machines, if the admin wants that.

The Qt window's own localhost connection is separate and is never affected.
"""

from __future__ import annotations

import logging
import socket
import time
from dataclasses import asdict, dataclass
from enum import Enum
from pathlib import Path
from ssl import SSLContext
from threading import Lock, Thread
from typing import Any

import uvicorn
from starlette.types import ASGIApp

from .acceptor import RemoteUvicorn
from .auth.accounts import AccountStore, MIN_INTERNET_PASSWORD_LENGTH
from .listener import ListenerGuard, ListenerKind
from .storage import read_json, write_json
from .tls import CertificateError, CertificateManager
from .tls.certificates import normalize_domain

DEFAULT_LAN_PORT = 16881
DEFAULT_INTERNET_PORT = 8443
START_TIMEOUT_SECONDS = 10
STOP_TIMEOUT_SECONDS = 3


class NetworkError(ValueError):
    """A reason the network mode can't be used, worded for the user."""


class NetworkMode(Enum):
    LOCAL = "local"
    LAN = "lan"
    INTERNET = "internet"


@dataclass(frozen=True)
class NetworkConfig:
    mode: NetworkMode = NetworkMode.LOCAL
    lan_port: int = DEFAULT_LAN_PORT
    internet_port: int = DEFAULT_INTERNET_PORT
    domain: str | None = None

    @staticmethod
    def from_json(data: dict[str, Any]) -> NetworkConfig:
        try:
            return NetworkConfig(
                NetworkMode(data.get("mode", NetworkMode.LOCAL.value)),
                int(data.get("lan_port", DEFAULT_LAN_PORT)),
                int(data.get("internet_port", DEFAULT_INTERNET_PORT)),
                data.get("domain"),
            )
        except (TypeError, ValueError):
            logging.exception("Ignoring damaged network settings")
            return NetworkConfig()


class _Config(uvicorn.Config):
    """A uvicorn configuration using a TLS context we can update while it runs."""

    def __init__(self, app: ASGIApp, context: SSLContext | None) -> None:
        super().__init__(
            app,
            log_config=None,
            # The client's address decides what it may do, so don't let it lie.
            proxy_headers=False,
            server_header=False,
            timeout_graceful_shutdown=STOP_TIMEOUT_SECONDS,
        )
        self._context = context

    def load(self) -> None:
        super().load()
        self.ssl = self._context


def _bind(port: int) -> list[socket.socket]:
    """Listens on every IPv4 and, where available, IPv6 address."""
    sockets = []
    try:
        for family, address in (
            (socket.AF_INET, "0.0.0.0"),
            (socket.AF_INET6, "::"),
        ):
            sock = None
            try:
                sock = socket.socket(family, socket.SOCK_STREAM)
                if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                    # Windows otherwise lets another program share the port.
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                else:
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                if family == socket.AF_INET6:
                    sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
                sock.bind((address, port))
                sock.listen(128)
                sock.setblocking(False)
                sockets.append(sock)
            except OSError:
                if sock is not None:
                    sock.close()
                if family == socket.AF_INET:
                    raise
                logging.info("IPv6 is unavailable; serving IPv4 only")
    except OSError as ex:
        raise NetworkError(
            f"Port {port} can't be used. Another program may be using it."
        ) from ex
    return sockets


class _RemoteServer:
    def __init__(self, app: ASGIApp, port: int, context: SSLContext | None) -> None:
        sockets = _bind(port)
        self._server = RemoteUvicorn(_Config(app, context))
        self._thread = Thread(
            target=self._server.run, args=(sockets,), name="web-access", daemon=True
        )
        self._thread.start()
        deadline = time.monotonic() + START_TIMEOUT_SECONDS
        while not self._server.started:
            if not self._thread.is_alive() or time.monotonic() > deadline:
                self.stop()
                for sock in sockets:
                    sock.close()
                raise NetworkError("The web server failed to start. See the log.")
            time.sleep(0.01)

    def stop(self) -> None:
        self._server.should_exit = True
        self._thread.join(STOP_TIMEOUT_SECONDS + 2)
        if self._thread.is_alive():
            self._server.force_exit = True
            self._thread.join(STOP_TIMEOUT_SECONDS)


class NetworkManager:
    def __init__(
        self,
        data_dir: Path,
        app: ASGIApp,
        accounts: AccountStore,
        certificates: CertificateManager,
        desktop_port: int,
    ) -> None:
        self._path = data_dir / "network.json"
        self._app = app
        self._accounts = accounts
        self.certificates = certificates
        self._desktop_port = desktop_port
        self._lock = Lock()
        self._server: _RemoteServer | None = None
        self._worker: Thread | None = None
        self.config = NetworkConfig.from_json(read_json(self._path))
        certificates.live_domain = self._live_domain
        #: The mode in force, which differs from the configured one after a failure.
        self.active = NetworkMode.LOCAL
        self.error: str | None = None

    _current: NetworkManager | None = None

    @classmethod
    def get(cls) -> NetworkManager:
        if NetworkManager._current is None:
            raise RuntimeError("The network manager hasn't been set up")
        return NetworkManager._current

    @classmethod
    def set(cls, manager: NetworkManager | None) -> None:
        NetworkManager._current = manager

    def _live_domain(self) -> str | None:
        """The domain a certificate must keep serving, if access depends on one."""
        if self.config.mode is NetworkMode.INTERNET:
            return self.config.domain
        return None

    @property
    def changing(self) -> bool:
        return self._worker is not None and self._worker.is_alive()

    def check(self, config: NetworkConfig) -> None:
        """Raises NetworkError if the configuration isn't safe or possible."""
        if config.mode is NetworkMode.LOCAL:
            return
        port = (
            config.lan_port if config.mode is NetworkMode.LAN else config.internet_port
        )
        if not 1 <= port <= 65535:
            raise NetworkError("Ports run from 1 to 65535.")
        if port == self._desktop_port:
            raise NetworkError(f"Port {port} is already used by the app itself.")
        if config.mode is NetworkMode.LAN:
            return

        if config.domain is None:
            raise NetworkError("Enter your domain name first.")
        info = self.certificates.store.info()
        if info is None:
            raise NetworkError("Internet access needs an HTTPS certificate first.")
        if info.expired:
            raise NetworkError("The HTTPS certificate has expired.")
        if not info.covers(config.domain):
            raise NetworkError(f"The HTTPS certificate isn't for {config.domain}.")
        weak = self._accounts.accounts_too_weak_for_internet()
        if weak:
            names = ", ".join(a.value for a in weak)
            raise NetworkError(
                f"These accounts need passwords of at least "
                f"{MIN_INTERNET_PASSWORD_LENGTH} characters first: {names}."
            )

    def configure(self, config: NetworkConfig) -> None:
        """Checks and saves the configuration, then applies it in the background.

        In the background because the request may have come in through the very server
        that is about to stop.
        """
        if config.domain is not None:
            try:
                domain = normalize_domain(config.domain)
            except CertificateError as ex:
                raise NetworkError(str(ex)) from ex
            config = NetworkConfig(
                config.mode, config.lan_port, config.internet_port, domain
            )
        with self._lock:
            if self.changing:
                raise NetworkError("The last change is still being applied.")
            self.check(config)
            write_json(self._path, {**asdict(config), "mode": config.mode.value})
            self.config = config
            self._start_applying()

    def start(self) -> None:
        """Applies the saved configuration when the app launches."""
        self.certificates.start_renewals()
        with self._lock:
            self._start_applying()

    def _start_applying(self) -> None:
        self._worker = Thread(target=self._apply, name="network-change", daemon=True)
        self._worker.start()

    def wait(self, timeout: float | None = None) -> None:
        if self._worker is not None:
            self._worker.join(timeout)

    def _stop_server(self) -> None:
        if self._server is None:
            return
        self._server.stop()
        self._server = None
        self.active = NetworkMode.LOCAL

    def _apply(self) -> None:
        config = self.config
        self.error = None
        try:
            self._stop_server()
            if config.mode is NetworkMode.LOCAL:
                return
            # Checked again because this also runs at launch, when a certificate may
            # have expired since last time.
            self.check(config)
            if config.mode is NetworkMode.LAN:
                app = ListenerGuard(self._app, ListenerKind.LAN)
                self._server = _RemoteServer(app, config.lan_port, None)
            else:
                context = self.certificates.store.open_context()
                app = ListenerGuard(
                    self._app, ListenerKind.INTERNET, lambda: config.domain
                )
                self._server = _RemoteServer(app, config.internet_port, context)
            self.active = config.mode
            logging.info("Web access is now %s", config.mode.value)
        except NetworkError as ex:
            self.error = str(ex)
            logging.error("Web access could not start: %s", ex)
        except Exception:
            self.error = "Web access could not start. See the log for details."
            logging.exception("Web access could not start")

    def stop(self) -> None:
        self.certificates.stop_renewals()
        self.wait(START_TIMEOUT_SECONDS)
        self._stop_server()

    def urls(self) -> list[str]:
        if self.active is NetworkMode.INTERNET:
            return [f"https://{self.config.domain}:{self.config.internet_port}/"]
        if self.active is NetworkMode.LAN:
            try:
                addresses = socket.gethostbyname_ex(socket.gethostname())[2]
            except OSError:
                addresses = []
            return [f"http://{a}:{self.config.lan_port}/" for a in addresses]
        return [f"http://localhost:{self._desktop_port}/"]
