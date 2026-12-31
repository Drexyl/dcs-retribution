"""The one place that says what a side knows about something.

Anything shown to people, or planned on their behalf, must go through knowledge_of
rather than reading an enemy site directly.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from dcs import Point

from game.settings.fog import FogOfWar
from game.sidc import (
    Entity,
    LandInstallationEntity,
    LandUnitEntity,
    SeaSurfaceEntity,
    Status,
    SymbolIdentificationCode,
    SymbolSet,
)
from game.theater.player import Player
from game.theater.theatergroundobject import (
    BuildingGroundObject,
    IadsGroundObject,
    MotorpoolGroundObject,
    NavalGroundObject,
)
from game.utils import nautical_miles
from .report import IntelLevel, IntelReport, KnownUnit

if TYPE_CHECKING:
    from game import Game
    from game.coalition import Coalition
    from game.theater import ControlPoint, MissionTarget, TheaterGroundObject
    from game.theater.theatergroup import TheaterUnit

#: What to avoid around an air defense that hasn't been identified.
ASSUMED_THREAT_RANGE = nautical_miles(15)
#: How many units to expect at a site that hasn't been identified.
ASSUMED_UNITS = 4

#: The general kinds that can be told apart from a distance: the category used by the
#: map, a description, and the symbol.
_AIR_DEFENSE = ("aa", "air defenses", SymbolSet.LAND_UNIT, LandUnitEntity.AIR_DEFENSE)
_SHIPS = (
    "ship",
    "ships",
    SymbolSet.SEA_SURFACE,
    SeaSurfaceEntity.SURFACE_COMBATANT_LINE,
)
_BUILDINGS = (
    "building",
    "installation",
    SymbolSet.LAND_INSTALLATIONS,
    LandInstallationEntity.MILITARY_INFRASTRUCTURE,
)
_GROUND_FORCES = (
    "armor",
    "ground forces",
    SymbolSet.LAND_UNIT,
    LandUnitEntity.ARMOR_ARMORED_MECHANIZED_SELF_PROPELLED_TRACKED,
)


def _kind_of(tgo: TheaterGroundObject) -> tuple[str, str, SymbolSet, Entity]:
    if isinstance(tgo, IadsGroundObject):
        return _AIR_DEFENSE
    if isinstance(tgo, NavalGroundObject):
        return _SHIPS
    if isinstance(tgo, (BuildingGroundObject, MotorpoolGroundObject)):
        return _BUILDINGS
    return _GROUND_FORCES


def general_kind(tgo: TheaterGroundObject) -> str:
    """What a site looks like from far away, such as "air defenses"."""
    return _kind_of(tgo)[1]


@dataclass(frozen=True)
class Knowledge:
    """What a side currently knows about one enemy site."""

    tgo: TheaterGroundObject
    level: IntelLevel
    report: IntelReport
    #: In turns.
    age: int

    @property
    def is_exact(self) -> bool:
        """True if the site's position is known, so that it can be attacked."""
        return self.level >= IntelLevel.LOCATED

    @property
    def is_identified(self) -> bool:
        return self.level >= IntelLevel.IDENTIFIED

    @property
    def position(self) -> Point:
        terrain = self.tgo.position._terrain
        if self.is_exact:
            return Point(self.report.x, self.report.y, terrain)
        return Point(self.report.area_x, self.report.area_y, terrain)

    @property
    def area_radius(self) -> float:
        """How far from the position it could be, in meters."""
        return 0 if self.is_exact else self.report.area_radius

    @property
    def _kind(self) -> tuple[str, str, SymbolSet, Entity]:
        return _kind_of(self.tgo)

    @property
    def category(self) -> str:
        return self.tgo.category if self.is_identified else self._kind[0]

    @property
    def name(self) -> str:
        if self.is_exact:
            if self.tgo.control_point.is_fleet and not self.is_identified:
                return f"Unidentified {self._kind[1]}"
            return self.tgo.name
        return f"Suspected {self._kind[1]}"

    @property
    def base_name(self) -> str:
        """The base that it belongs to, unless that is a fleet nobody recognized."""
        cp = self.tgo.control_point
        if not self.is_exact:
            return ""
        if cp.is_fleet:
            fleet = fleet_knowledge(cp.coalition.opponent, cp)
            if fleet is None or not fleet.is_identified:
                return ""
        return cp.name

    @property
    def units(self) -> tuple[KnownUnit, ...]:
        return self.report.units if self.is_identified else ()

    @property
    def is_destroyed(self) -> bool:
        return bool(self.units) and not any(u.alive for u in self.units)

    @property
    def was_destroyed(self) -> bool:
        """True if it was in ruins when it was last seen well, however long ago."""
        return self.report.was_destroyed

    @property
    def threat_ranges(self) -> tuple[float, ...]:
        return self.report.threat_ranges if self.is_identified else ()

    @property
    def detection_ranges(self) -> tuple[float, ...]:
        return self.report.detection_ranges if self.is_identified else ()

    @property
    def ranges_to_avoid(self) -> list[tuple[float, float]]:
        """The threat range of each group from any weapon, and from radar SAMs."""
        if self.is_identified:
            return list(zip(self.report.threat_ranges, self.report.radar_threat_ranges))
        if self.was_destroyed:
            return []
        if self.is_exact and isinstance(
            self.tgo, (IadsGroundObject, NavalGroundObject)
        ):
            return [(ASSUMED_THREAT_RANGE.meters, ASSUMED_THREAT_RANGE.meters)]
        return []

    @property
    def sidc(self) -> SymbolIdentificationCode:
        if not self.is_exact:
            status = Status.PLANNED_ANTICIPATED_SUSPECT
        elif self.is_destroyed:
            status = Status.PRESENT_DESTROYED
        elif any(not u.alive for u in self.units):
            status = Status.PRESENT_DAMAGED
        else:
            status = Status.PRESENT
        sidc = replace(self.tgo.sidc(), status=status)
        if self.is_identified:
            return sidc
        _, _, symbol_set, entity = self._kind
        return replace(sidc, symbol_set=symbol_set, entity=entity)

    @property
    def summary(self) -> str:
        """Such as "Identified, 2 turns old (Pilot report)"."""
        age = {0: "this turn", 1: "1 turn old"}.get(self.age, f"{self.age} turns old")
        return f"{self.level.label}, {age} ({self.report.source.value})"


