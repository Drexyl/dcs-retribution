"""How knowledge gets worse as it gets older."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from game.data.groups import GroupTask
from game.settings.fog import FogOfWar
from game.theater.theatergroundobject import (
    BuildingGroundObject,
    CoastalSiteGroundObject,
    EwrGroundObject,
    MotorpoolGroundObject,
    NavalGroundObject,
)
from .report import IntelLevel

if TYPE_CHECKING:
    from game.settings import Settings
    from game.theater import TheaterGroundObject


@dataclass(frozen=True)
class Ageing:
    turns_per_level: int
    #: Age alone never makes knowledge worse than this.
    lowest: IntelLevel


SHIPS = Ageing(1, IntelLevel.UNKNOWN)
MOBILE = Ageing(2, IntelLevel.UNKNOWN)
#: Sites that take a long time to pack up.
HEAVY = Ageing(4, IntelLevel.SUSPECTED)
#: Buildings stay where they are, but may be damaged or repaired.
FIXED = Ageing(6, IntelLevel.IDENTIFIED)


def ageing_of(tgo: TheaterGroundObject) -> Ageing:
    if isinstance(tgo, NavalGroundObject):
        return SHIPS
    if isinstance(tgo, (BuildingGroundObject, MotorpoolGroundObject)):
        return FIXED
    if isinstance(tgo, (CoastalSiteGroundObject, EwrGroundObject)):
        return HEAVY
    if tgo.task is GroupTask.LORAD:
        return HEAVY
    return MOBILE


def level_after(
    level: IntelLevel, age: int, tgo: TheaterGroundObject, settings: Settings
) -> IntelLevel:
    if settings.fog_of_war is FogOfWar.SIMPLE:
        if level < IntelLevel.LOCATED or age >= settings.intel_lifetime:
            return IntelLevel.UNKNOWN
        return IntelLevel.ASSESSED
    if age <= 0:
        return level
    ageing = ageing_of(tgo)
    turns_per_level = max(
        1, round(ageing.turns_per_level * settings.intel_ageing.value)
    )
    if ageing is SHIPS:
        # A ship can be anywhere by the next turn.
        level = min(level, IntelLevel.LOCATED)
    aged = IntelLevel(max(0, level - age // turns_per_level))
    return max(aged, min(level, ageing.lowest))
