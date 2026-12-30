from __future__ import annotations

import json
from pathlib import Path

from typing import Any

import pytest
from starlette.testclient import TestClient

from game.server.app import app
from game.server.auth import AccountId, AuthContext
from game.server.auth.accounts import AccountStore, PasswordError
from game.server.auth.audit import AuditLog
from game.server.auth.ratelimit import (
    LoginLimiter,
    MAX_FAILURES_PER_ACCOUNT,
    MAX_FAILURES_PER_ADDRESS,
    WINDOW_SECONDS,
)
from game.server.auth.sessions import SESSION_LIFETIME_SECONDS, SessionStore
from game.server.listener import ListenerGuard, ListenerKind, MAX_BODY_BYTES

PASSWORD = "correct horse battery"


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def browser(
    kind: ListenerKind = ListenerKind.DESKTOP,
    url: str = "http://localhost:16880",
    address: str = "127.0.0.1",
) -> TestClient:
    guard = ListenerGuard(app, kind, lambda: "dcs.example.com")
    return TestClient(guard, url, client=(address, 50000))


def sign_in(client: TestClient, account: str, password: str = PASSWORD) -> int:
    return client.post(
        "/api/session/login", json={"account": account, "password": password}
    ).status_code


def test_passwords_are_hashed_and_survive_a_restart(tmp_path: Path) -> None:
    path = tmp_path / "accounts.json"
    store = AccountStore(path)
    assert not any(store.is_enabled(a) for a in AccountId)
    store.set_password(AccountId.BLUE_GENERAL, PASSWORD)
    assert PASSWORD not in path.read_text()

    reopened = AccountStore(path)
    assert reopened.verify("blue-general", PASSWORD) is AccountId.BLUE_GENERAL
    assert reopened.verify("blue-general", PASSWORD + "!") is None
    assert reopened.verify("red-general", PASSWORD) is None
    assert reopened.verify("nobody", PASSWORD) is None
    reopened.disable(AccountId.BLUE_GENERAL)
    assert AccountStore(path).verify("blue-general", PASSWORD) is None


@pytest.mark.parametrize("password", ["short", "aaaaaaaaaaaa", "ab" * 200])
def test_poor_passwords_are_refused(tmp_path: Path, password: str) -> None:
    store = AccountStore(tmp_path / "accounts.json")
    with pytest.raises(PasswordError):
        store.set_password(AccountId.ADMIN, password)
    assert not store.is_enabled(AccountId.ADMIN)


@pytest.mark.parametrize(
    "contents",
    ["", "[]", "{", '{"accounts": {"admin": {"salt": 1}}}', '{"accounts": {"x": 1}}'],
)
def test_a_damaged_accounts_file_enables_nobody(tmp_path: Path, contents: str) -> None:
    path = tmp_path / "accounts.json"
    path.write_text(contents)
    store = AccountStore(path)
    assert not any(store.is_enabled(a) for a in AccountId)
    assert store.verify("admin", "") is None


def test_sign_in_and_out(auth: AuthContext) -> None:
    auth.accounts.set_password(AccountId.RED_OFFICER, PASSWORD)
    client = browser()
    assert client.get("/api/session").json() is None
    assert sign_in(client, "red-officer", "wrong password") == 401
    assert client.get("/api/session").json() is None

    response = client.post(
        "/api/session/login", json={"account": "red-officer", "password": PASSWORD}
    )
    assert response.json()["side"] == "Red"
    assert response.json()["permissions"] == ["view"]
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie

    token = client.cookies["reckoning_session"]
    assert client.post("/api/session/logout").status_code == 204
    client.cookies.set("reckoning_session", token)
    assert client.get("/api/session").json() is None
    log = (json.dumps(auth.audit.recent(50))).lower()
    assert "sign in" in log and "sign out" in log
    assert PASSWORD not in log and "wrong password" not in log and token not in log


