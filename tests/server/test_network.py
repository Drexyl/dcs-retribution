"""Web access for other machines, and HTTPS certificates, over real sockets."""

from __future__ import annotations

import base64
import json
import socket
import ssl
import struct
import threading
import time
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import httpx
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from cryptography.x509.oid import NameOID

from fastapi import FastAPI
from fastapi.responses import StreamingResponse

from game.server import acceptor
from game.server.app import app
from game.server.auth import AccountId, AuthContext
from game.server.network import (
    NetworkConfig,
    NetworkError,
    NetworkManager,
    NetworkMode,
)
from game.server.storage import read_json, write_json
from game.server.tls import CertificateError, CertificateManager
from game.server.tls.acmeissuer import AcmeIssuer
from game.server.tls.certificates import CertificateStore, normalize_domain

DOMAIN = "dcs.example.com"
KEY = ec.generate_private_key(ec.SECP256R1())


def key_pem(key: ec.EllipticCurvePrivateKey | rsa.RSAPrivateKey = KEY) -> bytes:
    return key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )


def certificate(
    public_key: Any = None,
    domain: str = DOMAIN,
    issuer: str = "Test",
    started: timedelta = timedelta(days=-1),
    ends: timedelta = timedelta(days=89),
) -> bytes:
    now = datetime.now(timezone.utc)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, issuer)])
    return (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(public_key or KEY.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now + started)
        .not_valid_after(now + ends)
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(domain)]), False)
        .sign(KEY, hashes.SHA256())
        .public_bytes(serialization.Encoding.PEM)
    )


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("0.0.0.0", 0))
        port: int = sock.getsockname()[1]
        return port


def served_issuer(port: int) -> str:
    pem = ssl.get_server_certificate(("127.0.0.1", port))
    name = x509.load_pem_x509_certificate(pem.encode()).issuer
    return str(name.get_attributes_for_oid(NameOID.COMMON_NAME)[0].value)


@pytest.fixture
def network(auth: AuthContext) -> NetworkManager:
    return NetworkManager.get()


def internet(port: int = 8443) -> NetworkConfig:
    return NetworkConfig(NetworkMode.INTERNET, internet_port=port, domain=DOMAIN)


def test_internet_access_is_refused_until_it_is_safe(
    network: NetworkManager, auth: AuthContext
) -> None:
    def refusal(config: NetworkConfig) -> str:
        with pytest.raises(NetworkError) as error:
            network.configure(config)
        assert network.config.mode is NetworkMode.LOCAL
        return str(error.value)

    assert "domain" in refusal(NetworkConfig(NetworkMode.INTERNET))
    assert "certificate" in refusal(internet())
    network.certificates.install_own(certificate(domain="other.example.com"), key_pem())
    assert "isn't for" in refusal(internet())
    network.certificates.install_own(certificate(), key_pem())
    auth.accounts.set_password(AccountId.RED_GENERAL, "8letters")
    assert "red-general" in refusal(internet())
    assert "already used" in refusal(NetworkConfig(NetworkMode.LAN, lan_port=16880))


def test_https_serves_and_follows_new_certificates(
    network: NetworkManager, auth: AuthContext
) -> None:
    port = free_port()
    network.certificates.install_own(certificate(issuer="First"), key_pem())
    network.configure(internet(port))
    network.wait(15)
    assert (network.active, network.error) == (NetworkMode.INTERNET, None)

    with httpx.Client(verify=False, headers={"host": DOMAIN}) as client:
        url = f"https://127.0.0.1:{port}/api/session"
        assert client.get(url).json() is None
        assert served_issuer(port) == "First"
        network.certificates.install_own(certificate(issuer="Second"), key_pem())
        assert served_issuer(port) == "Second"
        # The connection that was already open still works.
        assert client.get(url).status_code == 200

    with pytest.raises(httpx.HTTPError):
        httpx.get(f"http://127.0.0.1:{port}/api/session", headers={"host": DOMAIN})

    network.configure(NetworkConfig())
    network.wait(15)
    assert network.active is NetworkMode.LOCAL
    with pytest.raises(OSError):
        socket.create_connection(("127.0.0.1", port), timeout=1).close()


def test_lan_access_and_restart(network: NetworkManager, tmp_path: Path) -> None:
    port = free_port()
    network.configure(NetworkConfig(NetworkMode.LAN, lan_port=port))
    network.wait(15)
    assert httpx.get(f"http://127.0.0.1:{port}/api/session").status_code == 200
    assert httpx.get(f"http://127.0.0.1:{port}/api/game/").status_code == 401
    network.stop()

    accounts = AuthContext.get().accounts
    again = NetworkManager(tmp_path, app, accounts, network.certificates, 16880)
    try:
        again.start()
        again.wait(15)
        assert again.active is NetworkMode.LAN
    finally:
        again.stop()


