from fastapi import APIRouter, Depends, status
from pydantic import BaseModel
from starlette.responses import Response

from game import Game
from game.commands.turn import SetSideReady
from game.server.auth import Viewer, current_viewer
from game.server.commands import CommandRunner, command_runner
from game.server.dependencies import GameContext
from game.theater import Player
from .models import MessageJs, OverviewJs

router: APIRouter = APIRouter()

#: Long campaigns collect thousands.
MAX_MESSAGES = 300


@router.get("/overview", operation_id="get_overview", response_model=OverviewJs | None)
def overview(
    game: Game | None = Depends(GameContext.get),
    viewer: Viewer = Depends(current_viewer),
) -> OverviewJs | None:
    if game is None:
        return None
    dispatcher = GameContext.dispatcher()
    return OverviewJs.for_viewer(
        game,
        viewer,
        dispatcher.current_time() or game.conditions.start_time,
        dispatcher.locked() is not None,
    )


@router.get("/messages", operation_id="list_messages", response_model=list[MessageJs])
def messages(
    game: Game | None = Depends(GameContext.get),
    viewer: Viewer = Depends(current_viewer),
) -> list[MessageJs]:
    return [] if game is None else MessageJs.latest(game, viewer, MAX_MESSAGES)


class SideReadyRequest(BaseModel):
    ready: bool


@router.put(
    "/sides/{side}/ready",
    operation_id="set_side_ready",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def set_ready(
    side: Player,
    body: SideReadyRequest,
    commands: CommandRunner = Depends(command_runner),
) -> None:
    """The If-Match header holds the number of the turn the user was looking at."""
    commands.run(
        lambda game: SetSideReady(
            game.coalition_for(side), commands.revision, body.ready
        )
    )
