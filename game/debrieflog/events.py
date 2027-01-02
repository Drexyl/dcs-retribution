"""The events of debrief.log that matter to a campaign."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from math import isfinite
from typing import Any, TypeVar

from game.theater.player import Player
from .luatable import DebriefLogError, LuaTable, read_globals

T = TypeVar("T")

SIDES = {0: Player.NEUTRAL, 1: Player.RED, 2: Player.BLUE}


class UnitClass(Enum):
    """What kind of thing fired or was hit, by the first level of DCS's types.

    This tells air to air from air to ground without lists of weapons, which would need
    an entry for each variant in the game and in every mod.
    """

    UNKNOWN = 0
    AIR = 1
    GROUND = 2
    SHIP = 3
    #: Such as a missile that was shot down.
    WEAPON = 4
    #: Also airfields and parts of the map.
    STRUCTURE = 5


class IncidentKind(Enum):
    STARTUP = "engine startup"
    TAKEOFF = "takeoff"
    LANDING = "land"
    SHUTDOWN = "engine shutdown"
    #: Comes with the LSO's grade.
    TRAP = "landing quality mark"
    CRASH = "crash"
    EJECTION = "eject"
    PILOT_DEAD = "pilot dead"
    DEAD = "dead"
    ABORT = "ai abort mission"
    CAPTURE = "base captured"


@dataclass(frozen=True)
class Party:
    """Somebody or something that took part in an event."""

    #: Different for everything that existed, also if it came back with the same name.
    object_id: int | None
    #: From the mission file. Scripts' units have high ones that no campaign knows.
    unit_id: int | None
    side: Player | None
    unit_class: UnitClass
    #: DCS's id of its type. Empty for pilots who ejected.
    type_id: str
    #: The name of the player who flew or drove it.
    player: str | None


@dataclass(frozen=True)
class Deed:
    """Something done with a weapon."""

    event_id: int | None
    #: Seconds since the mission started.
    time: float
    #: Unknown if DCS lost track of who did it.
    actor: Party | None
    #: As DCS calls it, such as "GBU-31(V)3/B".
    weapon: str | None
    target: Party | None

    @property
    def is_friendly_fire(self) -> bool:
        return (
            self.actor is not None
            and self.target is not None
            and self.actor.side is not None
            and self.actor.side is self.target.side
            and self.actor.object_id != self.target.object_id
        )


@dataclass(frozen=True)
class Shot(Deed):
    """A missile, bomb, rocket or shell that was fired. The target may be unknown."""


@dataclass(frozen=True)
class Hit(Deed):
    #: Of the shot, which DCS knows for guided weapons.
    cause: int | None


@dataclass(frozen=True)
class Kill(Deed):
    #: Of the hit.
    cause: int | None


@dataclass(frozen=True)
class GunBurst(Deed):
    """Gunfire. Its hits don't refer to it."""

    rounds: int


@dataclass(frozen=True)
class Incident:
    kind: IncidentKind
    time: float
    who: Party
    place: str | None
    comment: str | None


@dataclass(frozen=True)
class DebriefLog:
    """Everything is in the order in which it happened."""

    mission_path: str
    #: When the mission file was written, or loaded, in seconds since 1970.
    mission_file_mark: float | None
    #: The mission's start in seconds since midnight.
    start_clock: float | None
    #: Seconds.
    duration: float
    shots: tuple[Shot, ...]
    bursts: tuple[GunBurst, ...]
    hits: tuple[Hit, ...]
    kills: tuple[Kill, ...]
    incidents: tuple[Incident, ...]

    @classmethod
    def from_text(cls, text: str) -> DebriefLog:
        """Raises DebriefLogError, also if DCS hasn't finished writing the file."""
        data = read_globals(
            text,
            frozenset(
                {"mission_file_path", "mission_file_mark", "mission_time", "events"}
            ),
        )
        events = data.get("events")
        if not isinstance(events, dict):
            raise DebriefLogError("There are no events")
        return _Collector().collect(data, events)


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if isfinite(value) else None


def _id(value: Any) -> int | None:
    """Unit ids are written as text. Zero means none."""
    if isinstance(value, str):
        return int(value) or None if value.isascii() and value.isdecimal() else None
    number = _number(value)
    return None if number is None else int(number) or None


