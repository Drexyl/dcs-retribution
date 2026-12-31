"""What each side's faction consists of."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel
from starlette.responses import Response

from game import Game
from game.commands.airwing import EditFaction, FactionChanges
from game.factions.editing import FactionCategory
from game.theater import Player
from game.viewer import Permission
from ..auth import Viewer, current_viewer
from ..commands import CommandRunner, command_runner
from ..dependencies import GameContext
from ..lookups import find_coalition
from .models import FactionJs

router: APIRouter = APIRouter(prefix="/factions")


@router.get("/current", operation_id="get_faction", response_model=FactionJs)
def get_faction(
    side: Player,
    game: Game = Depends(GameContext.require),
    viewer: Viewer = Depends(current_viewer),
) -> FactionJs:
    return FactionJs.of(
        find_coalition(game, viewer, side).faction,
        editable=viewer.has(Permission.ADMINISTER),
    )


class FactionUnitRequest(BaseModel):
    category: FactionCategory
    id: str

    @property
    def item(self) -> tuple[FactionCategory, str]:
        return self.category, self.id


class FactionChangesRequest(BaseModel):
    """Only what is given is changed."""

    add: FactionUnitRequest | None = None
    remove: FactionUnitRequest | None = None
    doctrine: str | None = None
    has_jtac: bool | None = None

    def to_changes(self) -> FactionChanges:
        return FactionChanges(
            add=self.add.item if self.add else None,
            remove=self.remove.item if self.remove else None,
            doctrine=self.doctrine,
            has_jtac=self.has_jtac,
        )


class FactionEditRequest(FactionChangesRequest):
    side: Player


@router.patch(
    "/current",
    operation_id="edit_faction",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def edit_faction(
    body: FactionEditRequest,
    viewer: Viewer = Depends(current_viewer),
    commands: CommandRunner = Depends(command_runner),
) -> None:
    changes = body.to_changes()
    commands.run_this_turn(
        lambda game: EditFaction(find_coalition(game, viewer, body.side), changes)
    )
