"""Watches for live data from DCS."""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path
from threading import Event, Thread
from time import monotonic

from .picture import LivePicture

#: Beside state.json, in the folder that the app runs in.
LIVE_FILE = Path("live.json")

POLL_INTERVAL_SECONDS = 1.0

#: DCS writes every few seconds. After this long it is paused, or not running.
SILENCE_SECONDS = 30.0


class LiveDataThread(Thread):
    """Passes on each new picture, on this thread, until it is stopped."""

    def __init__(
        self,
        callback: Callable[[LivePicture], None],
        on_silence: Callable[[], None],
        mission_id: str,
        mission_written_at: float,
        path: Path = LIVE_FILE,
        interval: float = POLL_INTERVAL_SECONDS,
        silence: float = SILENCE_SECONDS,
    ) -> None:
        super().__init__(name="live-data", daemon=True)
        self._callback = callback
        self._on_silence = on_silence
        self._mission_id = mission_id
        self._path = path
        self._interval = interval
        self._silence = silence
        #: When the last picture came, until its silence was reported.
        self._heard_at: float | None = None
        self._stopped = Event()
        # Anything older is from an earlier mission.
        self._last_modified = mission_written_at

    def stop(self) -> None:
        self._stopped.set()

    def run(self) -> None:
        while not self._stopped.wait(self._interval):
            try:
                self.check()
            except Exception:
                logging.exception("Could not use the live data of the mission")

    def check(self) -> None:
        if self._heard_at is not None and monotonic() - self._heard_at > self._silence:
            self._heard_at = None
            self._on_silence()
        try:
            modified = self._path.stat().st_mtime
            if modified <= self._last_modified:
                return
            # Names may hold anything, also half a letter.
            text = self._path.read_text(encoding="utf-8", errors="replace")
            picture = LivePicture.from_json(text)
        except (OSError, ValueError) as ex:
            # Usually DCS is just writing it.
            logging.debug("Live data can't be read now: %s", ex)
            return
        self._last_modified = modified
        # A server can still be running an earlier mission.
        if picture.mission_id == self._mission_id and not self._stopped.is_set():
            self._heard_at = monotonic()
            self._callback(picture)