def _text(value: Any) -> str | None:
    return value.strip() or None if isinstance(value, str) else None


def _side(value: Any) -> Player | None:
    number = _number(value)
    return None if number is None else SIDES.get(int(number))


def _class(value: Any) -> UnitClass:
    try:
        return UnitClass(value)
    except ValueError:
        return UnitClass.UNKNOWN


def _party(event: LuaTable, role: str) -> Party | None:
    """The role is either "initiator" or "target"."""
    object_id = _id(event.get(f"{role}_object_id"))
    type_id = _text(event.get(f"{role}_unit_type")) or ""
    if object_id is None and type_id in ("", "point"):
        # Nothing, or a place that was aimed at.
        return None
    # The AI's pilots are all named after their aircraft.
    pilot = _text(event.get(f"{role}PilotName"))
    return Party(
        object_id,
        _id(event.get(f"{role}MissionID")),
        _side(event.get(f"{role}_coalition")),
        _class(event.get(f"{role}_ws_type1")),
        type_id,
        pilot if pilot != type_id and type_id else None,
    )


def _time(event: LuaTable) -> float:
    time = _number(event.get("t"))
    if time is None:
        raise DebriefLogError("An event has no time")
    return time


class _Collector:
    def __init__(self) -> None:
        self._shots: list[Shot] = []
        self._bursts: list[GunBurst] = []
        self._hits: list[Hit] = []
        self._kills: list[Kill] = []
        self._incidents: list[Incident] = []
        #: Gunfire that hasn't ended, by who fires which gun.
        self._firing: dict[tuple[Any, Any], GunBurst] = {}

    def collect(self, data: dict[str, Any], events: LuaTable) -> DebriefLog:
        start_clock = None
        end = _number(data.get("mission_time")) or 0.0
        for event in events.values():
            try:
                end = max(end, _time(event))
                if event.get("type") == "mission start":
                    start_clock = _number(event.get("ta"))
                self._add(event)
            except (DebriefLogError, AttributeError, TypeError, ValueError) as ex:
                # One odd entry must not hide the others.
                logging.debug("Skipped an entry of debrief.log: %s", ex)
        for burst in self._firing.values():
            self._bursts.append(burst)
        by_time: Callable[[Any], float] = lambda entry: entry.time
        return DebriefLog(
            _text(data.get("mission_file_path")) or "",
            _number(data.get("mission_file_mark")),
            start_clock,
            end,
            # Sorting keeps the order of what happened at the same time.
            tuple(sorted(self._shots, key=by_time)),
            tuple(sorted(self._bursts, key=by_time)),
            tuple(sorted(self._hits, key=by_time)),
            tuple(sorted(self._kills, key=by_time)),
            tuple(sorted(self._incidents, key=by_time)),
        )

    def _add(self, event: LuaTable) -> None:
        kind = event.get("type")
        time = _time(event)
        actor = _party(event, "initiator")
        deed = (
            _id(event.get("event_id")),
            time,
            actor,
            _text(event.get("weapon")),
            _party(event, "target"),
        )
        cause = _id(event.get("linked_event_id"))
        if kind == "shot":
            self._shots.append(Shot(*deed))
        elif kind == "hit":
            self._hits.append(Hit(*deed, cause))
        elif kind == "kill":
            self._kills.append(Kill(*deed, cause))
        elif kind in ("start shooting", "end shooting"):
            self._shoot(GunBurst(*deed, rounds=0), event)
        elif actor is not None:
            try:
                incident = IncidentKind(kind)
            except ValueError:
                # Scores, for example, which only repeat the kills.
                return
            place = _text(event.get("placeDisplayName")) or _text(event.get("place"))
            self._incidents.append(
                Incident(incident, time, actor, place, _text(event.get("comment")))
            )

    def _shoot(self, burst: GunBurst, event: LuaTable) -> None:
        key = (burst.actor and burst.actor.object_id, burst.weapon)
        started = self._firing.pop(key, None)
        if event["type"] == "start shooting":
            if started is not None:
                self._bursts.append(started)
            self._firing[key] = burst
            return
        first = started or burst
        rounds = _number(event.get("ammo_consumption")) or 0
        self._bursts.append(
            GunBurst(
                first.event_id,
                first.time,
                first.actor,
                first.weapon,
                first.target,
                max(0, int(rounds)),
            )
        )
