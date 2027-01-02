"""Waits for DCS to write the log of a mission."""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path
from threading import Event, Thread
from time import monotonic

from game import persistency
from .events import DebriefLog
from .luatable import DebriefLogError
from .record import MissionRecord
from .roster import MissionRoster

POLL_INTERVAL_SECONDS = 3.0


def debrief_log_path() -> Path:
    return persistency.base_path() / "Logs" / "debrief.log"


class DebriefLogThread(Thread):
    """Passes on the log of one mission, and again if it is flown once more.

    DCS replaces the file at the end of every mission, so it is read as soon as possible.
    """

    def __init__(
        self,
        callback: Callable[[MissionRecord], None],
        roster: MissionRoster,
        mission_written_at: float,
        path: Path | None = None,
        interval: float = POLL_INTERVAL_SECONDS,
    ) -> None:
        super().__init__(name="debrief-log", daemon=True)
        self._callback = callback
        self._roster = roster
        self._mission_written_at = mission_written_at
        self._path = path or debrief_log_path()
        self._interval = interval
        self._stopped = Event()
        self._deadline: float | None = None
        #: The time and size of the file when it was last looked at.
        self._seen: tuple[float, int] | None = None
        self._done: tuple[float, int] | None = None

    def stop(self) -> None:
        self._stopped.set()

    def stop_after(self, seconds: float) -> None:
        """DCS can write the log a little after the results were accepted."""
        self._deadline = monotonic() + seconds

    def run(self) -> None:
        while not self._stopped.wait(self._interval):
            try:
                self.check()
            except Exception:
                logging.exception("Could not use debrief.log")
            if self._deadline is not None and monotonic() > self._deadline:
                return

    def check(self) -> None:
        try:
            stat = self._path.stat()
        except OSError:
            return
        state = (stat.st_mtime, stat.st_size)
        if state == self._done or stat.st_mtime < self._mission_written_at:
            return
        if state != self._seen:
            # DCS may still be writing it.
            self._seen = state
            return
        try:
            # Names may hold anything, also half a letter.
            text = self._path.read_text(encoding="utf-8", errors="replace")
        except OSError as ex:
            logging.debug("debrief.log can't be read now: %s", ex)
            return
        self._done = state
        try:
            log = DebriefLog.from_text(text)
        except DebriefLogError as ex:
            logging.warning("debrief.log can't be used: %s", ex)
            return
        reason = self._roster.reason_against(log, self._mission_written_at)
        if reason is not None:
            logging.info("debrief.log is about another mission: %s", reason)
            return
        record = MissionRecord(log, self._roster)
        logging.info("Read debrief.log: %s", record)
        if not self._stopped.is_set():
            self._callback(record)