def test_https_cookie_is_only_sent_over_https(auth: AuthContext) -> None:
    auth.accounts.set_password(AccountId.ADMIN, PASSWORD)
    client = browser(ListenerKind.INTERNET, "https://dcs.example.com", "8.8.8.8")
    response = client.post(
        "/api/session/login", json={"account": "admin", "password": PASSWORD}
    )
    cookie = response.headers["set-cookie"]
    assert cookie.startswith("__Host-reckoning_session=")
    assert "Secure" in cookie and "HttpOnly" in cookie and "Domain" not in cookie


def test_changing_a_password_signs_that_account_out(auth: AuthContext) -> None:
    _, blue = auth.sessions.create(AccountId.BLUE_GENERAL)
    _, red = auth.sessions.create(AccountId.RED_GENERAL)
    client = browser()
    token, _ = auth.sessions.create(AccountId.ADMIN, desktop=True)
    client.cookies.set("reckoning_session", token)
    response = client.put(
        "/api/admin/accounts/blue-general/password", json={"password": PASSWORD}
    )
    assert response.status_code == 200
    assert not auth.sessions.is_live(blue)
    assert auth.sessions.is_live(red)
    client.put("/api/admin/accounts/admin/password", json={"password": PASSWORD})
    assert client.get("/api/session").json()["desktop"] is True


def test_password_guessing_is_slowed(auth: AuthContext) -> None:
    client = browser()
    codes = [sign_in(client, "admin", "wrong") for _ in range(11)]
    assert codes == [401] * MAX_FAILURES_PER_ADDRESS + [429]
    assert sign_in(browser(ListenerKind.LAN, address="192.168.1.9"), "admin") == 401


def test_rate_limit_windows() -> None:
    clock = Clock()
    limiter = LoginLimiter(clock)
    for i in range(MAX_FAILURES_PER_ACCOUNT):
        assert not isinstance(limiter.begin_attempt(f"10.0.0.{i}", "admin"), int)
    assert isinstance(limiter.begin_attempt("10.1.0.1", "admin"), int)
    assert not isinstance(limiter.begin_attempt("10.1.0.1", "blue-general"), int)
    clock.now += WINDOW_SECONDS + 1
    assert not isinstance(limiter.begin_attempt("10.1.0.1", "admin"), int)

    # Addresses in one IPv6 home network count together.
    for i in range(MAX_FAILURES_PER_ADDRESS):
        limiter.begin_attempt(f"2001:db8::{i:x}", f"account{i}")
    assert isinstance(limiter.begin_attempt("2001:db8::ffff", "x"), int)
    assert not isinstance(limiter.begin_attempt("2001:db8:0:1::1", "x"), int)


def test_signing_in_does_not_reset_or_lock_out() -> None:
    limiter = LoginLimiter(Clock())
    own = limiter.begin_attempt("10.0.0.1", "red-officer")
    assert not isinstance(own, int)
    limiter.succeeded(own)

    # Signing in to your own account doesn't buy more guesses at another.
    for _ in range(MAX_FAILURES_PER_ADDRESS - 1):
        limiter.begin_attempt("10.0.0.2", "admin")
    own = limiter.begin_attempt("10.0.0.2", "blue-officer")
    assert not isinstance(own, int)
    limiter.succeeded(own)
    limiter.begin_attempt("10.0.0.2", "admin")
    assert isinstance(limiter.begin_attempt("10.0.0.2", "admin"), int)

    # Strangers can't lock out someone who has signed in before.
    for i in range(MAX_FAILURES_PER_ACCOUNT):
        limiter.begin_attempt(f"10.9.0.{i}", "red-officer")
    assert isinstance(limiter.begin_attempt("10.0.0.3", "red-officer"), int)
    assert not isinstance(limiter.begin_attempt("10.0.0.1", "red-officer"), int)


