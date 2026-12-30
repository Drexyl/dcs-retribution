"""Signed-in browsers. Sessions live in memory only and end with the app."""

from __future__ import annotations

import hashlib
import secrets
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from threading import RLock

from game.viewer import AccountId, VIEWERS, Viewer

SESSION_LIFETIME_SECONDS = 12 * 60 * 60
DESKTOP_TOKEN_LIFETIME_SECONDS = 120
MAX_SESSIONS_PER_ACCOUNT = 20


@dataclass(eq=False)
class Session:
    account: AccountId
    #: True for the map inside the Qt window, the only client that may open Qt dialogs.
    desktop: bool
    #: None for the desktop session, which lasts as long as the app does.
    expires_at: float | None
    viewing_as: AccountId | None = None
    revoked: bool = False
    #: Short public name for the audit log. Useless for signing in.
    label: str = field(default_factory=lambda: secrets.token_hex(4))

    @property
    def real_viewer(self) -> Viewer:
        return VIEWERS[self.account]

    @property
    def viewer(self) -> Viewer:
        """The identity that applies to requests, honouring "view as"."""
        if self.viewing_as is not None and self.real_viewer.is_admin:
            return VIEWERS[self.viewing_as]
        return self.real_viewer


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class SessionStore:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = RLock()
        self._sessions: dict[str, Session] = {}
        self._desktop_tokens: dict[str, float] = {}
        self._listeners: list[Callable[[Session], None]] = []

    @contextmanager
    def listening(self, listener: Callable[[Session], None]) -> Iterator[None]:
        """Calls the listener for sessions that end or change identity."""
        with self._lock:
            self._listeners.append(listener)
        try:
            yield
        finally:
            with self._lock:
                self._listeners.remove(listener)

    def _notify(self, sessions: list[Session]) -> None:
        with self._lock:
            listeners = list(self._listeners)
        for session in sessions:
            for listener in listeners:
                listener(session)

    def is_live(self, session: Session) -> bool:
        return not session.revoked and (
            session.expires_at is None or self._clock() < session.expires_at
        )

    def create(self, account: AccountId, desktop: bool = False) -> tuple[str, Session]:
        token = secrets.token_urlsafe(32)
        expires = None if desktop else self._clock() + SESSION_LIFETIME_SECONDS
        session = Session(account, desktop, expires)
        with self._lock:
            ended = self._prune()
            mine = [
                (key, s)
                for key, s in self._sessions.items()
                if s.account is account and not s.desktop
            ]
            # Dicts keep insertion order, so the first are the oldest.
            for key, old in mine[: max(0, len(mine) - MAX_SESSIONS_PER_ACCOUNT + 1)]:
                old.revoked = True
                del self._sessions[key]
                ended.append(old)
            self._sessions[_digest(token)] = session
        self._notify(ended)
        return token, session

    def _prune(self) -> list[Session]:
        dead = {k: s for k, s in self._sessions.items() if not self.is_live(s)}
        for key in dead:
            del self._sessions[key]
        return list(dead.values())

    def get(self, token: str | None) -> Session | None:
        if not token:
            return None
        with self._lock:
            session = self._sessions.get(_digest(token))
        if session is None or not self.is_live(session):
            return None
        return session

    def revoke(self, session: Session) -> None:
        session.revoked = True
        with self._lock:
            self._prune()
        self._notify([session])

    def revoke_account(self, account: AccountId) -> None:
        """Signs an account out everywhere except inside the Qt window."""
        with self._lock:
            ended = [
                s
                for s in self._sessions.values()
                if s.account is account and not s.desktop
            ]
            for session in ended:
                session.revoked = True
            self._prune()
        self._notify(ended)

    def view_as(self, session: Session, account: AccountId | None) -> None:
        session.viewing_as = account
        self._notify([session])

    def issue_desktop_token(self) -> str:
        """Creates a one-time token that signs the Qt window in as the admin."""
        token = secrets.token_urlsafe(32)
        with self._lock:
            self._desktop_tokens[_digest(token)] = (
                self._clock() + DESKTOP_TOKEN_LIFETIME_SECONDS
            )
        return token

    def redeem_desktop_token(self, token: str) -> tuple[str, Session] | None:
        with self._lock:
            expires = self._desktop_tokens.pop(_digest(token), None)
        if expires is None or self._clock() >= expires:
            return None
        return self.create(AccountId.ADMIN, desktop=True)
