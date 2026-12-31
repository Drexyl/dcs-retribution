"""One side's collection of reports."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Any, TYPE_CHECKING
from uuid import UUID

from game.settings.fog import FogOfWar
from game.theater.theatergroundobject import MotorpoolGroundObject
from game.utils import nautical_miles
from .ageing import level_after
from .report import BaseReport, IntelLevel, IntelReport, IntelSource, KnownUnit
from .teams import ObservationTeam

if TYPE_CHECKING:
    from game.settings import Settings
    from game.theater import ControlPoint, TheaterGroundObject

MIN_AREA_RADIUS = nautical_miles(6)
MAX_AREA_RADIUS = nautical_miles(12)


@dataclass
class IntelStore:
    sites: dict[UUID, IntelReport] = field(default_factory=dict)
    bases: dict[UUID, BaseReport] = field(default_factory=dict)
    #: False until the side was given its starting intelligence.
    started: bool = False
    teams: list[ObservationTeam] = field(default_factory=list)

    def __setstate__(self, state: dict[str, Any]) -> None:
        state.setdefault("teams", [])
        self.__dict__.update(state)

    def current_level(
        self, tgo: TheaterGroundObject, turn: int, settings: Settings
    ) -> IntelLevel:
        report = self.sites.get(tgo.id)
        if report is None:
            return IntelLevel.UNKNOWN
        return level_after(report.level, turn - report.turn, tgo, settings)

    def observe(
        self,
        tgo: TheaterGroundObject,
        level: IntelLevel,
        source: IntelSource,
        turn: int,
        settings: Settings,
    ) -> None:
        """Files a report, unless what is already known is better."""
        if not any(tgo.units) and not isinstance(tgo, MotorpoolGroundObject):
            # The site was removed. A good look shows that there is nothing left.
            if level >= IntelLevel.LOCATED:
                self.sites.pop(tgo.id, None)
            return
        if settings.fog_of_war is FogOfWar.SIMPLE and level >= IntelLevel.LOCATED:
            level = IntelLevel.ASSESSED
        old = self.sites.get(tgo.id)
        # A site that is transmitting isn't in ruins, however good that report was.
        repaired = (
            old is not None
            and old.was_destroyed
            and source is IntelSource.ELINT
            and level >= IntelLevel.LOCATED
        )
        if level < self.current_level(tgo, turn, settings) and not repaired:
            return
        self.sites[tgo.id] = self._report(tgo, level, source, turn)

    def _report(
        self,
        tgo: TheaterGroundObject,
        level: IntelLevel,
        source: IntelSource,
        turn: int,
    ) -> IntelReport:
        old = self.sites.get(tgo.id)
        x, y = tgo.position.x, tgo.position.y
        if old is not None and math.hypot(old.x - x, old.y - y) < 1:
            area = (old.area_x, old.area_y, old.area_radius)
        else:
            area = _area_around(x, y)
        if level < IntelLevel.IDENTIFIED or isinstance(tgo, MotorpoolGroundObject):
            # What is parked in a motorpool is the enemy's reserve.
            seen = old.units if old is not None else ()
            if old is not None and old.was_destroyed and source is IntelSource.ELINT:
                seen = ()
            return IntelReport(turn, level, source, x, y, *area, units=seen)

        # Without an assessment, only the damage that was already known is believed.
        known_dead = {u.id for u in old.units if not u.alive} if old else set()
        units = []
        for unit in tgo.units:
            alive = unit.alive or (
                level < IntelLevel.ASSESSED and unit.id not in known_dead
            )
            units.append(KnownUnit(unit.id, unit.type_name, alive))
        working = {u.id for u in units if u.alive}
        return IntelReport(
            turn,
            level,
            source,
            x,
            y,
            *area,
            units=tuple(units),
            threat_ranges=tuple(
                g.max_threat_range(working=working).meters for g in tgo.groups
            ),
            radar_threat_ranges=tuple(
                g.max_threat_range(radar_only=True, working=working).meters
                for g in tgo.groups
            ),
            detection_ranges=tuple(
                g.max_detection_range(working=working).meters for g in tgo.groups
            ),
        )

    def observe_base(self, cp: ControlPoint, source: IntelSource, turn: int) -> None:
        aircraft: dict[str, int] = {}
        for squadron in cp.squadrons:
            if squadron.owned_aircraft > 0:
                name = squadron.aircraft.display_name
                aircraft[name] = aircraft.get(name, 0) + squadron.owned_aircraft
        vehicles = {t.display_name: n for t, n in cp.base.armor.items() if n > 0}
        self.bases[cp.id] = BaseReport(
            turn,
            source,
            tuple(sorted(aircraft.items())),
            tuple(sorted(vehicles.items())),
        )


def _area_around(x: float, y: float) -> tuple[float, float, float]:
    """Returns the middle and radius of a random circle containing a point."""
    radius = random.uniform(MIN_AREA_RADIUS.meters, MAX_AREA_RADIUS.meters)
    # The square root spreads the site evenly over the circle.
    distance = radius * math.sqrt(random.random())
    bearing = random.uniform(0, 2 * math.pi)
    return (
        x + distance * math.cos(bearing),
        y + distance * math.sin(bearing),
        radius,
    )
