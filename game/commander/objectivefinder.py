from __future__ import annotations

import itertools
import math
import operator
from collections.abc import Iterable, Iterator
from random import randint
from typing import TYPE_CHECKING, TypeVar

from game.ato.flighttype import FlightType
from game.ato.closestairfields import ClosestAirfields, ObjectiveDistanceCache
from game.theater import (
    Airfield,
    ControlPoint,
    Fob,
    FrontLine,
    MissionTarget,
    OffMapSpawn,
    ParkingType,
    NavalControlPoint,
    Player,
    TheaterGroundObject,
)
from game.ground_forces.ai_ground_planner import reserve_armor_for
from game.intel import IntelLevel, knowledge_of
from game.intel.knowledge import (
    knows_composition,
    can_target,
    fog_is_on,
    planner_is_limited,
    seems_dead,
)
from game.intel.photos import CAMERA_RANGE
from game.intel.searcharea import SearchArea
from game.squadrons.downedpilot import DownedPilot
from game.theater.theatergroundobject import (
    BuildingGroundObject,
    IadsGroundObject,
    MotorpoolGroundObject,
    NavalGroundObject,
    IadsBuildingGroundObject,
    MissileSiteGroundObject,
)
from game.utils import meters, nautical_miles

if TYPE_CHECKING:
    from game import Game
    from game.transfers import CargoShip, Convoy

#: How many places are considered for reconnaissance.
MAX_RECON_TARGETS = 10
#: Pictures older than this many turns are worth taking again.
OLD_PICTURES = 2

MissionTargetType = TypeVar("MissionTargetType", bound=MissionTarget)


