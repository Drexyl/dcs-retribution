from uuid import UUID

from fastapi import APIRouter, Depends

from game import Game
from .models import DownedPilotJs
from ..auth import Viewer, current_viewer
from ..dependencies import GameContext
from ..lookups import find_downed_pilot

router: APIRouter = APIRouter(prefix="/downed-pilots")


@router.get("/", operation_id="list_downed_pilots", response_model=list[DownedPilotJs])
def list_downed_pilots(
    game: Game = Depends(GameContext.require),
    viewer: Viewer = Depends(current_viewer),
) -> list[DownedPilotJs]:
    return DownedPilotJs.all_in_game(game, viewer)


@router.get(
    "/{pilot_id}",
    operation_id="get_downed_pilot_by_id",
    response_model=DownedPilotJs,
)
def get_downed_pilot(
    pilot_id: UUID,
    game: Game = Depends(GameContext.require),
    viewer: Viewer = Depends(current_viewer),
) -> DownedPilotJs:
    return DownedPilotJs.for_pilot(find_downed_pilot(game, viewer, pilot_id))