def test_a_password_change_during_sign_in_wins(
    auth: AuthContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    auth.accounts.set_password(AccountId.BLUE_GENERAL, PASSWORD)
    verify = auth.accounts.verify

    def slow_verify(*args: Any) -> Any:
        account = verify(*args)
        auth.accounts.set_password(AccountId.BLUE_GENERAL, "a different password")
        return account

    monkeypatch.setattr(auth.accounts, "verify", slow_verify)
    client = browser()
    body = {"account": "blue-general", "password": PASSWORD}
    assert client.post("/api/session/login", json=body).status_code == 401
    assert client.get("/api/session").json() is None


def test_strangers_cannot_fill_the_audit_log(auth: AuthContext) -> None:
    client = browser(ListenerKind.LAN, "http://192.168.1.5:16881", "192.168.1.9")
    for _ in range(5):
        refused = client.post("/api/session/desktop", json={"token": "guess"})
        assert refused.status_code == 401
    assert auth.audit.recent(10) == []


def test_sessions_expire_but_the_apps_own_does_not() -> None:
    clock = Clock()
    store = SessionStore(clock)
    token, _ = store.create(AccountId.BLUE_OFFICER)
    desktop, _ = store.create(AccountId.ADMIN, desktop=True)
    clock.now += SESSION_LIFETIME_SECONDS - 1
    assert store.get(token) is not None
    clock.now += 1
    assert store.get(token) is None
    assert store.get(desktop) is not None


def test_desktop_token_works_once_and_only_locally(auth: AuthContext) -> None:
    token = auth.sessions.issue_desktop_token()
    lan = browser(ListenerKind.LAN, address="192.168.1.9")
    body = {"token": token}
    assert lan.post("/api/session/desktop", json=body).status_code == 401
    client = browser()
    session = client.post("/api/session/desktop", json=body)
    assert session.json()["desktop"] is True
    assert browser().post("/api/session/desktop", json=body).status_code == 401
    clock = Clock()
    store = SessionStore(clock)
    old = store.issue_desktop_token()
    clock.now += 121
    assert store.redeem_desktop_token(old) is None


@pytest.mark.parametrize(
    "kind,url,address,code",
    [
        (ListenerKind.DESKTOP, "http://localhost:16880", "127.0.0.1", 200),
        (ListenerKind.DESKTOP, "http://[::1]:16880", "::1", 200),
        (ListenerKind.DESKTOP, "http://rebound.example:16880", "127.0.0.1", 400),
        (ListenerKind.LAN, "http://192.168.1.2:16881", "192.168.1.9", 200),
        (ListenerKind.LAN, "http://100.64.0.2:16881", "100.64.0.9", 200),
        (ListenerKind.LAN, "http://1.2.3.4:16881", "8.8.8.8", 403),
        (ListenerKind.INTERNET, "https://dcs.example.com", "8.8.8.8", 200),
        (ListenerKind.INTERNET, "https://1.2.3.4", "8.8.8.8", 400),
    ],
)
def test_who_may_connect(
    kind: ListenerKind, url: str, address: str, code: int, auth: AuthContext
) -> None:
    # The test client can't parse IPv6 URLs, so send the host by hand.
    scheme, _, host = url.partition("://")
    client = browser(kind, f"{scheme}://placeholder", address)
    response = client.get("/api/session", headers={"host": host})
    assert response.status_code == code


def test_requests_from_other_sites_and_huge_ones_are_refused(
    auth: AuthContext,
) -> None:
    client = browser()
    for origin in ("https://evil.example", "null", "http://localhost:9999"):
        response = client.post("/api/session/logout", headers={"origin": origin})
        assert response.status_code == 403
    big = client.post("/api/session/login", content=b"x" * (MAX_BODY_BYTES + 1))
    assert big.status_code == 413


def test_bad_input_is_never_echoed(auth: AuthContext) -> None:
    response = browser().post(
        "/api/session/login", json={"account": {"a": "s3cret"}, "password": ["s3cret"]}
    )
    assert response.status_code == 422
    assert "s3cret" not in response.text


def test_responses_carry_security_headers(auth: AuthContext) -> None:
    headers = browser().get("/api/session").headers
    assert "script-src 'self'" in headers["content-security-policy"]
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["cache-control"] == "no-store"


def test_audit_log_rotates(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("game.server.auth.audit.MAX_BYTES", 500)
    log = AuditLog(tmp_path / "audit.jsonl")
    for i in range(20):
        log.record("test", "admin", "::1", True, str(i))
    assert log.recent(1)[0]["detail"] == "19"
    assert (tmp_path / "audit.old.jsonl").exists()
    assert (tmp_path / "audit.jsonl").stat().st_size < 1000
