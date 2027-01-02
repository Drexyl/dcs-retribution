"""The contents of live.json, which reckoning_live.lua describes."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from enum import Enum
from math import isfinite
from typing import Any, TypeVar

from game.theater.player import Player

VERSION = 1

#: No map is this big, and positions far outside of one have no latitude.
FARTHEST_METERS = 5_000_000

T = TypeVar("T")


class LiveFileError(ValueError):
    """The file isn't live data that this version can use."""


class LiveUnitKind(Enum):
    PLANE = "plane"
    HELICOPTER = "helicopter"
    VEHICLE = "vehicle"
    SHIP = "ship"
    BUILDING = "building"


KINDS = {
    -1: LiveUnitKind.BUILDING,
    0: LiveUnitKind.PLANE,
    1: LiveUnitKind.HELICOPTER,
    2: LiveUnitKind.VEHICLE,
    3: LiveUnitKind.SHIP,
}
SIDES = {0: Player.NEUTRAL, 1: Player.RED, 2: Player.BLUE}


class EnemyKnowledge(Enum):
    """What the other side's sensors know about a unit at the moment."""

    NOTHING = 0
    DETECTED = 1
    RECOGNIZED = 2


@dataclass(frozen=True)
class LiveUnit:
    #: Its name in the mission, which the unit map knows.
    name: str
    #: DCS's id of its type.
    type_id: str
    side: Player
    kind: LiveUnitKind
    x: float
    y: float
    altitude_m: float
    #: From the map's north, which isn't quite the real one.
    heading: float
    speed_mps: float
    in_air: bool
    is_player: bool
    enemy_knowledge: EnemyKnowledge


@dataclass(frozen=True)
class LiveLoss:
    #: Seconds since the mission started.
    time: float
    name: str
    type_id: str
    side: Player
    kind: LiveUnitKind
    x: float
    y: float
    killer: str | None
    killer_side: Player | None
    enemy_knowledge: EnemyKnowledge


def _number(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise LiveFileError(f"Not a number: {value!r}")
    if not isfinite(value):
        raise LiveFileError("A number is out of range")
    return float(value)


def _coordinate(value: Any) -> float:
    number = _number(value)
    if abs(number) > FARTHEST_METERS:
        raise LiveFileError("A position is off the map")
    return number


@dataclass(frozen=True)
class LivePicture:
    #: UnitMap.mission_id of the mission that it is about.
    mission_id: str
    #: Seconds since the mission started.
    time: float
    #: Seconds since midnight, in the mission.
    clock: float
    ended: bool
    units: tuple[LiveUnit, ...]
    losses: tuple[LiveLoss, ...]

    @classmethod
    def from_json(cls, text: str) -> LivePicture:
        """Raises LiveFileError, also if DCS hasn't finished writing the file."""
        try:
            return cls._from_data(json.loads(text))
        except LiveFileError:
            raise
        except (ValueError, TypeError, KeyError, AttributeError) as ex:
            raise LiveFileError(str(ex)) from ex

    @classmethod
    def _from_data(cls, data: dict[str, Any]) -> LivePicture:
        if data["version"] != VERSION:
            raise LiveFileError(f"Unknown version {data['version']!r}")
        return cls(
            str(data["mission"]),
            _number(data["time"]),
            _number(data["clock"]),
            data["ended"] is True,
            tuple(cls._usable(cls._unit, data["units"])),
            tuple(cls._usable(cls._loss, data["losses"])),
        )

    @staticmethod
    def _usable(read: Callable[[list[Any]], T], rows: list[Any]) -> Iterator[T]:
        for row in rows:
            try:
                yield read(row)
            except (ValueError, TypeError, KeyError) as ex:
                # One odd unit must not hide all the others.
                logging.debug("Live data has an unusable entry %r: %s", row, ex)

    @staticmethod
    def _unit(data: list[Any]) -> LiveUnit:
        name, type_id, side, kind, x, y, alt, heading, speed, air, player, known = data
        return LiveUnit(
            str(name),
            str(type_id),
            SIDES[side],
            KINDS[kind],
            _coordinate(x),
            _coordinate(y),
            _number(alt),
            _number(heading),
            _number(speed),
            air is True,
            player is True,
            EnemyKnowledge(known),
        )

    @staticmethod
    def _loss(data: list[Any]) -> LiveLoss:
        time, name, type_id, side, kind, x, y, killer, killer_side, known = data
        return LiveLoss(
            _number(time),
            str(name),
            str(type_id),
            SIDES[side],
            KINDS[kind],
            _coordinate(x),
            _coordinate(y),
            None if killer is None else str(killer),
            None if killer_side is None else SIDES[killer_side],
            EnemyKnowledge(known),
        )
