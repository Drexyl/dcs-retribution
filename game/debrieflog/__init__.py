"""What DCS itself writes down about a mission, in Logs/debrief.log.

It tells who fired what at whom, which state.json doesn't. The campaign's results never
depend on it: the file is there only if DCS runs on this PC.
"""

from .attacks import Attack, Struck
from .events import (
    DebriefLog,
    Deed,
    GunBurst,
    Hit,
    Incident,
    IncidentKind,
    Kill,
    Party,
    Shot,
    UnitClass,
)
from .luatable import DebriefLogError
from .record import Loss, MissionRecord
from .roster import MissionRoster, RosterEntry
from .watcher import DebriefLogThread, debrief_log_path

__all__ = [
    "Attack",
    "DebriefLog",
    "DebriefLogError",
    "DebriefLogThread",
    "Deed",
    "GunBurst",
    "Hit",
    "Incident",
    "IncidentKind",
    "Kill",
    "Loss",
    "MissionRecord",
    "MissionRoster",
    "Party",
    "RosterEntry",
    "Shot",
    "Struck",
    "UnitClass",
    "debrief_log_path",
]
