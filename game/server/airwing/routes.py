"""Squadrons: looking at them, running them, and setting up the whole air wing."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel
from starlette.responses import Response

from game import Game, persistency
from game.ato import FlightType
from game.commands.airwing import (
    ConfigureAirWing,
    EditPilot,
    EditSquadron,
    LoadAirWing,
    MoveSquadron,
    SaveAirWing,
    SquadronChanges,
)
from game.commands.errors import StaleRevisionError
from game.commands.flightediting import UNCHANGED
from game.theater import Player
from ..auth import Viewer, current_viewer
from ..commands import CommandRunner, command_runner
from ..dependencies import GameContext
from ..lookups import find_coalition, find_control_point, find_squadron
from ..planning.routes import changes_in
from .models import (
    AirWingJs,
    AirWingSetupJs,
    SquadronPlanJs,
    SquadronWindowJs,
    planned_squadrons,
)

router: APIRouter = APIRouter(prefix="/air-wing")


@router.get("/", operation_id="get_air_wing", response_model=AirWingJs)
def get_air_wing(
    side: Player,
    game: Game = Depends(GameContext.require),
    viewer: Viewer = Depends(current_viewer),
) -> AirWingJs:
    return AirWingJs.of(find_coalition(game, viewer, side), viewer)


@router.get(
    "/squadrons/{squadron_id}",
    operation_id="get_squadron",
    response_model=SquadronWindowJs,
)
def get_squadron(
    squadron_id: UUID,
    game: Game = Depends(GameContext.require),
    viewer: Viewer = Depends(current_viewer),
) -> SquadronWindowJs:
    return SquadronWindowJs.for_viewer(find_squadron(game, viewer, squadron_id), viewer)


class LiveryRequest(BaseModel):
    #: Null for the default.
    livery: str | None = None
    use_livery_set: bool = False


class SquadronEditRequest(BaseModel):
    """Only the fields that are sent are changed."""

    primary_task: FlightType | None = None
    auto_tasks: list[FlightType] | None = None
    livery: LiveryRequest | None = None


@router.patch(
    "/squadrons/{squadron_id}",
    operation_id="edit_squadron",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def edit_squadron(
    squadron_id: UUID,
    body: SquadronEditRequest,
    viewer: Viewer = Depends(current_viewer),
    commands: CommandRunner = Depends(command_runner),
) -> None:
    # None of these can be cleared, so null is the same as leaving them out.
    changes = SquadronChanges(
        primary_task=UNCHANGED if body.primary_task is None else body.primary_task,
        auto_tasks=(
            UNCHANGED if body.auto_tasks is None else frozenset(body.auto_tasks)
        ),
        livery=(
            UNCHANGED
            if body.livery is None
            else (body.livery.livery, body.livery.use_livery_set)
        ),
    )
    commands.run(
        lambda game: EditSquadron(find_squadron(game, viewer, squadron_id), changes)
    )


class PilotEditRequest(BaseModel):
    """Only the fields that are sent are changed."""

    name: str | None = None
    player: bool | None = None
    on_leave: bool | None = None


@router.patch(
    "/squadrons/{squadron_id}/pilots/{pilot}",
    operation_id="edit_pilot",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def edit_pilot(
    squadron_id: UUID,
    pilot: int,
    body: PilotEditRequest,
    viewer: Viewer = Depends(current_viewer),
    commands: CommandRunner = Depends(command_runner),
) -> None:
    commands.run(
        lambda game: EditPilot(
            find_squadron(game, viewer, squadron_id), pilot, **changes_in(body)
        )
    )


class MoveSquadronRequest(BaseModel):
    #: Null to stay.
    destination_id: UUID | None


@router.put(
    "/squadrons/{squadron_id}/destination",
    operation_id="move_squadron",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def move_squadron(
    squadron_id: UUID,
    body: MoveSquadronRequest,
    viewer: Viewer = Depends(current_viewer),
    commands: CommandRunner = Depends(command_runner),
) -> None:
    commands.run(
        lambda game: MoveSquadron(
            find_squadron(game, viewer, squadron_id),
            (
                None
                if body.destination_id is None
                else find_control_point(game, viewer, body.destination_id)
            ),
        )
    )


@router.get("/setup", operation_id="get_air_wing_setup", response_model=AirWingSetupJs)
def get_setup(
    side: Player,
    game: Game = Depends(GameContext.require),
    viewer: Viewer = Depends(current_viewer),
) -> AirWingSetupJs:
    return AirWingSetupJs.of(find_coalition(game, viewer, side), in_campaign=True)


class AirWingRequest(BaseModel):
    side: Player
    squadrons: list[SquadronPlanJs]


class ConfigureAirWingRequest(AirWingRequest):
    #: The squadrons as they were when the editing began.
    before: list[SquadronPlanJs]


@router.put(
    "/setup",
    operation_id="configure_air_wing",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def configure(
    body: ConfigureAirWingRequest,
    viewer: Viewer = Depends(current_viewer),
    commands: CommandRunner = Depends(command_runner),
) -> None:
    """Plans the turn again if there are missions."""

    def build(game: Game) -> ConfigureAirWing:
        coalition = find_coalition(game, viewer, body.side)
        if planned_squadrons(coalition) != body.before:
            raise StaleRevisionError(
                "Someone else changed the air wing. Open it again to see how."
            )
        return ConfigureAirWing(
            coalition, [s.to_plan(game, viewer) for s in body.squadrons]
        )

    commands.run_this_turn(build)


@router.get("/files", operation_id="list_air_wing_files", response_model=list[str])
def list_files() -> list[str]:
    folder = persistency.airwing_dir()
    return sorted(p.stem for p in folder.iterdir() if p.suffix in (".yaml", ".yml"))


class SaveAirWingRequest(AirWingRequest):
    name: str


@router.post(
    "/files",
    operation_id="save_air_wing",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def save(
    body: SaveAirWingRequest,
    viewer: Viewer = Depends(current_viewer),
    commands: CommandRunner = Depends(command_runner),
) -> None:
    """Replaces an earlier file with the same name."""
    commands.run_this_turn(
        lambda game: SaveAirWing(
            find_coalition(game, viewer, body.side),
            [s.to_plan(game, viewer) for s in body.squadrons],
            body.name,
        )
    )


@router.post(
    "/files/{name}/load",
    operation_id="load_air_wing",
    response_model=list[SquadronPlanJs],
)
def load(
    name: str,
    side: Player,
    viewer: Viewer = Depends(current_viewer),
    commands: CommandRunner = Depends(command_runner),
) -> list[SquadronPlanJs]:
    """Works out what the saved air wing would be like. Nothing is changed yet."""
    command = commands.run_this_turn(
        lambda game: LoadAirWing(find_coalition(game, viewer, side), name)
    )
    return [SquadronPlanJs.of(plan, False) for plan in command.plans]
