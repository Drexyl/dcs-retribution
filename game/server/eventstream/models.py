from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from pydantic import BaseModel

from game.intel.knowledge import sees_everything
from game.viewer import Viewer
from game.server.combat.models import FrozenCombatJs
from game.server.controlpoints.models import ControlPointJs
from game.server.flights.models import FlightJs
from game.server.frontlines.models import FrontLineJs
from game.server.iadsnetwork.models import IadsConnectionJs
from game.server.leaflet import LeafletPoint
from game.server.mapzones.models import ThreatZonesJs, UnculledZoneJs
from game.server.navmesh.models import NavMeshJs
from game.server.supplyroutes.models import SupplyRouteJs
from game.server.tgos.models import TgoJs, sees_site
from game.theater import Player
from game.theater.theatergroundobject import MotorpoolGroundObject

if TYPE_CHECKING:
    from game import Game
    from game.sim import GameUpdateEvents


class GameUpdateEventsJs(BaseModel):
    updated_flight_positions: dict[UUID, LeafletPoint]
    new_combats: list[FrozenCombatJs]
    updated_combats: list[FrozenCombatJs]
    ended_combats: list[UUID]
    navmesh_updates: dict[Player, NavMeshJs]
    updated_unculled_zones: list[UnculledZoneJs]
    threat_zones_updated: dict[Player, ThreatZonesJs]
    new_flights: list[FlightJs]
    updated_flights: list[FlightJs]
    deleted_flights: set[UUID]
    selected_flight: UUID | None
    deselected_flight: bool
    updated_front_lines: list[FrontLineJs]
    deleted_front_lines: set[UUID]
    updated_tgos: list[TgoJs]
    updated_control_points: list[ControlPointJs]
    updated_iads: list[IadsConnectionJs]
    deleted_iads: set[UUID]
    updated_supply_routes: list[SupplyRouteJs]
    reset_on_map_center: LeafletPoint | None
    game_unloaded: bool
    new_turn: bool
    #: The viewer should fetch their package lists again.
    ato_changed: bool
    #: The viewer should fetch their status cards and messages again.
    status_changed: bool
    #: The viewer should fetch the live picture of the mission again.
    live_changed: bool

    @classmethod
    def from_events(
        cls,
        events: GameUpdateEvents,
        game: Game | None,
        viewer: Viewer,
        desktop: bool,
    ) -> GameUpdateEventsJs:
        """Builds what one viewer may see of a batch of events.

        Selecting a flight in the Qt sidebar only concerns the desktop's own map.
        """
        # We still need to be able to send update events when there is no game loaded
        # because we need to send the unload event.
        new_combats = []
        updated_combats = []
        updated_navmeshes = {}
        updated_threat_zones = {}
        updated_unculled_zones = []
        updated_iads = []
        updated_supply_routes = []
        updated_front_lines = []
        if game is not None:
            new_combats = [
                FrozenCombatJs.for_combat(c, game.theater, viewer)
                for c in events.new_combats
                if FrozenCombatJs.visible_to(c, viewer)
            ]
            updated_combats = [
                FrozenCombatJs.for_combat(c, game.theater, viewer)
                for c in events.updated_combats
                if FrozenCombatJs.visible_to(c, viewer)
            ]
            updated_navmeshes = {
                player: NavMeshJs.from_navmesh(mesh, game)
                for player, mesh in events.navmesh_updates.items()
                if viewer.on_side(player)
            }
            updated_threat_zones = {
                player: ThreatZonesJs.for_side(game, player, viewer)
                for player in events.threat_zones_updated
                if sees_everything(game, viewer.intel_side, player)
            }
            if events.unculled_zones_updated:
                updated_unculled_zones = UnculledZoneJs.from_game(game, viewer)
            for node in events.updated_iads:
                if not sees_site(node.group.ground_object, viewer):
                    continue
                updated_iads.extend(IadsConnectionJs.connections_for_node(node, viewer))
            if events.updated_supply_routes:
                updated_supply_routes = SupplyRouteJs.all_in_game(game, viewer)
            for route in updated_supply_routes:
                route.points = []
            updated_front_lines = [
                FrontLineJs.for_front_line(game.theater, f)
                for f in events.updated_front_lines
            ]

        return GameUpdateEventsJs(
            updated_flight_positions={
                f[0].id: f[1].latlng()
                for f in events.updated_flight_positions
                if viewer.on_side(f[0].blue)
            },
            new_combats=new_combats,
            updated_combats=updated_combats,
            ended_combats=[
                c.id
                for c in events.ended_combats
                if FrozenCombatJs.visible_to(c, viewer)
            ],
            navmesh_updates=updated_navmeshes,
            updated_unculled_zones=updated_unculled_zones,
            threat_zones_updated=updated_threat_zones,
            new_flights=[
                FlightJs.for_flight(f, with_waypoints=True)
                for f in events.new_flights
                if viewer.on_side(f.blue)
            ],
            updated_flights=[
                FlightJs.for_flight(f, with_waypoints=True)
                for f in events.updated_flights
                if viewer.on_side(f.blue)
            ],
            deleted_flights={
                flight_id
                for flight_id, side in events.deleted_flights.items()
                if viewer.on_side(side)
            },
            selected_flight=events.selected_flight if desktop else None,
            deselected_flight=events.deselected_flight and desktop,
            updated_front_lines=updated_front_lines,
            deleted_front_lines=events.deleted_front_lines,
            updated_tgos=[
                seen
                for tgo in sorted(events.updated_tgos, key=lambda tgo: tgo.id)
                # With fog of war, not even the fact that something changed may be
                # passed on. New reports only come in between turns, when everything
                # is loaded again.
                if sees_site(tgo, viewer)
                and (
                    viewer.is_admin
                    or viewer.on_side(tgo.control_point.captured)
                    or not (
                        tgo in events.private_updates
                        or isinstance(tgo, MotorpoolGroundObject)
                    )
                )
                and (seen := TgoJs.for_viewer(tgo, viewer)) is not None
            ],
            updated_control_points=[
                known_cp
                for cp in events.updated_control_points
                if (cp not in events.private_updates or viewer.on_side(cp.captured))
                and (known_cp := ControlPointJs.for_viewer(cp, viewer)) is not None
            ],
            updated_iads=updated_iads,
            deleted_iads={
                connection
                for connection, owner in events.deleted_iads_connections.items()
                if game is None or sees_everything(game, viewer.intel_side, owner)
            },
            updated_supply_routes=updated_supply_routes,
            reset_on_map_center=events.reset_on_map_center,
            game_unloaded=events.game_unloaded,
            new_turn=events.new_turn
            or (events.admin_picture_changed and viewer.is_admin),
            ato_changed=any(viewer.on_side(s) for s in events.ato_changed),
            status_changed=any(viewer.on_side(s) for s in events.status_changed),
            live_changed=events.live_changed,
        )
