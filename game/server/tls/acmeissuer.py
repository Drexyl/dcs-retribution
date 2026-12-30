"""Gets certificates from Let's Encrypt with the ACME library used by Certbot."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import josepy
import requests
from acme import challenges, client, crypto_util, errors, messages, standalone
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa

from ..storage import write_private
from .certificates import CertificateError

LETS_ENCRYPT = "https://acme-v02.api.letsencrypt.org/directory"
LETS_ENCRYPT_STAGING = "https://acme-staging-v02.api.letsencrypt.org/directory"

#: Let's Encrypt always connects to port 80 for this check.
CHALLENGE_PORT = 80


def _pem(key: Any) -> bytes:
    pem: bytes = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    return pem


def _explain(error: Exception) -> str:
    if isinstance(error, errors.ValidationError):
        details = [
            challenge.error.detail
            for authorization in error.failed_authzrs
            for challenge in authorization.body.challenges
            if challenge.error is not None
        ]
        return (
            "Let's Encrypt couldn't reach this PC. Check that the domain points to "
            "your public address and that port 80 is forwarded here. "
            + " ".join(str(d) for d in details)
        )
    if isinstance(error, errors.TimeoutError):
        return "Let's Encrypt took too long to answer. Try again later."
    if isinstance(error, messages.Error):
        return f"Let's Encrypt refused the request: {error.detail or error.typ}"
    if isinstance(error, requests.exceptions.RequestException):
        return "Couldn't connect to Let's Encrypt. Check your internet connection."
    return f"The certificate request failed: {error}"


class AcmeIssuer:
    def __init__(
        self,
        directory_url: str,
        account_key_path: Path,
        challenge_port: int = CHALLENGE_PORT,
    ) -> None:
        self._directory_url = directory_url
        self._account_key_path = account_key_path
        self._challenge_port = challenge_port

    def _account_key(self) -> josepy.JWKRSA:
        try:
            pem = self._account_key_path.read_bytes()
        except FileNotFoundError:
            pem = _pem(rsa.generate_private_key(public_exponent=65537, key_size=2048))
            write_private(self._account_key_path, pem)
        key = serialization.load_pem_private_key(pem, password=None)
        assert isinstance(key, rsa.RSAPrivateKey)
        return josepy.JWKRSA(key=josepy.ComparableRSAKey(key))

    def terms_of_service(self) -> str:
        try:
            network = client.ClientNetwork()
            directory = client.ClientV2.get_directory(self._directory_url, network)
        except (errors.Error, requests.exceptions.RequestException) as ex:
            raise CertificateError(_explain(ex)) from ex
        return str(directory.meta.terms_of_service)

    def issue(self, domain: str) -> tuple[bytes, bytes]:
        """Returns a new certificate chain and its private key, as PEM.

        Only call this once the user has accepted the terms of service.
        """
        try:
            return self._issue(domain)
        except (
            errors.Error,
            messages.Error,
            requests.exceptions.RequestException,
        ) as ex:
            logging.exception("Certificate request failed")
            raise CertificateError(_explain(ex)) from ex

    def _issue(self, domain: str) -> tuple[bytes, bytes]:
        account_key = self._account_key()
        network = client.ClientNetwork(account_key, alg=josepy.RS256)
        directory = client.ClientV2.get_directory(self._directory_url, network)
        acme = client.ClientV2(directory, network)
        try:
            # No email address: Let's Encrypt doesn't need one.
            acme.new_account(messages.NewRegistration(terms_of_service_agreed=True))
        except errors.ConflictError as existing:
            network.account = messages.RegistrationResource(
                body=messages.Registration(), uri=existing.location
            )

        key = _pem(ec.generate_private_key(ec.SECP256R1()))
        order = acme.new_order(crypto_util.make_csr(key, [domain]))
        pending = []
        for authorization in order.authorizations:
            if authorization.body.status == messages.STATUS_VALID:
                continue
            for challenge in authorization.body.challenges:
                if isinstance(challenge.chall, challenges.HTTP01):
                    pending.append(challenge)
                    break
            else:
                raise errors.Error("the port 80 check isn't available")

        with self._answering(pending, account_key):
            for challenge in pending:
                acme.answer_challenge(challenge, challenge.response(account_key))
            order = acme.poll_and_finalize(order)
        return order.fullchain_pem.encode("ascii"), key

    @contextmanager
    def _answering(self, pending: list[Any], key: josepy.JWKRSA) -> Iterator[None]:
        """Serves the challenge files, and nothing else, while they are checked."""
        if not pending:
            yield
            return
        resources = set()
        for challenge in pending:
            response, validation = challenge.response_and_validation(key)
            resources.add(
                standalone.HTTP01RequestHandler.HTTP01Resource(
                    chall=challenge.chall, response=response, validation=validation
                )
            )
        try:
            servers = standalone.HTTP01DualNetworkedServers(
                ("", self._challenge_port), resources
            )
        except OSError as ex:
            raise CertificateError(
                f"Port {self._challenge_port} is in use by another program on this PC."
            ) from ex
        servers.serve_forever()
        try:
            yield
        finally:
            servers.shutdown_and_server_close()
