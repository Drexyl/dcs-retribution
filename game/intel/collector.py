"""Works out what each side learned from what happened during a turn."""

from __future__ import annotations

import random
from collections.abc import Iterator, Sequence
from dataclasses import replace
from typing import TYPE_CHECKING

from dcs import Point
from shapely.geometry import LineString, Point as ShapelyPoint

from game.ato.flighttype import FlightType
from game.ato.flightwaypointtype import FlightWaypointType
from game.settings.fog import FogOfWar
from game.theater.player import Player
from game.theater.theatergroundobject import (
    BuildingGroundObject,
    EwrGroundObject,
    NavalGroundObject,
    TheaterGroundObject,
)
from game.utils import Distance, meters, nautical_miles
from .knowledge import fog_is_on, site_of
from .photos import (
    ELINT_RANGE,
    SURVEILLANCE_RANGE,
    camera_range,
    flown_before_mission,
    photo_run,
)
from .report import BaseReport, IntelLevel, IntelReport, IntelSource

if TYPE_CHECKING:
    from game import Game
    from game.ato import Flight
    from game.ato.flightwaypoint import FlightWaypoint
    from game.coalition import Coalition
    from game.debriefing import Debriefing
    from game.theater import ControlPoint

#: How far a pilot can make out a site from.
PILOT_RANGE = nautical_miles(5)
#: Armed reconnaissance searches the area around its target.
ARMED_RECON_RANGE = nautical_miles(15)
#: Mission types that search it.
SEARCHING = {FlightType.ARMED_RECON, FlightType.KILLBOX, FlightType.SCUD_HUNT}
FAC_RANGE = nautical_miles(8)
DRONE_RANGE = nautical_miles(15)
SPECIAL_FORCES_RANGE = nautical_miles(10)
SEAD_ELINT_RANGE = nautical_miles(40)
AEWC_RADAR_RANGE = nautical_miles(150)
AEWC_ELINT_RANGE = nautical_miles(100)
EWR_ELINT_RANGE = nautical_miles(80)
EWR_SHIP_RANGE = nautical_miles(60)
FRONT_LINE_RANGE = nautical_miles(10)
CAPTURED_BASE_RANGE = nautical_miles(20)

#: DCS types of the aircraft that watch the ground without a crew.
DRONES = {"MQ-9 Reaper", "RQ-1A Predator", "WingLoong-I"}

ON_THE_GROUND = {
    FlightWaypointType.TAKEOFF,
    FlightWaypointType.LANDING_POINT,
    FlightWaypointType.DIVERT,
    FlightWaypointType.BULLSEYE,
}