def test_a_port_in_use_is_reported(network: NetworkManager) -> None:
    with socket.socket() as other:
        other.bind(("0.0.0.0", 0))
        other.listen()
        port = other.getsockname()[1]
        network.configure(NetworkConfig(NetworkMode.LAN, lan_port=port))
        network.wait(15)
        assert network.active is NetworkMode.LOCAL
        assert network.error is not None and str(port) in network.error


def test_bad_certificates_never_replace_a_good_one(tmp_path: Path) -> None:
    store = CertificateStore(tmp_path / "certificate.pem")
    store.install(certificate(), key_pem())
    other_key = key_pem(ec.generate_private_key(ec.SECP256R1()))
    locked = KEY.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.BestAvailableEncryption(b"x"),
    )
    expired = certificate(ends=timedelta(hours=-1))
    for chain, key in (
        (b"junk", key_pem()),
        (certificate(), b"junk"),
        (certificate(), other_key),
        (certificate(), locked),
        (expired, key_pem()),
    ):
        with pytest.raises(CertificateError):
            store.install(chain, key)
    info = store.info()
    assert info is not None and info.covers(DOMAIN) and not info.expired


@pytest.mark.parametrize("domain", ["localhost", "1.2.3.4", "a b.com", "http://x.com"])
def test_domains_must_be_real(domain: str) -> None:
    with pytest.raises(CertificateError):
        normalize_domain(domain)


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


class FakeAcme:
    """Just enough of Let's Encrypt to follow the whole conversation locally."""

    def __init__(self, challenge_port: int, reachable: bool = True) -> None:
        self.challenge_port = challenge_port
        self.reachable = reachable
        self.accounts = 0
        self.valid = False
        self.chain = b""
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args: Any) -> None:
                pass

            def reply(self, code: int, body: Any, **headers: str) -> None:
                data = body if isinstance(body, bytes) else json.dumps(body).encode()
                self.send_response(code)
                self.send_header("Replay-Nonce", _b64(b"nonce-nonce-nonce"))
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                for name, value in headers.items():
                    self.send_header(name, value)
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(data)

            def do_HEAD(self) -> None:
                self.reply(200, b"")

            def do_GET(self) -> None:
                names = ("newNonce", "newAccount", "newOrder", "revokeCert")
                directory: dict[str, Any] = {n: f"{fake.url}/{n}" for n in names}
                directory["meta"] = {"termsOfService": f"{fake.url}/terms"}
                self.reply(200, directory)

            def do_POST(self) -> None:
                length = int(self.headers["Content-Length"])
                payload = json.loads(self.rfile.read(length))["payload"]
                body = base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4))
                getattr(self, "on_" + self.path.strip("/"))(body)

            def on_newAccount(self, body: bytes) -> None:
                assert json.loads(body)["termsOfServiceAgreed"] is True
                fake.accounts += 1
                # 200 means the account already existed.
                code = 201 if fake.accounts == 1 else 200
                self.reply(code, {"status": "valid"}, Location=f"{fake.url}/acct")

            def on_newOrder(self, body: bytes) -> None:
                fake.valid = False
                self.reply(201, fake.order(), Location=f"{fake.url}/order")

            def on_order(self, body: bytes) -> None:
                self.reply(200, fake.order())

            def on_authz(self, body: bytes) -> None:
                self.reply(200, fake.authorization())

            def on_challenge(self, body: bytes) -> None:
                fake.check()
                self.reply(200, fake.challenge(), Link=f'<{fake.url}/authz>;rel="up"')

            def on_finalize(self, body: bytes) -> None:
                csr = json.loads(body)["csr"]
                request = x509.load_der_x509_csr(
                    base64.urlsafe_b64decode(csr + "=" * (-len(csr) % 4))
                )
                fake.chain = certificate(request.public_key(), issuer="Fake CA")
                self.reply(200, fake.order(), Location=f"{fake.url}/order")

            def on_cert(self, body: bytes) -> None:
                self.reply(200, fake.chain)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    token = _b64(b"0123456789abcdef")

    def check(self) -> None:
        if self.reachable:
            path = f"/.well-known/acme-challenge/{self.token}"
            answer = httpx.get(f"http://127.0.0.1:{self.challenge_port}{path}")
            self.valid = answer.text.startswith(self.token + ".")
            other = httpx.get(f"http://127.0.0.1:{self.challenge_port}/api/session")
            assert other.status_code == 404

    @property
    def status(self) -> str:
        return "valid" if self.valid else "invalid" if not self.reachable else "pending"

    def challenge(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "type": "http-01",
            "url": f"{self.url}/challenge",
            "token": self.token,
            "status": self.status,
        }
        if self.status == "invalid":
            data["error"] = {
                "type": "urn:ietf:params:acme:error:connection",
                "detail": "Timeout during connect",
            }
        return data

    def authorization(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "identifier": {"type": "dns", "value": DOMAIN},
            "challenges": [self.challenge()],
        }

    def order(self) -> dict[str, Any]:
        order = {
            "status": "valid" if self.chain else "ready" if self.valid else "pending",
            "identifiers": [{"type": "dns", "value": DOMAIN}],
            "authorizations": [f"{self.url}/authz"],
            "finalize": f"{self.url}/finalize",
        }
        if self.chain:
            order["certificate"] = f"{self.url}/cert"
        return order


