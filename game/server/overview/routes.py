from fastapi import APIRouter, Depends, status
from pydantic import BaseModel
from starlette.responses import Response

from game import Game
from game.campaignhost import CampaignHost
from game.commands.errors import InvalidCommandError
from game.commands.turn import SetSideReady
from game.server.auth import Viewer, current_viewer
from game.server.commands import CommandRunner, command_runner
from game.server.dependencies import GameContext
from game.server.eventstream import EventStream
from game.sim.gameupdateevents import GameUpdateEvents
from game.theater import Player
from game.viewer import AdminPicture
from .models import MessageJs, OverviewJs

router: APIRouter = APIRouter()

#: Long campaigns collect thousands.
MAX_MESSAGES = 300


@router.get("/overview", operation_id="get_overview", response_model=OverviewJs | None)
def overview(
    game: Game | None = Depends(GameContext.get),
    host: CampaignHost = Depends(GameContext.host),
    viewer: Viewer = Depends(current_viewer),
) -> OverviewJs | None:
    if game is None:
        return None
    dispatcher = GameContext.dispatcher()
    return OverviewJs.for_viewer(
        game,
        viewer,
        dispatcher.current_time() or game.conditions.start_time,
        host.mission.in_progress,
        dispatcher.locked(),
    )


@router.get("/messages", operation_id="list_messages", response_model=list[MessageJs])
def messages(
    game: Game | None = Depends(GameContext.get),
    viewer: Viewer = Depends(current_viewer),
) -> list[MessageJs]:
    return [] if game is None else MessageJs.latest(game, viewer, MAX_MESSAGES)


class IntelPictureRequest(BaseModel):
    #: Null to hide nothing.
    side: Player | None


@router.put(
    "/intel-picture",
    operation_id="set_intel_picture",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def set_intel_picture(body: IntelPictureRequest) -> None:
    """Chooses whose knowledge of the enemy the admin is shown."""
    if body.side is Player.NEUTRAL:
        raise InvalidCommandError("Neutral has no intelligence.")
    AdminPicture.side = body.side
    EventStream.put_nowait(GameUpdateEvents(admin_picture_changed=True))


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
