from uuid import UUID

from fastapi import APIRouter, Body, Depends, status
from starlette.responses import Response

from game import Game
from game.commands.errors import InvalidCommandError, NotAllowedError
from game.commands.movement import ClearShipDestination, SetShipDestination
from game.theater.theatergroundobject import ShipGroundObject
from .models import TgoJs
from ..auth import Permission, Viewer, current_viewer
from ..commands import CommandRunner, command_runner
from ..dependencies import GameContext
from ..leaflet import LeafletPoint
from ..lookups import find_tgo

router: APIRouter = APIRouter(prefix="/tgos")


@router.get("/", operation_id="list_tgos", response_model=list[TgoJs])
def list_tgos(
    game: Game = Depends(GameContext.require),
    viewer: Viewer = Depends(current_viewer),
) -> list[TgoJs]:
    return TgoJs.all_in_game(game, viewer)


@router.get("/{tgo_id}", operation_id="get_tgo_by_id", response_model=TgoJs)
def get_tgo(
    tgo_id: UUID,
    game: Game = Depends(GameContext.require),
    viewer: Viewer = Depends(current_viewer),
) -> TgoJs:
    seen = TgoJs.for_viewer(find_tgo(game, viewer, tgo_id), viewer)
    assert seen is not None
    return seen


@router.get(
    "/{tgo_id}/destination-in-range",
    operation_id="tgo_destination_in_range",
    response_model=bool,
)
def tgo_destination_in_range(
    tgo_id: UUID,
    lat: float,
    lng: float,
    game: Game = Depends(GameContext.require),
    viewer: Viewer = Depends(current_viewer),
) -> bool:
    tgo = find_tgo(game, viewer, tgo_id)
    if not viewer.may(Permission.COMMAND_SIDE, tgo.control_point.captured):
        raise NotAllowedError(f"{tgo} is not on your side")
    if not isinstance(tgo, ShipGroundObject):
        raise InvalidCommandError(f"{tgo} is not a movable ship")
    point = LeafletPoint(lat=lat, lng=lng).to_point(game.theater.terrain)
    return tgo.destination_in_range(point)


@router.put(
    "/{tgo_id}/destination",
    operation_id="set_tgo_destination",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def set_tgo_destination(
    tgo_id: UUID,
    destination: LeafletPoint = Body(..., title="destination"),
    commands: CommandRunner = Depends(command_runner),
    viewer: Viewer = Depends(current_viewer),
) -> None:
    commands.run(
        lambda game: SetShipDestination(
            find_tgo(game, viewer, tgo_id), destination.to_point(game.theater.terrain)
        )
    )


@router.put(
    "/{tgo_id}/cancel-travel",
    operation_id="clear_tgo_destination",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def clear_tgo_destination(
    tgo_id: UUID,
    commands: CommandRunner = Depends(command_runner),
    viewer: Viewer = Depends(current_viewer),
) -> None:
    commands.run(lambda game: ClearShipDestination(find_tgo(game, viewer, tgo_id)))
