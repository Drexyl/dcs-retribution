"""Requests, renews and installs certificates in the background."""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path
from threading import Event, Lock, Thread
from typing import Any

from ..storage import read_json, write_json
from .acmeissuer import AcmeIssuer, LETS_ENCRYPT, LETS_ENCRYPT_STAGING
from .certificates import (
    CertificateError,
    CertificateInfo,
    CertificateStore,
    describe_chain,
    normalize_domain,
)

_WRONG_DOMAIN = (
    "That certificate isn't for {}, which is in use. Turn off internet access first."
)
_TEST_WHILE_LIVE = (
    "Turn off internet access before a test run. Browsers would refuse the test "
    "certificate."
)

RENEWAL_CHECK_SECONDS = 12 * 60 * 60


class CertificateManager:
    def __init__(
        self,
        data_dir: Path,
        make_issuer: Callable[[str, Path], AcmeIssuer] = AcmeIssuer,
    ) -> None:
        self._dir = data_dir / "tls"
        self._config_path = self._dir / "config.json"
        self._make_issuer = make_issuer
        self._lock = Lock()
        self._worker: Thread | None = None
        self._stopping = Event()
        self._renewal_thread: Thread | None = None
        self.store = CertificateStore(self._dir / "certificate.pem")
        self.error: str | None = None
        #: The domain in use on the internet right now, which must not lose its cover.
        self.live_domain: Callable[[], str | None] = lambda: None

    @property
    def _config(self) -> dict[str, Any]:
        return read_json(self._config_path)

    @property
    def automatic(self) -> bool:
        """True if the certificate came from Let's Encrypt and renews itself."""
        return self._config.get("automatic") is True

    @property
    def staging(self) -> bool:
        """True if the certificate is only a test one that browsers warn about."""
        return self.automatic and self._config.get("staging") is True

    @property
    def requesting(self) -> bool:
        return self._worker is not None and self._worker.is_alive()

    def issuer(self, staging: bool) -> AcmeIssuer:
        # Each service has its own account.
        name = "staging" if staging else "production"
        return self._make_issuer(
            LETS_ENCRYPT_STAGING if staging else LETS_ENCRYPT,
            self._dir / f"account-{name}.pem",
        )

    def request(self, domain: str, staging: bool, terms_accepted: bool) -> None:
        """Starts asking Let's Encrypt for a certificate."""
        if not terms_accepted:
            raise CertificateError("Accept Let's Encrypt's terms of service first.")
        domain = normalize_domain(domain)
        live = self.live_domain()
        if live is not None and staging:
            raise CertificateError(_TEST_WHILE_LIVE)
        if live is not None and domain != live:
            raise CertificateError(_WRONG_DOMAIN.format(live))
        self._start(domain, staging)

    def _start(self, domain: str, staging: bool) -> None:
        with self._lock:
            if self.requesting:
                raise CertificateError("A certificate request is already running.")
            self.error = None
            self._worker = Thread(
                target=self._issue,
                args=(domain, staging),
                name="certificate-request",
                daemon=True,
            )
            self._worker.start()

    def wait(self, timeout: float | None = None) -> None:
        if self._worker is not None:
            self._worker.join(timeout)

    def _issue(self, domain: str, staging: bool) -> None:
        try:
            chain, key = self.issuer(staging).issue(domain)
            # Internet access may have been turned on in the meantime.
            self._check_domain(describe_chain(chain))
            # Replacing one test certificate with another makes nothing worse.
            if staging and self.live_domain() is not None and not self.staging:
                raise CertificateError(_TEST_WHILE_LIVE)
            self.store.install(chain, key)
            write_json(
                self._config_path,
                {"automatic": True, "domain": domain, "staging": staging},
            )
            logging.info("Installed a new certificate for the web interface")
        except CertificateError as ex:
            self.error = str(ex)
        except Exception:
            logging.exception("Unexpected certificate failure")
            self.error = "The certificate request failed. See the log for details."

    def _check_domain(self, info: CertificateInfo) -> None:
        live = self.live_domain()
        if live is not None and not info.covers(live):
            raise CertificateError(_WRONG_DOMAIN.format(live))

    def install_own(self, chain_pem: bytes, key_pem: bytes) -> CertificateInfo:
        with self._lock:
            if self.requesting:
                raise CertificateError("A certificate request is still running.")
            self._check_domain(describe_chain(chain_pem))
            info = self.store.install(chain_pem, key_pem)
            write_json(self._config_path, {"automatic": False})
            self.error = None
        return info

    def renew_if_due(self) -> None:
        config = self._config
        info = self.store.info()
        if config.get("automatic") is not True or info is None:
            return
        if info.due_for_renewal:
            try:
                self._start(config["domain"], config.get("staging") is True)
            except CertificateError:
                logging.info("Skipping renewal: a request is already running")

    def start_renewals(self) -> None:
        def loop() -> None:
            while not self._stopping.is_set():
                try:
                    self.renew_if_due()
                except Exception:
                    logging.exception("Certificate renewal check failed")
                self._stopping.wait(RENEWAL_CHECK_SECONDS)

        self._stopping.clear()
        self._renewal_thread = Thread(target=loop, name="cert-renewal", daemon=True)
        self._renewal_thread.start()

    def stop_renewals(self) -> None:
        self._stopping.set()
