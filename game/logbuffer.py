"""Keeps the log in memory, so that it can be shown in the app."""

from __future__ import annotations

import logging
from collections import deque
from typing import Any

#: The files in the logs folder have the rest.
MAX_ENTRIES = 5000


class LogBuffer(logging.Handler):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._entries: deque[str] = deque(maxlen=MAX_ENTRIES)

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self._entries.append(self.format(record))
        except Exception:
            self.handleError(record)

    def text(self) -> str:
        self.acquire()
        try:
            return "\n".join(self._entries)
        finally:
            self.release()

    def clear(self) -> None:
        self._entries.clear()

    @staticmethod
    def find() -> LogBuffer | None:
        """The one that the logging configuration created, if it did."""
        handlers = logging.getLogger().handlers
        return next((h for h in handlers if isinstance(h, LogBuffer)), None)