def fog_is_on(game: Game) -> bool:
    return game.settings.fog_of_war is not FogOfWar.OFF


def sees_everything(game: Game, side: Player | None, owner: Player) -> bool:
    """True if nothing the owner has is hidden from the given side.

    None stands for somebody who may see both sides.
    """
    return side is None or owner in (side, Player.NEUTRAL) or not fog_is_on(game)


def knows_strength(game: Game, side: Player | None) -> bool:
    """True if a side can see the size of its enemy's economy and forces."""
    return side is None or not fog_is_on(game) or game.settings.enemy_strength_visible


def knowledge_of(coalition: Coalition, tgo: TheaterGroundObject) -> Knowledge | None:
    """What a side knows about an enemy site, or None if it doesn't know of it.

    Only for sites that sees_everything says the side can't simply look at.
    """
    game = coalition.game
    report = coalition.intel.sites.get(tgo.id)
    if report is None:
        return None
    level = coalition.intel.current_level(tgo, game.turn, game.settings)
    if level is IntelLevel.UNKNOWN:
        return None
    return Knowledge(tgo, level, report, max(0, game.turn - report.turn))


def site_of(target: MissionTarget) -> TheaterGroundObject | None:
    """The site that a side needs to know about to know where the target is."""
    from game.theater import NavalControlPoint, TheaterGroundObject

    if isinstance(target, NavalControlPoint):
        return target.find_main_tgo()
    return target if isinstance(target, TheaterGroundObject) else None


