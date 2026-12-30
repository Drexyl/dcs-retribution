"""A record of who signed in and what they changed. Never contains secrets."""

from __future__ import annotations

import json
import logging
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from typing import Any

MAX_BYTES = 2 * 1024 * 1024
MAX_DETAIL_LENGTH = 300


class AuditLog:
    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = Lock()

    def record(
        self, action: str, account: str, address: str, ok: bool, detail: str = ""
    ) -> None:
        entry = {
            "time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "action": action,
            "account": account[:40],
            "address": address,
            "ok": ok,
            "detail": detail[:MAX_DETAIL_LENGTH],
        }
        try:
            with self._lock:
                self._path.parent.mkdir(parents=True, exist_ok=True)
                if self._path.exists() and self._path.stat().st_size > MAX_BYTES:
                    self._path.replace(self._path.with_suffix(".old.jsonl"))
                with self._path.open("a", encoding="utf-8") as log:
                    log.write(json.dumps(entry) + "\n")
        except OSError:
            # A full disk must not stop people playing.
            logging.exception("Could not write to the audit log")

    def recent(self, limit: int) -> list[dict[str, Any]]:
        """Returns the newest entries, newest first."""
        try:
            with self._lock, self._path.open(encoding="utf-8") as log:
                lines = deque(log, maxlen=limit)
        except FileNotFoundError:
            return []
        entries = []
        for line in reversed(lines):
            try:
                entries.append(json.loads(line))
            except ValueError:
                continue
        return entries