@pytest.fixture
def acme() -> Iterator[FakeAcme]:
    fake = FakeAcme(free_port())
    yield fake
    fake.server.shutdown()
    fake.server.server_close()


def _manager(tmp_path: Path, acme: FakeAcme) -> CertificateManager:
    return CertificateManager(
        tmp_path,
        lambda _url, path: AcmeIssuer(acme.url, path, acme.challenge_port),
    )


def test_automatic_certificates(tmp_path: Path, acme: FakeAcme) -> None:
    manager = _manager(tmp_path, acme)
    assert manager.issuer(True).terms_of_service().endswith("/terms")
    with pytest.raises(CertificateError):
        manager.request(DOMAIN, True, terms_accepted=False)
    assert acme.accounts == 0

    manager.request(DOMAIN, True, terms_accepted=True)
    manager.wait(60)
    assert manager.error is None
    info = manager.store.info()
    assert info is not None and info.issuer == "Fake CA" and info.covers(DOMAIN)
    assert manager.automatic and manager.staging

    # Too early to renew.
    manager.renew_if_due()
    assert not manager.requesting and acme.accounts == 1

    # In its last third, so it is replaced using the same account.
    old = certificate(started=timedelta(days=-80), ends=timedelta(days=10))
    manager.store.install(old, key_pem())
    acme.chain = b""
    manager.renew_if_due()
    manager.wait(60)
    info = manager.store.info()
    assert manager.error is None and acme.accounts == 2
    assert info is not None and not info.due_for_renewal


def test_a_failed_request_keeps_the_old_certificate(
    tmp_path: Path, acme: FakeAcme
) -> None:
    acme.reachable = False
    manager = _manager(tmp_path, acme)
    manager.install_own(certificate(), key_pem())
    manager.request(DOMAIN, False, terms_accepted=True)
    manager.wait(60)
    assert manager.error is not None and "port 80" in manager.error
    info = manager.store.info()
    assert info is not None and info.issuer == "Test"
    assert not manager.automatic


def test_a_test_run_cannot_replace_a_live_certificate(
    tmp_path: Path, acme: FakeAcme
) -> None:
    manager = _manager(tmp_path, acme)
    manager.install_own(certificate(), key_pem())
    # Internet access is turned on just after the test run starts.
    answers = iter([None])
    manager.live_domain = lambda: next(answers, DOMAIN)
    manager.request(DOMAIN, True, terms_accepted=True)
    manager.wait(60)
    assert manager.error is not None and "test run" in manager.error
    info = manager.store.info()
    assert info is not None and info.issuer == "Test"


