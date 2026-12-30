"""The accounts, sessions and logs shared by every listener."""

from __future__ import annotations

from pathlib import Path

from ..storage import default_data_dir
from .accounts import AccountStore
from .audit import AuditLog
from .ratelimit import LoginLimiter
from .sessions import SessionStore


class AuthContext:
    def __init__(self, data_dir: Path) -> None:
        self.accounts = AccountStore(data_dir / "accounts.json")
        self.sessions = SessionStore()
        self.limiter = LoginLimiter()
        self.audit = AuditLog(data_dir / "audit.jsonl")

    _current: AuthContext | None = None

    @classmethod
    def get(cls) -> AuthContext:
        if AuthContext._current is None:
            AuthContext._current = AuthContext(default_data_dir())
        return AuthContext._current

    @classmethod
    def set(cls, context: AuthContext | None) -> None:
        AuthContext._current = context