class ObjectiveFinder:
    """Identifies potential objectives for the mission planner."""

    def __init__(self, game: Game, is_player: Player) -> None:
        self.game = game
        self.is_player = is_player
        self.coalition = game.coalition_for(is_player)
        self.limited = planner_is_limited(self.coalition)

    def knows(self, target: MissionTarget) -> bool:
        """True if the planner may use this target."""
        return not self.limited or can_target(self.coalition, target)

    def can_attack(self, tgo: TheaterGroundObject) -> bool:
        """True if the planner may attack a site, and has a reason to."""
        if self.limited:
            return self.knows(tgo) and not seems_dead(self.coalition, tgo)
        return not tgo.is_dead

    def enemy_air_defenses(self) -> Iterator[IadsGroundObject]:
        """Iterates over all enemy SAM sites."""
        for cp in self.enemy_control_points():
            for ground_object in cp.ground_objects:
                if isinstance(ground_object, IadsGroundObject) and self.can_attack(
                    ground_object
                ):
                    yield ground_object

    def enemy_ships(self) -> Iterator[NavalGroundObject]:
        for cp in self.enemy_control_points():
            for ground_object in cp.ground_objects:
                if not isinstance(ground_object, NavalGroundObject):
                    continue

                if not self.can_attack(ground_object):
                    continue

                yield ground_object

    def threatening_ships(self) -> Iterator[NavalGroundObject]:
        """Iterates over enemy ships near friendly control points.

        Groups are sorted by their closest proximity to any friendly control
        point (airfield or fleet).
        """
        return self._targets_by_range(self.enemy_ships())

    def _targets_by_range(
        self, targets: Iterable[MissionTargetType]
    ) -> Iterator[MissionTargetType]:
        target_ranges: list[tuple[MissionTargetType, float]] = []
        for target in targets:
            ranges: list[float] = []
            for cp in self.friendly_control_points():
                ranges.append(target.distance_to(cp))
            target_ranges.append((target, min(ranges)))

        target_ranges = sorted(target_ranges, key=operator.itemgetter(1))
        for target, _range in target_ranges:
            yield target

    def strike_targets(self) -> Iterator[BuildingGroundObject]:
        """Iterates over enemy strike targets.

        Targets are sorted by their closest proximity to any friendly control
        point (airfield or fleet).
        """
        targets: list[tuple[BuildingGroundObject, float]] = []
        # Building objectives are made of several individual TGOs (one per
        # building).
        found_targets: set[str] = set()
        for enemy_cp in self.enemy_control_points():
            for ground_object in enemy_cp.ground_objects:
                # TODO: Reuse ground_object.mission_types.
                # The mission types for ground objects are currently not
                # accurate because we include things like strike and BAI for all
                # targets since they have different planning behavior (waypoint
                # generation is better for players with strike when the targets
                # are stationary, AI behavior against weaker air defenses is
                # better with BAI), so that's not a useful filter. Once we have
                # better control over planning profiles and target dependent
                # loadouts we can clean this up.
                if not isinstance(ground_object, BuildingGroundObject):
                    # Other group types (like ships, SAMs, battle positions, etc) have better
                    # suited mission types like anti-ship, DEAD, and BAI.
                    continue

                if isinstance(enemy_cp, Fob) and ground_object.is_control_point:
                    # This is the FOB structure itself. Can't be repaired or
                    # targeted by the player, so shouldn't be targetable by the
                    # AI.
                    continue

                if isinstance(
                    ground_object, IadsBuildingGroundObject
                ) and not self.game.settings.plugin_option("skynetiads"):
                    # Prevent strike targets on IADS Buildings when skynet features
                    # are disabled as they do not serve any purpose
                    continue

                if not self.can_attack(ground_object):
                    continue
                if ground_object.name in found_targets:
                    continue
                ranges: list[float] = []
                for friendly_cp in self.friendly_control_points():
                    ranges.append(ground_object.distance_to(friendly_cp))
                targets.append((ground_object, min(ranges)))
                found_targets.add(ground_object.name)
        targets = sorted(targets, key=operator.itemgetter(1))
        for target, _range in targets:
            yield target

    def motorpool_targets(self) -> dict[MotorpoolGroundObject, int]:
        """Maps each enemy motorpool depot worth striking this turn to its
        projected unit count.

        A motorpool is a target only when it will actually render reserve armor,
        so membership is gated on the per-TGO shared-cap projection plus the
        motorpool being enabled with a positive spawn cap. Unlike
        :meth:`strike_targets`, ``is_dead`` is intentionally *not* used: the
        motorpool's groups are repopulated each mission *after* planning runs, so
        ``is_dead`` (which reads ``alive_unit_count``) reflects a stale render
        while the reserve pool is the current source of truth.

        The projection is computed once per control point and carried in the
        result so the rest of the planning pass (flight sizing, precondition
        checks) reuses the same counts instead of recomputing them per proposal.

        Targets are sorted by proximity to friendly control points, matching the
        behavior of :meth:`strike_targets`.
        """
        settings = self.game.settings
        if not settings.motorpool_enabled or settings.motorpool_spawn_cap <= 0:
            return {}
        from game.missiongenerator.motorpoolpopulator import (
            motorpools_at,
            projected_motorpool_counts,
        )

        cap = settings.motorpool_spawn_cap
        candidates: dict[MotorpoolGroundObject, int] = {}
        for enemy_cp in self.enemy_control_points():
            motorpools = motorpools_at(enemy_cp)
            projected_counts = projected_motorpool_counts(motorpools, cap)
            for motorpool in motorpools:
                count = projected_counts.get(motorpool.id, 0)
                if count > 0 and self.knows(motorpool):
                    candidates[motorpool] = count
        return {t: candidates[t] for t in self._targets_by_range(candidates)}

    def downed_pilots(self) -> Iterator[DownedPilot]:
        """Iterates over friendly downed pilots awaiting CSAR.

        Ordered by proximity to friendly control points so the closest-to-base
        pilots (the ones a rescue can most plausibly reach) are planned first.
        """
        settings = self.game.settings
        csar_on = (
            settings.csar_enabled
            if self.is_player.is_blue
            else settings.csar_enabled_red
        )
        if not csar_on:
            return
        coalition = self.game.coalition_for(self.is_player)
        yield from self._targets_by_range(list(coalition.downed_pilots))

    def front_lines(self) -> Iterator[FrontLine]:
        """Iterates over all active front lines in the theater."""
        yield from self.game.theater.conflicts()

    def vulnerable_control_points(self) -> Iterator[ControlPoint]:
        """Iterates over friendly CPs that are vulnerable to enemy CPs.

        Vulnerability is defined as any enemy CP within threat range of the
        CP.
        """
        for cp in self.friendly_control_points():
            if isinstance(cp, OffMapSpawn):
                # Off-map spawn locations don't need protection.
                continue
            if isinstance(cp, NavalControlPoint):
                yield cp  # always consider CVN/LHA as vulnerable
                continue
            airfields_in_proximity = self.closest_airfields_to(cp)
            airbase_threat_range = self.game.settings.airbase_threat_range
            if (
                self.is_player.is_red
                and randint(1, 100)
                < self.game.settings.opfor_autoplanner_aggressiveness
            ):
                # Chance that the airfield threat range will be evaluated as zero,
                # causing the OPFOR autoplanner to plan offensively
                airbase_threat_range = 0
            airfields_in_threat_range = (
                airfields_in_proximity.operational_airfields_within(
                    nautical_miles(airbase_threat_range)
                )
            )
            for airfield in airfields_in_threat_range:
                if not airfield.is_friendly(self.is_player) and self.knows(airfield):
                    yield cp
                    break

    def oca_targets(self, min_aircraft: int) -> Iterator[ControlPoint]:
        parking_type = ParkingType()
        parking_type.include_rotary_wing = True
        parking_type.include_fixed_wing = True
        parking_type.include_fixed_wing_stol = True

        airfields = []
        for control_point in self.enemy_control_points():
            if not isinstance(control_point, Airfield) and not isinstance(
                control_point, Fob
            ):
                continue
            if self.limited:
                report = self.coalition.intel.bases.get(control_point.id)
                count = 0 if report is None else report.aircraft_count
            else:
                count = control_point.allocated_aircraft(parking_type).total_present
            if count >= min_aircraft:
                airfields.append(control_point)
        return self._targets_by_range(airfields)

    def recon_targets(self) -> list[MissionTarget]:
        """What is worth photographing, best first. Nothing without fog of war."""
        if not fog_is_on(self.game):
            return []
        # How interesting something is, as the detour in nautical miles it is worth.
        candidates: list[tuple[MissionTarget, int]] = []
        for cp in self.enemy_control_points():
            for tgo in cp.ground_objects:
                known = knowledge_of(self.coalition, tgo)
                if known is None or known.was_destroyed:
                    continue
                if known.level is IntelLevel.SUSPECTED:
                    candidates.append((SearchArea(self.coalition, tgo), 60))
                elif known.level is IntelLevel.LOCATED:
                    candidates.append((tgo, 30))
                elif known.age >= OLD_PICTURES:
                    candidates.append((tgo, 0))
            if isinstance(cp, OffMapSpawn):
                # There is nothing there to see.
                continue
            report = self.coalition.intel.bases.get(cp.id)
            if can_target(self.coalition, cp) and (
                report is None or self.game.turn - report.turn >= OLD_PICTURES
            ):
                candidates.append((cp, 30))

        bases = list(self.friendly_control_points())

        def cost(candidate: tuple[MissionTarget, int]) -> float:
            target, worth = candidate
            distance = min(
                meters(target.distance_to(cp)).nautical_miles for cp in bases
            )
            return distance - worth

        chosen: list[MissionTarget] = []
        for target, _ in sorted(candidates, key=cost) if bases else []:
            # One flight gets everything close together.
            if all(target.distance_to(c) > CAMERA_RANGE.meters for c in chosen):
                chosen.append(target)
            if len(chosen) == MAX_RECON_TARGETS:
                break
        return chosen

    def special_missions(self) -> Iterator[tuple[FlightType, MissionTarget]]:
        """Missions of the newer kinds that make sense now, most useful first."""
        if not self.game.settings.plan_special_missions:
            return
        bases = list(self.friendly_control_points())
        for cp in bases:
            if isinstance(cp, Airfield) and cp.runway_status.is_under_repair:
                yield FlightType.RUNWAY_REPAIR, cp
        for front_line in self.front_lines():
            yield FlightType.MEDEVAC, front_line
        yield FlightType.HVA_CAP, self.farthest_friendly_control_point()
        for cp in self.enemy_control_points():
            for tgo in cp.ground_objects:
                if (
                    isinstance(tgo, MissileSiteGroundObject)
                    and self.can_attack(tgo)
                    # Otherwise the mission would tell them what it is.
                    and knows_composition(self.coalition, tgo)
                ):
                    yield FlightType.SCUD_HUNT, tgo
        for front_line in self.front_lines():
            yield FlightType.FAC_A, front_line
        if not self.game.settings.perf_disable_convoys:
            for convoy in self.coalition.transfers.convoys:
                yield FlightType.CONVOY_ESCORT, convoy
        if fog_is_on(self.game):
            for front_line in self.front_lines():
                yield FlightType.ELINT, front_line
                yield FlightType.SURVEILLANCE, front_line

    def convoys(self) -> Iterator[Convoy]:
        if self.game.settings.perf_disable_convoys:
            return
        for front_line in self.front_lines():
            yield from self.game.coalition_for(
                self.is_player
            ).transfers.convoys.travelling_to(
                front_line.control_point_hostile_to(self.is_player)
            )

    def cargo_ships(self) -> Iterator[CargoShip]:
        for front_line in self.front_lines():
            yield from self.game.coalition_for(
                self.is_player
            ).transfers.cargo_ships.travelling_to(
                front_line.control_point_hostile_to(self.is_player)
            )

    def friendly_control_points(self) -> Iterator[ControlPoint]:
        """Iterates over all friendly control points."""
        return (
            c for c in self.game.theater.controlpoints if c.is_friendly(self.is_player)
        )

    def farthest_friendly_control_point(self) -> ControlPoint:
        """Finds the friendly control point that is farthest from any threats."""
        threat_zones = self.game.known_threat_zone_for(self.is_player.opponent)

        farthest = None
        max_distance = meters(0)
        for cp in self.friendly_control_points():
            if isinstance(cp, OffMapSpawn):
                continue
            distance = threat_zones.distance_to_threat(cp.position)
            if distance > max_distance:
                farthest = cp
                max_distance = distance

        if farthest is None:
            raise RuntimeError("Found no friendly control points. You probably lost.")
        return farthest

    def closest_friendly_control_point(self) -> ControlPoint:
        """Finds the friendly control point that is closest to any threats."""
        threat_zones = self.game.known_threat_zone_for(self.is_player.opponent)

        closest = None
        min_distance = meters(math.inf)
        for cp in self.friendly_control_points():
            if isinstance(cp, OffMapSpawn):
                continue
            distance = threat_zones.distance_to_threat(cp.position)
            if distance < min_distance:
                closest = cp
                min_distance = distance

        if closest is None:
            raise RuntimeError("Found no friendly control points. You probably lost.")
        return closest

    def friendly_naval_control_points(self) -> Iterator[ControlPoint]:
        return (cp for cp in self.friendly_control_points() if cp.is_fleet)

    def enemy_control_points(self) -> Iterator[ControlPoint]:
        """Iterates over all enemy control points."""
        return (
            c
            for c in self.game.theater.controlpoints
            if not c.is_friendly(self.is_player) and c.captured != Player.NEUTRAL
        )

    def prioritized_points(self) -> list[ControlPoint]:
        prioritized = []
        capturable_later = []
        isolated = []
        for cp in self.game.theater.control_points_for(self.is_player.opponent):
            if cp.is_isolated:
                isolated.append(cp)
                continue
            if cp.has_active_frontline:
                prioritized.append(cp)
            else:
                capturable_later.append(cp)
        prioritized.extend(self._targets_by_range(capturable_later))
        prioritized.extend(self._targets_by_range(isolated))
        return prioritized

    def air_assault_targets(self) -> list[ControlPoint]:
        """Returns control points suitable for air assault missions, including neutral bases."""
        prioritized = []
        capturable_later = []
        isolated = []

        combined_control_points = itertools.chain(
            self.game.theater.control_points_for(self.is_player.opponent),
            self.game.theater.control_points_for(Player.NEUTRAL),
        )

        for cp in combined_control_points:
            if cp.is_isolated:
                isolated.append(cp)
                continue
            if cp.has_active_frontline:
                prioritized.append(cp)
            else:
                capturable_later.append(cp)
        prioritized.extend(self._targets_by_range(capturable_later))
        prioritized.extend(self._targets_by_range(isolated))
        return prioritized

    @staticmethod
    def closest_airfields_to(location: MissionTarget) -> ClosestAirfields:
        """Returns the closest airfields to the given location."""
        return ObjectiveDistanceCache.get_closest_airfields(location)
