from uuid import UUID

from fastapi import APIRouter, Body, Depends, status
from starlette.responses import Response

from game import Game
from game.commands.errors import NotAllowedError
from game.commands.movement import (
    ClearControlPointDestination,
    SetControlPointDestination,
)
from .models import ControlPointJs
from ..auth import Permission, Viewer, current_viewer
from ..commands import CommandRunner, command_runner
from ..dependencies import GameContext
from ..leaflet import LeafletPoint
from ..lookups import find_control_point

router: APIRouter = APIRouter(prefix="/control-points")


@router.get(
    "/", operation_id="list_control_points", response_model=list[ControlPointJs]
)
def list_control_points(
    game: Game = Depends(GameContext.require),
    viewer: Viewer = Depends(current_viewer),
) -> list[ControlPointJs]:
    return ControlPointJs.all_in_game(game, viewer)


@router.get(
    "/{cp_id}", operation_id="get_control_point_by_id", response_model=ControlPointJs
)
def get_control_point(
    cp_id: UUID,
    game: Game = Depends(GameContext.require),
    viewer: Viewer = Depends(current_viewer),
) -> ControlPointJs:
    seen = ControlPointJs.for_viewer(find_control_point(game, viewer, cp_id), viewer)
    assert seen is not None
    return seen


@router.get(
    "/{cp_id}/destination-in-range",
    operation_id="control_point_destination_in_range",
    response_model=bool,
)
def destination_in_range(
    cp_id: UUID,
    lat: float,
    lng: float,
    game: Game = Depends(GameContext.require),
    viewer: Viewer = Depends(current_viewer),
) -> bool:
    cp = find_control_point(game, viewer, cp_id)
    if not viewer.may(Permission.COMMAND_SIDE, cp.captured):
        raise NotAllowedError(f"{cp} is not on your side")
    point = LeafletPoint(lat=lat, lng=lng).to_point(game.theater.terrain)
    return cp.destination_in_range(point)


@router.put(
    "/{cp_id}/destination",
    operation_id="set_control_point_destination",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def set_destination(
    cp_id: UUID,
    destination: LeafletPoint = Body(..., title="destination"),
    commands: CommandRunner = Depends(command_runner),
    viewer: Viewer = Depends(current_viewer),
) -> None:
    commands.run(
        lambda game: SetControlPointDestination(
            find_control_point(game, viewer, cp_id),
            destination.to_point(game.theater.terrain),
        )
    )


@router.put(
    "/{cp_id}/cancel-travel",
    operation_id="clear_control_point_destination",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def cancel_travel(
    cp_id: UUID,
    commands: CommandRunner = Depends(command_runner),
    viewer: Viewer = Depends(current_viewer),
) -> None:
    commands.run(
        lambda game: ClearControlPointDestination(
            find_control_point(game, viewer, cp_id)
        )
    )
