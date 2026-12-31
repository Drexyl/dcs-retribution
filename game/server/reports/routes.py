"""Finances and the strength of each side."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from game import Game
from game.coalition import Coalition
from game.commands.errors import NotAllowedError
from game.income import Income
from game.intel.knowledge import knows_strength
from game.theater import Player
from ..auth import Viewer, current_viewer
from ..bases.models import ANY_PARKING, CountJs, counts, units_of
from ..dependencies import GameContext

router: APIRouter = APIRouter(prefix="/reports")


def visible_coalition(
    game: Game, viewer: Viewer, side: Player, as_enemy: bool
) -> Coalition:
    """Refuses to tell how strong the enemy is, unless the viewer's side can see it.

    The admin may run both sides, but can look at one of them through the fog.
    """
    is_own = viewer.on_side(side) and not as_enemy
    if side.is_neutral or not (is_own or knows_strength(game, viewer.intel_side)):
        raise NotAllowedError("Fog of war hides how strong the enemy is.")
    return game.coalition_for(side)


class IncomeSourceJs(BaseModel):
    name: str
    #: Such as "3 oil buildings", or null for a base.
    detail: str | None
    income: float

    class Config:
        title = "IncomeSource"


class BaseForcesJs(BaseModel):
    base: str
    total: int
    units: list[CountJs]

    class Config:
        title = "BaseForces"


class SideReportJs(BaseModel):
    side: Player
    faction: str
    budget: float
    #: After the multiplier.
    income: float
    multiplier: float
    sources: list[IncomeSourceJs]
    aircraft: list[BaseForcesJs]
    ground_units: list[BaseForcesJs]

    class Config:
        title = "SideReport"


@router.get("/side", operation_id="get_side_report", response_model=SideReportJs)
def get_side_report(
    side: Player,
    as_enemy: bool = False,
    game: Game = Depends(GameContext.require),
    viewer: Viewer = Depends(current_viewer),
) -> SideReportJs:
    coalition = visible_coalition(game, viewer, side, as_enemy)
    income = Income(game, side)
    sources = [
        IncomeSourceJs(name=cp.name, detail=None, income=cp.income_per_turn)
        for cp in sorted(income.control_points, key=lambda c: -c.income_per_turn)
    ] + [
        IncomeSourceJs(
            name=b.name,
            detail=f"{b.number} x {b.category} at {b.income_per_building}M",
            income=b.income,
        )
        for b in sorted(income.buildings, key=lambda b: -b.income)
    ]
    bases = list(game.theater.control_points_for(side))
    aircraft = [
        BaseForcesJs(
            base=cp.name,
            total=present.total_present,
            units=counts({a.display_name: n for a, n in present.present.items()}),
        )
        for cp in bases
        if (present := cp.allocated_aircraft(ANY_PARKING)).total_present
    ]
    ground_units = [
        BaseForcesJs(
            base=cp.name, total=cp.base.total_armor, units=units_of(cp.base.armor)
        )
        for cp in bases
        if cp.base.total_armor
    ]
    return SideReportJs(
        side=side,
        faction=coalition.faction.name,
        budget=coalition.budget,
        income=income.total,
        multiplier=income.multiplier,
        sources=sources,
        aircraft=aircraft,
        ground_units=ground_units,
    )