def can_target(coalition: Coalition, target: MissionTarget) -> bool:
    """True if the side knows exactly where something is.

    Flight plans are drawn to the real position, so anything else would be given away
    by planning a mission against it.
    """
    tgo = site_of(target)
    if tgo is None or sees_everything(
        coalition.game, coalition.player, tgo.control_point.captured
    ):
        return True
    known = knowledge_of(coalition, tgo)
    return known is not None and known.is_exact


def known_name(coalition: Coalition, target: MissionTarget) -> str:
    """What the side calls a target. An enemy fleet is only named once recognized."""
    tgo = site_of(target)
    if tgo is None or sees_everything(
        coalition.game, coalition.player, tgo.control_point.captured
    ):
        return target.name
    known = knowledge_of(coalition, tgo)
    if known is None:
        return "Unidentified target"
    return target.name if known.is_identified else known.name


def seems_dead(coalition: Coalition, tgo: TheaterGroundObject) -> bool:
    """True if, as far as the side knows, there is nothing left to attack."""
    if sees_everything(coalition.game, coalition.player, tgo.control_point.captured):
        return tgo.is_dead
    known = knowledge_of(coalition, tgo)
    return known is not None and known.was_destroyed


def planner_is_limited(coalition: Coalition) -> bool:
    """True if missions planned automatically may only use what the side knows."""
    return fog_is_on(coalition.game) and coalition.game.settings.intel_limits_planner


def expected_units(coalition: Coalition, tgo: TheaterGroundObject) -> int:
    """How many units the planner must expect at a site it wants to attack."""
    if not planner_is_limited(coalition) or sees_everything(
        coalition.game, coalition.player, tgo.control_point.captured
    ):
        return tgo.alive_unit_count
    known = knowledge_of(coalition, tgo)
    alive = 0 if known is None else sum(u.alive for u in known.units)
    return alive or ASSUMED_UNITS


def fleet_knowledge(coalition: Coalition, cp: ControlPoint) -> Knowledge | None:
    tgo = site_of(cp)
    return None if tgo is None else knowledge_of(coalition, tgo)


def is_known(game: Game, side: Player | None, target: MissionTarget) -> bool:
    """True if a side has any idea that something exists."""
    tgo = site_of(target)
    if tgo is None or sees_everything(game, side, tgo.control_point.captured):
        return True
    assert side is not None
    return knowledge_of(game.coalition_for(side), tgo) is not None


def enemy_knowledge(tgo: TheaterGroundObject) -> Knowledge | None:
    """What the other side knows about a site. Only for games with fog of war."""
    owner = tgo.control_point.coalition
    return knowledge_of(owner.opponent, tgo)


def is_hidden_from_enemy(tgo: TheaterGroundObject) -> bool:
    """True if the other side couldn't say what is at a site."""
    owner = tgo.control_point.coalition
    if owner.player is Player.NEUTRAL or not fog_is_on(owner.game):
        return False
    known = enemy_knowledge(tgo)
    return known is None or not known.is_identified


def known_targets(coalition: Coalition, target: MissionTarget) -> list[TheaterUnit]:
    """The units at a target that the side has a reason to aim at.

    That includes units that were destroyed without the side noticing.
    """
    tgo = site_of(target)
    if tgo is None or sees_everything(
        coalition.game, coalition.player, tgo.control_point.captured
    ):
        return target.strike_targets
    known = knowledge_of(coalition, tgo)
    if known is None:
        return []
    alive = {u.id for u in known.units if u.alive}
    return [u for u in tgo.units if u.id in alive]


def knows_composition(coalition: Coalition, target: MissionTarget) -> bool:
    tgo = site_of(target)
    if tgo is None or sees_everything(
        coalition.game, coalition.player, tgo.control_point.captured
    ):
        return True
    known = knowledge_of(coalition, tgo)
    return known is not None and known.is_identified
