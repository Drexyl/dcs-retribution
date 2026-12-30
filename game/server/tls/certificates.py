"""The certificate the web interface uses when it is reachable from the internet."""

from __future__ import annotations

import logging
import re
import ssl
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock

from cryptography import x509
from cryptography.hazmat.primitives import serialization
from cryptography.x509.oid import NameOID

from ..storage import read_private, write_private

DOMAIN_PATTERN = re.compile(
    r"^(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,61}[a-z0-9]$"
)


class CertificateError(ValueError):
    """A problem with a certificate, worded for the user."""


def normalize_domain(domain: str) -> str:
    domain = domain.strip().rstrip(".").lower()
    if not DOMAIN_PATTERN.match(domain):
        raise CertificateError("Enter a full domain name, such as dcs.example.com.")
    return domain


@dataclass(frozen=True)
class CertificateInfo:
    domains: tuple[str, ...]
    issuer: str
    not_before: datetime
    not_after: datetime

    @property
    def expired(self) -> bool:
        return datetime.now(timezone.utc) >= self.not_after

    @property
    def due_for_renewal(self) -> bool:
        """True in the last third of the certificate's life, however long that is."""
        lifetime = self.not_after - self.not_before
        return datetime.now(timezone.utc) >= self.not_after - lifetime / 3

    def covers(self, domain: str) -> bool:
        for name in self.domains:
            if name == domain:
                return True
            if name.startswith("*.") and domain.partition(".")[2] == name[2:]:
                return True
        return False


def _describe(certificate: x509.Certificate) -> CertificateInfo:
    try:
        names = certificate.extensions.get_extension_for_class(
            x509.SubjectAlternativeName
        ).value.get_values_for_type(x509.DNSName)
    except x509.ExtensionNotFound:
        names = []
    issuer = certificate.issuer.get_attributes_for_oid(NameOID.ORGANIZATION_NAME)
    if not issuer:
        issuer = certificate.issuer.get_attributes_for_oid(NameOID.COMMON_NAME)
    return CertificateInfo(
        tuple(n.lower() for n in names),
        str(issuer[0].value) if issuer else "Unknown",
        certificate.not_valid_before_utc,
        certificate.not_valid_after_utc,
    )


def _parse(chain_pem: bytes) -> list[x509.Certificate]:
    try:
        certificates = x509.load_pem_x509_certificates(chain_pem)
    except ValueError:
        raise CertificateError("The certificate isn't a valid PEM file.")
    if not certificates:
        raise CertificateError("The certificate file is empty.")
    return certificates


def describe_chain(chain_pem: bytes) -> CertificateInfo:
    return _describe(_parse(chain_pem)[0])


class CertificateStore:
    def __init__(self, path: Path) -> None:
        # The key and certificate share one file so they are always replaced together.
        self._path = path
        self._lock = RLock()
        self._live: ssl.SSLContext | None = None

    def info(self) -> CertificateInfo | None:
        try:
            pem = read_private(self._path)
        except FileNotFoundError:
            return None
        try:
            return _describe(x509.load_pem_x509_certificates(pem)[0])
        except (ValueError, IndexError):
            logging.exception("The installed certificate can't be read")
            return None

    def install(self, chain_pem: bytes, key_pem: bytes) -> CertificateInfo:
        """Checks and saves a certificate, and starts using it straight away."""
        certificates = _parse(chain_pem)
        try:
            key = serialization.load_pem_private_key(key_pem, password=None)
        except TypeError:
            raise CertificateError("Remove the password from the private key first.")
        except ValueError:
            raise CertificateError("The private key isn't a valid PEM file.")

        def public_bytes(public_key: object) -> bytes:
            return public_key.public_bytes(  # type: ignore[attr-defined]
                serialization.Encoding.DER,
                serialization.PublicFormat.SubjectPublicKeyInfo,
            )

        if public_bytes(certificates[0].public_key()) != public_bytes(key.public_key()):
            raise CertificateError("The private key doesn't match the certificate.")
        info = _describe(certificates[0])
        if info.expired:
            raise CertificateError("That certificate has expired.")
        if not info.domains:
            raise CertificateError("The certificate doesn't name any domain.")

        combined = key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ) + b"".join(c.public_bytes(serialization.Encoding.PEM) for c in certificates)
        with self._lock:
            self._check_loads(combined)
            write_private(self._path, combined)
            # New connections use the new certificate; open ones are undisturbed.
            self._live = self._load()
        return info

    def _check_loads(self, combined: bytes) -> None:
        """Rejects anything OpenSSL won't serve, before replacing what works."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=self._path.parent) as directory:
            candidate = Path(directory) / "candidate.pem"
            write_private(candidate, combined)
            try:
                ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER).load_cert_chain(candidate)
            except ssl.SSLError as ex:
                raise CertificateError(f"The certificate can't be used: {ex.reason}")

    def _load(self) -> ssl.SSLContext:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.load_cert_chain(self._path)
        return context

    def open_context(self) -> ssl.SSLContext:
        """Creates a server context that follows later certificate changes."""

        def use_live(
            connection: ssl.SSLSocket | ssl.SSLObject,
            _name: str | None,
            _context: ssl.SSLContext,
        ) -> None:
            # Loading a new certificate into a context in use isn't enough: OpenSSL
            # keeps the old one as well if its key is of another type.
            if self._live is not None:
                connection.context = self._live

        with self._lock:
            self._live = self._load()
            context = self._load()
        context.sni_callback = use_live
        return context
