"""Ground units on their way between bases."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel
from starlette.responses import Response

from game import Game
from game.commands.errors import NotFoundError
from game.commands.transfers import CancelTransferOrder
from game.commands.economy import can_manage
from game.theater import Player
from game.transfers import SupplyOrder, TransferOrder
from ..auth import Viewer, current_viewer
from ..bases.models import CountJs, units_of
from ..commands import CommandRunner, command_runner
from ..dependencies import GameContext
from ..lookups import find_coalition

router: APIRouter = APIRouter(prefix="/transfers")


class TransferJs(BaseModel):
    id: UUID
    origin: str
    position: str
    destination: str
    size: int
    units: list[CountJs]
    #: What supply lorries carry. Null for units that move to another base.
    cargo: str | None
    #: How it travels this turn.
    transport: str
    can_cancel: bool

    class Config:
        title = "Transfer"


@router.get("/", operation_id="list_transfers", response_model=list[TransferJs])
def list_transfers(
    side: Player,
    game: Game = Depends(GameContext.require),
    viewer: Viewer = Depends(current_viewer),
) -> list[TransferJs]:
    coalition = find_coalition(game, viewer, side)
    return [
        TransferJs(
            id=t.id,
            origin=t.origin.name,
            position=t.position.name,
            destination=t.destination.name,
            size=t.size,
            units=units_of(t.units),
            cargo=str(t.cargo) if isinstance(t, SupplyOrder) else None,
            transport=t.description,
            can_cancel=can_manage(game, viewer, t.player),
        )
        for t in list(coalition.transfers)
    ]


def find_transfer(game: Game, viewer: Viewer, transfer_id: UUID) -> TransferOrder:
    for coalition in (game.blue, game.red):
        if viewer.on_side(coalition.player):
            for transfer in coalition.transfers:
                if transfer.id == transfer_id:
                    return transfer
    raise NotFoundError("That transfer has arrived or was cancelled.")


@router.post(
    "/{transfer_id}/cancel",
    operation_id="cancel_transfer",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def cancel_transfer(
    transfer_id: UUID,
    viewer: Viewer = Depends(current_viewer),
    commands: CommandRunner = Depends(command_runner),
) -> None:
    commands.run_this_turn(
        lambda game: CancelTransferOrder(find_transfer(game, viewer, transfer_id))
    )
