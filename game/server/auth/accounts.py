"""Password storage for the seven accounts."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from pathlib import Path
from threading import BoundedSemaphore, RLock
from typing import Any

from ..storage import read_json, write_json
from game.viewer import AccountId

# 32 MiB per hash. Costly enough to slow guessing, cheap enough for a gaming PC.
SCRYPT_N = 2**15
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_MAXMEM = 64 * 1024 * 1024

MIN_PASSWORD_LENGTH = 8
#: Required of every account before the server may be reached from the internet.
MIN_INTERNET_PASSWORD_LENGTH = 12
MAX_PASSWORD_LENGTH = 256


class PasswordError(ValueError):
    pass


def _hash(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=n, r=r, p=p, maxmem=SCRYPT_MAXMEM
    )


class AccountStore:
    """An account cannot be used until the admin gives it a password."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = RLock()
        # Hashing is deliberately expensive, so bound how much of it strangers can
        # make us do at once.
        self._hashing = BoundedSemaphore(2)
        self._records: dict[str, dict[str, Any]] = {}
        #: Goes up with every change to any account.
        self.generation = 0
        known = {account.value for account in AccountId}
        for name, record in read_json(path).get("accounts", {}).items():
            if name in known and self._usable(record):
                self._records[name] = record
        self._dummy_salt = secrets.token_bytes(16)

    @staticmethod
    def _usable(record: Any) -> bool:
        try:
            base64.b64decode(record["salt"], validate=True)
            base64.b64decode(record["hash"], validate=True)
            return all(isinstance(record[k], int) for k in ("n", "r", "p"))
        except (KeyError, TypeError, ValueError):
            return False

    def is_enabled(self, account: AccountId) -> bool:
        with self._lock:
            return account.value in self._records

    def meets_internet_policy(self, account: AccountId) -> bool:
        with self._lock:
            record = self._records.get(account.value)
            return record is not None and record.get("internet_ok") is True

    def accounts_too_weak_for_internet(self) -> list[AccountId]:
        return [
            a
            for a in AccountId
            if self.is_enabled(a) and not self.meets_internet_policy(a)
        ]

    def set_password(
        self,
        account: AccountId,
        password: str,
        minimum_length: int = MIN_PASSWORD_LENGTH,
    ) -> None:
        if len(password) < minimum_length:
            raise PasswordError(f"Use at least {minimum_length} characters.")
        if len(password) > MAX_PASSWORD_LENGTH:
            raise PasswordError(f"Use at most {MAX_PASSWORD_LENGTH} characters.")
        if len(set(password)) < 4:
            raise PasswordError("Use at least 4 different characters.")
        salt = secrets.token_bytes(16)
        with self._hashing:
            digest = _hash(password, salt, SCRYPT_N, SCRYPT_R, SCRYPT_P)
        record = {
            "salt": base64.b64encode(salt).decode("ascii"),
            "hash": base64.b64encode(digest).decode("ascii"),
            "n": SCRYPT_N,
            "r": SCRYPT_R,
            "p": SCRYPT_P,
            "internet_ok": len(password) >= MIN_INTERNET_PASSWORD_LENGTH,
        }
        with self._lock:
            self._save({**self._records, account.value: record})

    def disable(self, account: AccountId) -> None:
        with self._lock:
            self._save({k: v for k, v in self._records.items() if k != account.value})

    def _save(self, records: dict[str, dict[str, Any]]) -> None:
        # Written before the change takes effect, so a failed write changes nothing.
        write_json(self._path, {"version": 1, "accounts": records})
        self._records = records
        self.generation += 1

    def verify(self, account_name: str, password: str) -> AccountId | None:
        """Returns the account if the password is right.

        Unknown and disabled accounts cost the same time as a wrong password, so the
        response does not reveal which accounts are in use.
        """
        if len(password) > MAX_PASSWORD_LENGTH:
            return None
        with self._lock:
            record = self._records.get(account_name)
        with self._hashing:
            if record is None:
                _hash(password, self._dummy_salt, SCRYPT_N, SCRYPT_R, SCRYPT_P)
                return None
            digest = _hash(
                password,
                base64.b64decode(record["salt"]),
                record["n"],
                record["r"],
                record["p"],
            )
        if not hmac.compare_digest(digest, base64.b64decode(record["hash"])):
            return None
        with self._lock:
            # The password may have been changed or removed while we were hashing.
            if self._records.get(account_name) is not record:
                return None
        return AccountId(account_name)
