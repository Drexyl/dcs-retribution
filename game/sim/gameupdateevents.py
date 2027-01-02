from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING
from uuid import UUID

from dcs import Point
from dcs.mapping import LatLng

if TYPE_CHECKING:
    from game import Game
    from game.ato import Flight, Package
    from game.navmesh import NavMesh
    from game.squadrons import Squadron
    from game.sim.combat import FrozenCombat
    from game.theater import ControlPoint, FrontLine, TheaterGroundObject, Player
    from game.threatzones import ThreatZones
    from game.theater.iadsnetwork.iadsnetwork import IadsNetworkNode


@dataclass
class GameUpdateEvents:
    simulation_complete = False
    new_combats: list[FrozenCombat] = field(default_factory=list)
    updated_combats: list[FrozenCombat] = field(default_factory=list)
    ended_combats: list[FrozenCombat] = field(default_factory=list)
    updated_flight_positions: list[tuple[Flight, Point]] = field(default_factory=list)
    navmesh_updates: dict[Player, NavMesh] = field(default_factory=dict)
    unculled_zones_updated: list[Point] = field(default_factory=list)
    threat_zones_updated: dict[Player, ThreatZones] = field(default_factory=dict)
    new_flights: set[Flight] = field(default_factory=set)
    updated_flights: set[Flight] = field(default_factory=set)
    #: The side each deleted flight belonged to, since it can't be looked up later.
    deleted_flights: dict[UUID, Player] = field(default_factory=dict)
    #: Packages whose contents or timing changed. Makes earlier copies out of date.
    updated_packages: set[UUID] = field(default_factory=set)
    #: Only for revisions. status_changed is what tells clients.
    updated_squadrons: set[UUID] = field(default_factory=set)
    #: The sides whose package and flight lists changed.
    ato_changed: set[Player] = field(default_factory=set)
    #: The sides whose status cards or messages changed.
    status_changed: set[Player] = field(default_factory=set)
    selected_flight: UUID | None = None
    deselected_flight: bool = False
    updated_front_lines: set[FrontLine] = field(default_factory=set)
    deleted_front_lines: set[UUID] = field(default_factory=set)
    updated_tgos: set[TheaterGroundObject] = field(default_factory=set)
    updated_control_points: set[ControlPoint] = field(default_factory=set)
    #: Updated objects whose change only their own side may know about.
    private_updates: set[TheaterGroundObject | ControlPoint] = field(
        default_factory=set
    )
    updated_iads: set[IadsNetworkNode] = field(default_factory=set)
    #: By the side that they belonged to.
    deleted_iads_connections: dict[UUID, Player] = field(default_factory=dict)
    updated_supply_routes: bool = False
    #: There is newer data from the mission that is being flown.
    live_changed: bool = False
    reset_on_map_center: LatLng | None = None
    game_unloaded: bool = False
    new_turn: bool = False
    #: The admin chose to see another side's intelligence.
    admin_picture_changed: bool = False
    shutting_down: bool = False

    @property
    def empty(self) -> bool:
        return self == GameUpdateEvents()

    def complete_simulation(self) -> GameUpdateEvents:
        self.simulation_complete = True
        return self

    def new_combat(self, combat: FrozenCombat) -> GameUpdateEvents:
        self.new_combats.append(combat)
        return self

    def update_combat(self, combat: FrozenCombat) -> GameUpdateEvents:
        self.updated_combats.append(combat)
        return self

    def end_combat(self, combat: FrozenCombat) -> GameUpdateEvents:
        self.ended_combats.append(combat)
        return self

    def update_flight_position(
        self, flight: Flight, new_position: Point
    ) -> GameUpdateEvents:
        self.updated_flight_positions.append((flight, new_position))
        return self

    def update_navmesh(self, player: Player, navmesh: NavMesh) -> GameUpdateEvents:
        self.navmesh_updates[player] = navmesh
        return self

    def update_unculled_zones(self, zones: list[Point]) -> GameUpdateEvents:
        self.unculled_zones_updated = zones
        return self

    def update_threat_zones(
        self, player: Player, zones: ThreatZones
    ) -> GameUpdateEvents:
        self.threat_zones_updated[player] = zones
        return self

    def new_flight(self, flight: Flight) -> GameUpdateEvents:
        self.new_flights.add(flight)
        return self._flight_changed(flight)

    def _flight_changed(self, flight: Flight) -> GameUpdateEvents:
        self.ato_changed.add(flight.blue)
        self.updated_packages.add(flight.package.id)
        return self

    def update_flight(self, flight: Flight) -> GameUpdateEvents:
        self.updated_flights.add(flight)
        return self._flight_changed(flight)

    def update_flights_in_package(self, package: Package) -> GameUpdateEvents:
        for flight in package.flights:
            self.update_flight(flight)
        return self

    def delete_flight(self, flight: Flight) -> GameUpdateEvents:
        self.deleted_flights[flight.id] = flight.blue
        return self._flight_changed(flight)

    def delete_flights_in_package(self, package: Package) -> GameUpdateEvents:
        for flight in package.flights:
            self.delete_flight(flight)
        return self

    def update_package(self, package: Package, side: Player) -> GameUpdateEvents:
        """Announces a change to the package itself, or that it was added or removed."""
        self.updated_packages.add(package.id)
        self.ato_changed.add(side)
        return self

    def update_status(self, *sides: Player) -> GameUpdateEvents:
        self.status_changed.update(sides)
        return self

    def update_squadron(self, squadron: Squadron) -> GameUpdateEvents:
        self.updated_squadrons.add(squadron.id)
        return self.update_status(squadron.player)

    def select_flight(self, flight: Flight) -> GameUpdateEvents:
        self.selected_flight = flight.id
        self.deselected_flight = False
        return self

    def deselect_flight(self) -> GameUpdateEvents:
        self.deselected_flight = True
        self.selected_flight = None
        return self

    def update_front_line(self, front_line: FrontLine) -> GameUpdateEvents:
        self.updated_front_lines.add(front_line)
        return self

    def delete_front_line(self, front_line: FrontLine) -> GameUpdateEvents:
        self.deleted_front_lines.add(front_line.id)
        return self

    def update_tgo(self, tgo: TheaterGroundObject) -> GameUpdateEvents:
        self.updated_tgos.add(tgo)
        self.private_updates.discard(tgo)
        return self

    def update_tgo_orders(self, tgo: TheaterGroundObject) -> GameUpdateEvents:
        """Announces new orders to the TGO's own side only."""
        if tgo not in self.updated_tgos:
            self.updated_tgos.add(tgo)
            self.private_updates.add(tgo)
        return self

    def update_motorpools_at(self, *control_points: ControlPoint) -> GameUpdateEvents:
        """Adds every authored motorpool TGO at the given control points.

        Reconciliation happens on the game thread before these updates are
        published; serialization only reads the resulting state. Because
        :attr:`updated_tgos` is a set, repeated marks in one batch are
        deduplicated.
        """
        from game.theater.theatergroundobject import MotorpoolGroundObject

        for control_point in control_points:
            for tgo in getattr(control_point, "ground_objects", []):
                if isinstance(tgo, MotorpoolGroundObject):
                    self.updated_tgos.add(tgo)
        return self

    def update_control_point(self, control_point: ControlPoint) -> GameUpdateEvents:
        self.updated_control_points.add(control_point)
        self.private_updates.discard(control_point)
        return self

    def update_control_point_orders(
        self, control_point: ControlPoint
    ) -> GameUpdateEvents:
        """Announces new orders to the control point's own side only."""
        if control_point not in self.updated_control_points:
            self.updated_control_points.add(control_point)
            self.private_updates.add(control_point)
        return self

    def update_iads_node(self, iads_node: IadsNetworkNode) -> GameUpdateEvents:
        self.updated_iads.add(iads_node)
        return self

    def delete_iads_connection(
        self, connection_id: UUID, owner: Player
    ) -> GameUpdateEvents:
        self.deleted_iads_connections[connection_id] = owner
        return self.update_supply_routes()

    def update_supply_routes(self) -> GameUpdateEvents:
        self.updated_supply_routes = True
        return self

    def game_loaded(self, game: Game | None) -> GameUpdateEvents:
        if game is None:
            self.game_unloaded = True
            self.reset_on_map_center = None
        else:
            self.reset_on_map_center = (
                game.theater.terrain.map_view_default.position.latlng()
            )
            self.game_unloaded = False
        return self

    def begin_new_turn(self) -> GameUpdateEvents:
        self.new_turn = True
        return self

    def shut_down(self) -> GameUpdateEvents:
        self.shutting_down = True
        return self
