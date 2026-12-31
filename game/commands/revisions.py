"""Version numbers that stop two people overwriting each other's edits.

Every published change gives the affected objects a new revision. A client sends back
the revision it was looking at with each edit, and an edit based on an older one is
refused. Revisions are not saved; loading a game or starting a turn makes all earlier
ones stale.
"""

from __future__ import annotations

import time
from threading import Lock
from typing import TYPE_CHECKING
from uuid import UUID

if TYPE_CHECKING:
    from game.sim import GameUpdateEvents


class RevisionTracker:
    def __init__(self) -> None:
        self._lock = Lock()
        # Starting from the clock keeps revisions from a previous run stale.
        self._epoch = int(time.time())
        self._counts: dict[UUID, int] = {}

    def of(self, object_id: UUID) -> str:
        """Read this before reading the object's data, never after.

        That way a simultaneous change can only make fresh data look stale, which is
        harmless, and not the other way around.
        """
        with self._lock:
            return f"{self._epoch}.{self._counts.get(object_id, 0)}"

    def record(self, events: GameUpdateEvents) -> None:
        changed = {
            *(f.id for f in events.updated_flights),
            *(t.id for t in events.updated_tgos),
            *(c.id for c in events.updated_control_points),
            *events.updated_packages,
            *events.updated_squadrons,
        }
        reset = (
            events.new_turn
            or events.game_unloaded
            or events.reset_on_map_center is not None
        )
        with self._lock:
            if reset:
                self._epoch += 1
                self._counts.clear()
            for object_id in changed:
                self._counts[object_id] = self._counts.get(object_id, 0) + 1


REVISIONS = RevisionTracker()
