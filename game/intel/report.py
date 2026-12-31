"""Dated snapshots of enemy sites and bases.

Everything here is saved with the campaign. Reports never point at campaign objects,
so what a side was told can't change behind its back when the site does.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum, IntEnum


class IntelLevel(IntEnum):
    UNKNOWN = 0
    #: Something of a general kind is somewhere in an area.
    SUSPECTED = 1
    #: Its exact position is known, but not what is there.
    LOCATED = 2
    #: What is there is known, but not how damaged it is.
    IDENTIFIED = 3
    #: The damage is known too.
    ASSESSED = 4

    @property
    def label(self) -> str:
        return self.name.capitalize()


class IntelSource(Enum):
    PREWAR = "Pre-war intelligence"
    PILOT = "Pilot report"
    RADAR = "Radar tracks"
    ELINT = "Electronic intelligence"
    GROUND = "Troops in contact"
    DRONE = "Drone"
    SPECIAL_FORCES = "Special forces"
    PRISONER = "Captured pilot"
    CAPTURED_BASE = "Captured base"
    PHOTO = "Reconnaissance photos"


@dataclass(frozen=True)
class KnownUnit:
    id: int
    name: str
    alive: bool


@dataclass(frozen=True)
class IntelReport:
    #: The turn that the information was fresh on.
    turn: int
    level: IntelLevel
    source: IntelSource
    #: Where it was.
    x: float
    y: float
    #: The middle of the area that is shown while the site is only suspected. Chosen
    #: once, because averaging several would give the position away.
    area_x: float
    area_y: float
    area_radius: float
    #: What was last seen there. Must not be shown below IDENTIFIED, but is kept so that
    #: a worse look doesn't make a side forget the damage that it did.
    units: tuple[KnownUnit, ...] = ()
    #: Only filled in from IDENTIFIED. In meters, one per group.
    threat_ranges: tuple[float, ...] = ()
    radar_threat_ranges: tuple[float, ...] = ()
    detection_ranges: tuple[float, ...] = ()

    @property
    def was_destroyed(self) -> bool:
        return bool(self.units) and not any(u.alive for u in self.units)


@dataclass(frozen=True)
class BaseReport:
    """What was seen at an enemy base."""

    turn: int
    source: IntelSource
    #: By display name.
    aircraft: tuple[tuple[str, int], ...]
    vehicles: tuple[tuple[str, int], ...]

    @property
    def aircraft_count(self) -> int:
        return sum(count for _, count in self.aircraft)