@pytest.mark.parametrize("https", [False, True])
@pytest.mark.parametrize("reads", [False, True])
def test_only_downloads_that_stop_are_dropped(
    reads: bool,
    https: bool,
    tmp_path: Path,
    auth: AuthContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(acceptor, "DOWNLOAD_STALL_SECONDS", 1.5)
    monkeypatch.setattr(acceptor, "REQUEST_TIMEOUT_SECONDS", 1.0)
    monkeypatch.setattr(acceptor, "SWEEP_SECONDS", 0.1)
    size = 65_536 * 200
    big = FastAPI()

    @big.get("/api/session")
    def download() -> StreamingResponse:
        return StreamingResponse(b"x" * 65_536 for _ in range(200))

    manager = NetworkManager(
        tmp_path, big, auth.accounts, CertificateManager(tmp_path), 16880
    )
    port = free_port()
    if https:
        manager.certificates.install_own(certificate(), key_pem())
        manager.configure(internet(port))
    else:
        manager.configure(NetworkConfig(NetworkMode.LAN, lan_port=port))
    manager.wait(15)
    context = ssl.create_default_context()
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    received = 0
    try:
        plain = socket.create_connection(("127.0.0.1", port), timeout=10)
        with context.wrap_socket(plain) if https else plain as sock:
            sock.sendall(
                f"GET /api/session HTTP/1.1\r\nHost: {DOMAIN if https else 'localhost'}"
                "\r\n\r\n".encode()
            )
            if not reads:
                time.sleep(4)
            started = time.monotonic()
            try:
                while received < size:
                    data = sock.recv(65_536)
                    if not data:
                        break
                    received += len(data)
                    if reads:
                        # About 4 s in all, so longer than any limit.
                        due = started + received / 3_000_000
                        time.sleep(max(0.0, due - time.monotonic()))
            except OSError:
                pass
    finally:
        manager.stop()
    assert (received >= size) is reads


def _reset(port: int) -> None:
    """Connects and drops the connection at once, as a port scanner does."""
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("hh", 1, 0))
        sock.connect(("127.0.0.1", port))


def test_port_scans_do_not_end_access(network: NetworkManager) -> None:
    port = free_port()
    network.configure(NetworkConfig(NetworkMode.LAN, lan_port=port))
    network.wait(15)
    for _ in range(300):
        _reset(port)
    url = f"http://127.0.0.1:{port}/api/session"
    assert httpx.get(url, timeout=10).status_code == 200


@pytest.mark.parametrize("https", [False, True])
def test_idle_connections_are_limited_and_closed(
    https: bool, network: NetworkManager, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(acceptor, "MAX_CONNECTIONS_PER_ADDRESS", 5)
    monkeypatch.setattr(acceptor, "REQUEST_TIMEOUT_SECONDS", 2.0)
    monkeypatch.setattr(acceptor, "SWEEP_SECONDS", 0.2)
    port = free_port()
    if https:
        network.certificates.install_own(certificate(), key_pem())
        network.configure(internet(port))
    else:
        network.configure(NetworkConfig(NetworkMode.LAN, lan_port=port))
    network.wait(15)
    context = ssl.create_default_context()
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE

    def connect() -> socket.socket:
        sock = socket.create_connection(("127.0.0.1", port), timeout=10)
        return context.wrap_socket(sock) if https else sock

    def works() -> bool:
        try:
            with connect() as sock:
                sock.sendall(
                    f"GET /api/session HTTP/1.1\r\nHost: {DOMAIN}\r\n\r\n".encode()
                )
                return sock.recv(100).startswith(b"HTTP/1.1 200")
        except OSError:
            return False

    # Ones that were closed properly don't count.
    for _ in range(20):
        assert works()
        time.sleep(0.02)
    idle = [connect() for _ in range(5)]
    assert not works()
    time.sleep(3)
    assert works()
    for sock in idle:
        sock.close()


def test_a_certificate_with_another_kind_of_key_takes_over(
    network: NetworkManager,
) -> None:
    port = free_port()
    network.certificates.install_own(certificate(issuer="Old"), key_pem())
    network.configure(internet(port))
    network.wait(15)
    assert served_issuer(port) == "Old"
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    network.certificates.install_own(
        certificate(key.public_key(), issuer="New"), key_pem(key)
    )
    assert served_issuer(port) == "New"

    # Nothing may replace it that would lock everyone out.
    with pytest.raises(CertificateError, match="isn't for"):
        network.certificates.install_own(
            certificate(domain="other.example.com"), key_pem()
        )
    with pytest.raises(CertificateError, match="test"):
        network.certificates.request(DOMAIN, True, terms_accepted=True)
    with pytest.raises(CertificateError, match="isn't for"):
        network.certificates.request("other.example.com", False, terms_accepted=True)
    assert served_issuer(port) == "New"


def test_files_can_be_read_while_they_are_replaced(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    write_json(path, {"n": 0})
    stop = threading.Event()
    empty: list[bool] = []

    def read() -> None:
        while not stop.is_set():
            empty.append(not read_json(path))

    readers = [threading.Thread(target=read) for _ in range(2)]
    for reader in readers:
        reader.start()
    try:
        for n in range(200):
            write_json(path, {"n": n})
    finally:
        stop.set()
        for reader in readers:
            reader.join()
    assert not any(empty)
