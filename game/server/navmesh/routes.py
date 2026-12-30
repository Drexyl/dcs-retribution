from fastapi import APIRouter, Depends

from game import Game
from game.commands.errors import NotAllowedError
from game.server.auth import Viewer, current_viewer
from game.server.dependencies import GameContext
from game.theater.player import Player
from .models import NavMeshJs

router: APIRouter = APIRouter(prefix="/navmesh")


@router.get("/", operation_id="get_navmesh", response_model=NavMeshJs)
def get(
    for_player: Player,
    game: Game = Depends(GameContext.require),
    viewer: Viewer = Depends(current_viewer),
) -> NavMeshJs:
    if not viewer.on_side(for_player):
        raise NotAllowedError("That is the other side's planning data.")
    mesh = game.coalition_for(for_player).nav_mesh
    return NavMeshJs.from_navmesh(mesh, game)
