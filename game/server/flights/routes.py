from uuid import UUID

from fastapi import APIRouter, Depends
from shapely.geometry import LineString, Point as ShapelyPoint

from game import Game
from game.ato.flightplans.uizonedisplay import UiZoneDisplay
from game.server.auth import Viewer, current_viewer
from game.server.dependencies import GameContext
from game.server.flights.models import FlightJs
from game.server.leaflet import LeafletPoly, ShapelyUtil
from game.server.lookups import find_flight

router: APIRouter = APIRouter(prefix="/flights")


@router.get("/", operation_id="list_flights", response_model=list[FlightJs])
def list_flights(
    with_waypoints: bool = False,
    game: Game = Depends(GameContext.require),
    viewer: Viewer = Depends(current_viewer),
) -> list[FlightJs]:
    return FlightJs.all_in_game(game, with_waypoints, viewer)


@router.get("/{flight_id}", operation_id="get_flight_by_id", response_model=FlightJs)
def get_flight(
    flight_id: UUID,
    with_waypoints: bool = False,
    game: Game = Depends(GameContext.require),
    viewer: Viewer = Depends(current_viewer),
) -> FlightJs:
    flight = find_flight(game, viewer, flight_id)
    return FlightJs.for_flight(flight, with_waypoints)


@router.get(
    "/{flight_id}/commit-boundary",
    operation_id="get_commit_boundary_for_flight",
    response_model=LeafletPoly,
)
def commit_boundary(
    flight_id: UUID,
    game: Game = Depends(GameContext.require),
    viewer: Viewer = Depends(current_viewer),
) -> LeafletPoly:
    flight = find_flight(game, viewer, flight_id)
    if not isinstance(flight.flight_plan, UiZoneDisplay):
        return []
    zone = flight.flight_plan.ui_zone()
    if len(zone.points) == 1:
        center = ShapelyPoint(zone.points[0].x, zone.points[0].y)
    else:
        center = LineString([ShapelyPoint(p.x, p.y) for p in zone.points])
    bubble = center.buffer(zone.radius.meters)
    return ShapelyUtil.poly_to_leaflet(bubble, game.theater)
