from uuid import UUID

from fastapi import APIRouter, Depends, status
from starlette.responses import Response

from game import Game
from game.commands.planning import (
    CancelFlight,
    CancelPackage,
    CloneFlight,
    ClonePackage,
)
from game.server.auth import Viewer, current_viewer
from game.server.commands import CommandRunner, command_runner
from game.server.dependencies import GameContext
from game.server.lookups import find_flight, find_package
from .models import AtoJs, ClonedJs

router: APIRouter = APIRouter(prefix="/ato")


@router.get("/", operation_id="list_atos", response_model=list[AtoJs])
def list_atos(
    game: Game | None = Depends(GameContext.get),
    viewer: Viewer = Depends(current_viewer),
) -> list[AtoJs]:
    """Lists the packages of the viewer's own side, or of both for the admin."""
    return [] if game is None else AtoJs.all_in_game(game, viewer)


@router.post(
    "/packages/{package_id}/clone",
    operation_id="clone_package",
    response_model=ClonedJs,
)
def clone_package(
    package_id: UUID,
    viewer: Viewer = Depends(current_viewer),
    commands: CommandRunner = Depends(command_runner),
) -> ClonedJs:
    command = commands.run(
        lambda game: ClonePackage(*find_package(game, viewer, package_id))
    )
    flights = command.clone.flights
    return ClonedJs(
        package_id=command.clone.id, flight_id=flights[0].id if flights else None
    )


@router.post(
    "/packages/{package_id}/cancel",
    operation_id="cancel_package",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def cancel_package(
    package_id: UUID,
    viewer: Viewer = Depends(current_viewer),
    commands: CommandRunner = Depends(command_runner),
) -> None:
    commands.run(lambda game: CancelPackage(*find_package(game, viewer, package_id)))


@router.post(
    "/flights/{flight_id}/clone",
    operation_id="clone_flight",
    response_model=ClonedJs,
)
def clone_flight(
    flight_id: UUID,
    viewer: Viewer = Depends(current_viewer),
    commands: CommandRunner = Depends(command_runner),
) -> ClonedJs:
    command = commands.run(
        lambda game: CloneFlight(find_flight(game, viewer, flight_id))
    )
    return ClonedJs(package_id=command.package.id, flight_id=command.clone.id)


@router.post(
    "/flights/{flight_id}/cancel",
    operation_id="cancel_flight",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def cancel_flight(
    flight_id: UUID,
    viewer: Viewer = Depends(current_viewer),
    commands: CommandRunner = Depends(command_runner),
) -> None:
    commands.run(lambda game: CancelFlight(find_flight(game, viewer, flight_id)))