class IntelCollector:
    def __init__(self, game: Game) -> None:
        self.game = game

    def begin(self) -> None:
        """Gives each side what it knew before the war, when the fog is turned on."""
        if not fog_is_on(self.game):
            # Everything can be seen until the fog is turned on again.
            for coalition in self.game.coalitions:
                coalition.intel.started = False
            return
        for coalition in self.game.coalitions:
            self._lose_ships_that_moved(coalition)
            if self.game.settings.fog_of_war is FogOfWar.SIMPLE:
                self._complete_reports(coalition)
            if not coalition.intel.started:
                coalition.intel.started = True
                self._collect_prewar(coalition)
                self.collect_standing(coalition)

    def _complete_reports(self, coalition: Coalition) -> None:
        """Fills in what was filed with full fog of war, for the simple kind."""
        for tgo in self._enemy_sites(coalition):
            report = coalition.intel.sites.get(tgo.id)
            if report is None:
                continue
            if IntelLevel.LOCATED <= report.level < IntelLevel.ASSESSED:
                self._observe(
                    coalition, tgo, IntelLevel.ASSESSED, report.source, report.turn
                )

    @property
    def _first_turn(self) -> int:
        """Nothing is flown on turn 0, so what is known then is fresh on turn 1."""
        return max(1, self.game.turn)

    def _collect_prewar(self, coalition: Coalition) -> None:
        chance = self.game.settings.starting_intel_percent / 100
        for tgo in self._enemy_sites(coalition):
            roll = random.random()
            if roll < chance:
                level = IntelLevel.IDENTIFIED
            elif roll < chance + (1 - chance) / 2:
                level = IntelLevel.SUSPECTED
            else:
                continue
            self._observe(coalition, tgo, level, IntelSource.PREWAR, self._first_turn)
        # Fog of war can be turned on once missions are planned. Those give away what
        # they are aimed at.
        for package in coalition.ato.packages:
            site = site_of(package.target)
            if site is not None and not site.is_friendly(coalition.player):
                level, source = IntelLevel.IDENTIFIED, IntelSource.PREWAR
                self._observe(coalition, site, level, source, self._first_turn)
        for cp in self._enemy_bases(coalition):
            if random.random() < chance:
                coalition.intel.observe_base(cp, IntelSource.PREWAR, self._first_turn)

    def _enemy_bases(self, coalition: Coalition) -> list[ControlPoint]:
        return list(self.game.theater.control_points_for(coalition.player.opponent))

    def _enemy_sites(self, coalition: Coalition) -> Iterator[TheaterGroundObject]:
        for cp in self._enemy_bases(coalition):
            yield from cp.ground_objects

    def _observe(
        self,
        coalition: Coalition,
        tgo: TheaterGroundObject,
        level: IntelLevel,
        source: IntelSource,
        turn: int,
    ) -> None:
        coalition.intel.observe(tgo, level, source, turn, self.game.settings)

    @staticmethod
    def _emits(tgo: TheaterGroundObject) -> bool:
        if isinstance(tgo, EwrGroundObject):
            return not tgo.is_dead
        return tgo.has_live_radar_sam

    def after_mission(self, debriefing: Debriefing) -> None:
        """Files the reports of everybody who came back from a mission.

        Runs before the turn counter advances, but the reports will be read on the
        next turn and are dated accordingly.
        """
        if not fog_is_on(self.game):
            return
        turn = self.game.turn + 1
        # The mission says which pictures came home, if it had the scripts for that.
        photos_reported = "recon" in debriefing.state_data.reckoning.working_modules
        for coalition in self.game.coalitions:
            for package in coalition.ato.packages:
                for flight in package.flights:
                    if debriefing.air_losses.surviving_flight_members(flight) > 0:
                        self._debrief(coalition, flight, turn)
                        run = (
                            flown_before_mission(flight)
                            if photos_reported
                            else photo_run(flight)
                        )
                        self._develop(coalition, flight, run, turn)
            for prisoner in debriefing.captured_pilots_for(coalition.player.opponent):
                self._interrogate(coalition, prisoner.squadron, turn)
        for capture in debriefing.base_captures:
            captor = self.game.coalition_for(capture.captured_by_player)
            if captor.player is Player.NEUTRAL:
                continue
            for tgo in self._enemy_sites(captor):
                distance = meters(tgo.distance_to(capture.control_point))
                if distance <= CAPTURED_BASE_RANGE:
                    level = IntelLevel.IDENTIFIED
                    self._observe(captor, tgo, level, IntelSource.CAPTURED_BASE, turn)

        self._file_live_reports(debriefing, turn)
        for coalition in self.game.coalitions:
            self._announce_pictures(coalition, turn)

    def _announce_pictures(self, coalition: Coalition, turn: int) -> None:
        def is_new(report: IntelReport | BaseReport | None) -> bool:
            if report is None or report.source is not IntelSource.PHOTO:
                return False
            return report.turn == turn

        intel = coalition.intel
        names = [
            tgo.name
            for tgo in self._enemy_sites(coalition)
            if is_new(intel.sites.get(tgo.id))
        ]
        names += [
            cp.name
            for cp in self._enemy_bases(coalition)
            if is_new(intel.bases.get(cp.id))
        ]
        if names:
            self.game.message(
                "Reconnaissance pictures",
                "New pictures of: " + ", ".join(sorted(names)),
                side=coalition.player,
            )

    def _file_live_reports(self, debriefing: Debriefing, turn: int) -> None:
        """Files what the live battlefield modules found out during the mission."""
        sites = {
            coalition.player: {tgo.id: tgo for tgo in self._enemy_sites(coalition)}
            for coalition in (self.game.blue, self.game.red)
        }
        bases = {
            coalition.player: {cp.id: cp for cp in self._enemy_bases(coalition)}
            for coalition in (self.game.blue, self.game.red)
        }
        for report in debriefing.state_data.reckoning.intel:
            if (cp := bases[report.side].get(report.site)) is not None:
                self.game.coalition_for(report.side).intel.observe_base(
                    cp, report.source, turn
                )
                continue
            tgo = sites[report.side].get(report.site)
            if tgo is None:
                # The site changed hands, or was never the enemy's.
                continue
            self._observe(
                self.game.coalition_for(report.side),
                tgo,
                report.level,
                report.source,
                turn,
            )

    def _develop(
        self,
        coalition: Coalition,
        flight: Flight,
        run: Sequence[FlightWaypoint],
        turn: int,
    ) -> None:
        """Files the pictures that were taken between some points."""
        from game.theater import OffMapSpawn

        if not run:
            return
        points = [ShapelyPoint(w.position.x, w.position.y) for w in run]
        path = LineString(points) if len(points) > 1 else points[0]
        reach = camera_range(flight.is_helo)
        source = IntelSource.PHOTO

        def in_view(position: Point) -> bool:
            distance = path.distance(ShapelyPoint(position.x, position.y))
            return meters(distance) <= reach

        for tgo in self._enemy_sites(coalition):
            if in_view(tgo.position):
                self._observe(coalition, tgo, IntelLevel.ASSESSED, source, turn)
        for cp in self._enemy_bases(coalition):
            if in_view(cp.position) and not isinstance(cp, OffMapSpawn):
                coalition.intel.observe_base(cp, source, turn)

    def _debrief(self, coalition: Coalition, flight: Flight, turn: int) -> None:
        points = [
            ShapelyPoint(w.position.x, w.position.y)
            for w in flight.flight_plan.waypoints
            if w.waypoint_type not in ON_THE_GROUND
        ]
        if not points:
            return
        path = LineString(points) if len(points) > 1 else points[0]
        target = flight.package.target
        attacked = site_of(target)
        area = ShapelyPoint(target.position.x, target.position.y)
        kind = flight.flight_type
        is_drone = flight.unit_type.dcs_unit_type.id in DRONES
        visual, source = PILOT_RANGE, IntelSource.PILOT
        level = IntelLevel.LOCATED
        if is_drone:
            visual, source = DRONE_RANGE, IntelSource.DRONE
            level = IntelLevel.ASSESSED

        for tgo in self._enemy_sites(coalition):
            site = ShapelyPoint(tgo.position.x, tgo.position.y)
            distance = meters(path.distance(site))
            from_target = meters(area.distance(site))

            def see(level: IntelLevel, source: IntelSource) -> None:
                self._observe(coalition, tgo, level, source, turn)

            if tgo is attacked and kind.is_air_to_ground:
                see(IntelLevel.ASSESSED, source)
            elif distance <= visual:
                see(level, source)
            if kind in SEARCHING and from_target <= ARMED_RECON_RANGE:
                see(IntelLevel.IDENTIFIED, source)
            if kind is FlightType.SURVEILLANCE and distance <= SURVEILLANCE_RANGE:
                see(max(level, IntelLevel.IDENTIFIED), source)
            if kind is FlightType.FAC_A and distance <= FAC_RANGE:
                see(max(level, IntelLevel.IDENTIFIED), source)
            if kind is FlightType.AIR_ASSAULT and from_target <= SPECIAL_FORCES_RANGE:
                see(IntelLevel.ASSESSED, IntelSource.SPECIAL_FORCES)

            if kind is FlightType.AEWC and distance <= AEWC_RADAR_RANGE:
                if isinstance(tgo, NavalGroundObject) and not tgo.is_dead:
                    see(IntelLevel.LOCATED, IntelSource.RADAR)
            if not self._emits(tgo):
                continue
            if distance <= tgo.max_threat_range():
                # The warning receiver heard it.
                see(IntelLevel.LOCATED, IntelSource.ELINT)
            elif self._listens(kind) and distance <= SEAD_ELINT_RANGE:
                see(IntelLevel.LOCATED, IntelSource.ELINT)
            elif kind is FlightType.ELINT and distance <= ELINT_RANGE:
                see(IntelLevel.LOCATED, IntelSource.ELINT)
            elif kind is FlightType.AEWC and distance <= AEWC_ELINT_RANGE:
                see(IntelLevel.SUSPECTED, IntelSource.ELINT)

        for cp in self._enemy_bases(coalition):
            base = ShapelyPoint(cp.position.x, cp.position.y)
            if meters(path.distance(base)) <= visual:
                coalition.intel.observe_base(cp, source, turn)

    @staticmethod
    def _listens(kind: FlightType) -> bool:
        return kind in {
            FlightType.SEAD,
            FlightType.SEAD_ESCORT,
            FlightType.SEAD_SWEEP,
            FlightType.DEAD,
        }

    def _interrogate(self, coalition: Coalition, squadron: str, turn: int) -> None:
        """A prisoner gives away their own base, and one site that defends it."""
        for cp in self._enemy_bases(coalition):
            if any(str(s) == squadron for s in cp.squadrons):
                source = IntelSource.PRISONER
                coalition.intel.observe_base(cp, source, turn)
                if sites := cp.ground_objects:
                    tgo = random.choice(sites)
                    self._observe(coalition, tgo, IntelLevel.LOCATED, source, turn)
                return

    def after_movement(self) -> None:
        """Runs once the turn counter advanced and ships reached their new positions."""
        if not fog_is_on(self.game):
            return
        for coalition in self.game.coalitions:
            self._lose_ships_that_moved(coalition)
            self.collect_standing(coalition)

    def _lose_ships_that_moved(self, coalition: Coalition) -> None:
        for tgo in self._enemy_sites(coalition):
            report = coalition.intel.sites.get(tgo.id)
            if report is None or not isinstance(tgo, NavalGroundObject):
                continue
            moved = tgo.position.distance_to_point(
                tgo.position.new_in_same_map(report.x, report.y)
            )
            if moved > 1 and report.level > IntelLevel.SUSPECTED:
                coalition.intel.sites[tgo.id] = replace(
                    report,
                    level=IntelLevel.SUSPECTED,
                    threat_ranges=(),
                    radar_threat_ranges=(),
                    detection_ranges=(),
                )

    def collect_standing(self, coalition: Coalition) -> None:
        """What a side sees every turn without flying."""
        turn = self._first_turn
        fronts = [f.position for f in self.game.theater.conflicts()]
        radars = [
            tgo.position
            for cp in self.game.theater.control_points_for(coalition.player)
            for tgo in cp.ground_objects
            if isinstance(tgo, EwrGroundObject) and not tgo.is_dead
        ]

        def near(
            tgo: TheaterGroundObject, points: list[Point], reach: Distance
        ) -> bool:
            return any(
                tgo.position.distance_to_point(p) <= reach.meters for p in points
            )

        teams = [t for t in coalition.intel.teams if t.until >= turn]
        coalition.intel.teams = teams
        watched = [Point(t.x, t.y, self.game.theater.terrain) for t in teams]

        for tgo in self._enemy_sites(coalition):
            if near(tgo, watched, SPECIAL_FORCES_RANGE):
                level, source = IntelLevel.ASSESSED, IntelSource.SPECIAL_FORCES
            elif near(tgo, fronts, FRONT_LINE_RANGE):
                level, source = IntelLevel.IDENTIFIED, IntelSource.GROUND
            elif (
                isinstance(tgo, NavalGroundObject)
                and not tgo.is_dead
                and near(tgo, radars, EWR_SHIP_RANGE)
            ):
                level, source = IntelLevel.LOCATED, IntelSource.RADAR
            elif self._emits(tgo) and near(tgo, radars, EWR_ELINT_RANGE):
                level, source = IntelLevel.SUSPECTED, IntelSource.ELINT
            else:
                continue
            self._observe(coalition, tgo, level, source, turn)

    def base_lost(self, cp: ControlPoint, former: Coalition) -> None:
        """The side that built a base still knows what was there, and what isn't."""
        if not fog_is_on(self.game) or former.player is Player.NEUTRAL:
            return
        for tgo in cp.ground_objects:
            if isinstance(tgo, BuildingGroundObject) or not any(tgo.units):
                self._observe(
                    former,
                    tgo,
                    IntelLevel.ASSESSED,
                    IntelSource.PREWAR,
                    self.game.turn,
                )
