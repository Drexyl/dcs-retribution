"""The window of a site: its units, repairs, purchases and direction."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel
from starlette.responses import Response

from game import Game
from game.commands.economy import can_manage
from game.commands.errors import InvalidCommandError, NotAllowedError
from game.commands.groundobjects import (
    ArrangeSite,
    BuySite,
    DisbandSite,
    PlacedUnits,
    RepairUnit,
)
from ..auth import Viewer, current_viewer
from ..commands import CommandRunner, command_runner
from ..dependencies import GameContext
from ..lookups import find_tgo
from ..planning.routes import changes_in
from .models import SiteOffersJs, SiteWindowJs

router: APIRouter = APIRouter(prefix="/sites")


@router.get("/{tgo_id}", operation_id="get_site", response_model=SiteWindowJs)
def get_site(
    tgo_id: UUID,
    game: Game = Depends(GameContext.require),
    viewer: Viewer = Depends(current_viewer),
) -> SiteWindowJs:
    return SiteWindowJs.for_viewer(find_tgo(game, viewer, tgo_id), viewer)


@router.get(
    "/{tgo_id}/offers", operation_id="get_site_offers", response_model=SiteOffersJs
)
def get_offers(
    tgo_id: UUID,
    game: Game = Depends(GameContext.require),
    viewer: Viewer = Depends(current_viewer),
) -> SiteOffersJs:
    tgo = find_tgo(game, viewer, tgo_id)
    if not can_manage(game, viewer, tgo.control_point.captured):
        raise NotAllowedError("This isn't your side's.")
    if not tgo.purchasable:
        raise InvalidCommandError("Nothing can be bought for this site.")
    return SiteOffersJs.for_site(tgo)


class PlacedUnitsRequest(BaseModel):
    #: Which of the choices.
    unit: int
    #: 0 to leave it out.
    amount: int


class BuySiteRequest(BaseModel):
    group: str
    layout: str
    #: One for each place in the layout.
    places: list[PlacedUnitsRequest]


@router.post(
    "/{tgo_id}/buy",
    operation_id="buy_site",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def buy_site(
    tgo_id: UUID,
    body: BuySiteRequest,
    viewer: Viewer = Depends(current_viewer),
    commands: CommandRunner = Depends(command_runner),
) -> None:
    placed = [PlacedUnits(p.unit, p.amount) for p in body.places]
    commands.run(
        lambda game: BuySite(
            find_tgo(game, viewer, tgo_id), body.group, body.layout, placed
        )
    )


@router.post(
    "/{tgo_id}/disband",
    operation_id="disband_site",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def disband_site(
    tgo_id: UUID,
    viewer: Viewer = Depends(current_viewer),
    commands: CommandRunner = Depends(command_runner),
) -> None:
    commands.run(lambda game: DisbandSite(find_tgo(game, viewer, tgo_id)))


@router.post(
    "/{tgo_id}/units/{unit_id}/repair",
    operation_id="repair_unit",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def repair_unit(
    tgo_id: UUID,
    unit_id: int,
    viewer: Viewer = Depends(current_viewer),
    commands: CommandRunner = Depends(command_runner),
) -> None:
    commands.run(lambda game: RepairUnit(find_tgo(game, viewer, tgo_id), unit_id))


class ArrangeSiteRequest(BaseModel):
    """Only the fields that are sent are changed."""

    heading: int | None = None
    hide_on_mfd: bool | None = None


@router.patch(
    "/{tgo_id}",
    operation_id="arrange_site",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def arrange_site(
    tgo_id: UUID,
    body: ArrangeSiteRequest,
    viewer: Viewer = Depends(current_viewer),
    commands: CommandRunner = Depends(command_runner),
) -> None:
    commands.run(
        lambda game: ArrangeSite(find_tgo(game, viewer, tgo_id), **changes_in(body))
    )
