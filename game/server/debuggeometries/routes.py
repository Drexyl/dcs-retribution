from uuid import UUID

from fastapi import APIRouter, Depends

from game import Game
from game.server.auth import Viewer, current_viewer
from game.server.dependencies import GameContext
from game.server.lookups import find_flight
from .models import HoldZonesJs, JoinZonesJs

router: APIRouter = APIRouter(prefix="/debug/waypoint-geometries")


@router.get(
    "/hold/{flight_id}", operation_id="get_debug_hold_zones", response_model=HoldZonesJs
)
def hold_zones(
    flight_id: UUID,
    game: Game = Depends(GameContext.require),
    viewer: Viewer = Depends(current_viewer),
) -> HoldZonesJs:
    return HoldZonesJs.for_flight(find_flight(game, viewer, flight_id), game)


@router.get(
    "/join/{flight_id}", operation_id="get_debug_join_zones", response_model=JoinZonesJs
)
def join_zones(
    flight_id: UUID,
    game: Game = Depends(GameContext.require),
    viewer: Viewer = Depends(current_viewer),
) -> JoinZonesJs:
    return JoinZonesJs.for_flight(find_flight(game, viewer, flight_id), game)
