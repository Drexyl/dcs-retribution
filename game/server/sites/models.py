"""What the window of a site (a ground object) shows."""

from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel

from game.commands.economy import can_manage
from game.commands.groundobjects import force_groups_for, places_in
from game.commands.revisions import REVISIONS
from game.config import REWARDS
from game.data.building_data import FORTIFICATION_BUILDINGS
from game.intel.knowledge import knowledge_of
from game.server.tgos.models import sees_site
from game.server.units.routes import building_picture
from game.theater import Player, TheaterGroundObject
from game.theater.theatergroundobject import (
    BuildingGroundObject,
    MotorpoolGroundObject,
)
from game.viewer import Permission, Viewer


class SiteUnitJs(BaseModel):
    id: int
    name: str
    alive: bool
    #: None if it can't be repaired.
    repair_cost: float | None
    #: The name of a building's picture.
    picture: str | None

    class Config:
        title = "SiteUnit"


class SiteIncomeJs(BaseModel):
    possible: float
    received: float
    #: For each building.
    each: float

    class Config:
        title = "SiteIncome"


class SiteManagementJs(BaseModel):
    """For whoever runs the side it belongs to."""

    budget: float
    #: What selling it all brings in. Null if this site can't be bought or sold.
    value: float | None

    class Config:
        title = "SiteManagement"


class SiteArrangementJs(BaseModel):
    heading: int
    heading_to_conflict: int
    hide_on_mfd: bool

    class Config:
        title = "SiteArrangement"


class SiteWindowJs(BaseModel):
    id: UUID
    revision: str
    name: str
    base: str
    side: Player
    is_iads: bool
    is_building: bool
    units: list[SiteUnitJs]
    #: How this is known. Null if the viewer simply sees it.
    intel: str | None
    income: SiteIncomeJs | None
    arrangement: SiteArrangementJs | None
    management: SiteManagementJs | None

    class Config:
        title = "SiteWindow"

    @staticmethod
    def for_viewer(tgo: TheaterGroundObject, viewer: Viewer) -> SiteWindowJs:
        cp = tgo.control_point
        game = cp.coalition.game
        revision = REVISIONS.of(tgo.id)
        if not sees_site(tgo, viewer):
            return SiteWindowJs._from_intel(tgo, viewer)
        owned = viewer.on_side(cp.captured)
        manages = can_manage(game, viewer, cp.captured)
        is_building = isinstance(tgo, BuildingGroundObject)
        # What is parked in a motorpool is that side's reserve.
        hidden = isinstance(tgo, MotorpoolGroundObject) and not owned
        units = [
            unit
            for unit in (() if hidden else tgo.units)
            if not is_building or unit.name not in FORTIFICATION_BUILDINGS
        ]
        reward = REWARDS.get(tgo.category) if is_building else None
        heading = game.theater.heading_to_conflict_from(tgo.position) or tgo.heading
        return SiteWindowJs(
            id=tgo.id,
            revision=revision if owned else "",
            name=tgo.obj_name,
            base=cp.name,
            side=cp.captured,
            is_iads=tgo.is_iads,
            is_building=is_building,
            units=[
                SiteUnitJs(
                    id=unit.id,
                    name=unit.type_name,
                    alive=unit.alive,
                    repair_cost=(
                        unit.unit_type.price
                        if manages and not unit.alive and unit.unit_type is not None
                        else None
                    ),
                    picture=(
                        building_picture(unit.icon, unit.alive) if is_building else None
                    ),
                )
                for unit in units
            ],
            intel=None,
            income=(
                None
                if reward is None
                else SiteIncomeJs(
                    possible=reward * sum(1 for _ in tgo.statics),
                    received=reward * sum(1 for unit in tgo.statics if unit.alive),
                    each=reward,
                )
            ),
            arrangement=(
                SiteArrangementJs(
                    heading=tgo.heading.degrees,
                    heading_to_conflict=heading.degrees,
                    hide_on_mfd=tgo.hide_on_mfd,
                )
                if viewer.may(Permission.VIEW, cp.captured)
                else None
            ),
            management=(
                SiteManagementJs(
                    budget=cp.coalition.budget,
                    value=tgo.value if tgo.purchasable else None,
                )
                if manages
                else None
            ),
        )

    @staticmethod
    def _from_intel(tgo: TheaterGroundObject, viewer: Viewer) -> SiteWindowJs:
        cp = tgo.control_point
        assert viewer.intel_side is not None
        known = knowledge_of(cp.coalition.game.coalition_for(viewer.intel_side), tgo)
        return SiteWindowJs(
            id=tgo.id,
            revision="",
            name="Unknown" if known is None else known.name,
            base="" if known is None else known.base_name,
            side=cp.captured,
            is_iads=False,
            is_building=False,
            units=[
                SiteUnitJs(
                    id=number,
                    name=unit.name,
                    alive=unit.alive,
                    repair_cost=None,
                    picture=None,
                )
                for number, unit in enumerate(() if known is None else known.units)
            ],
            intel="Nothing is known." if known is None else known.summary,
            income=None,
            arrangement=None,
            management=None,
        )


class PlaceChoiceJs(BaseModel):
    name: str
    price: float

    class Config:
        title = "PlaceChoice"


class PlaceJs(BaseModel):
    group: str
    name: str
    choices: list[PlaceChoiceJs]
    default_amount: int
    max_amount: int
    optional: bool

    class Config:
        title = "SitePlace"


class SiteLayoutJs(BaseModel):
    name: str
    places: list[PlaceJs]

    class Config:
        title = "SiteLayout"


class ForceGroupJs(BaseModel):
    name: str
    layouts: list[SiteLayoutJs]

    class Config:
        title = "SiteForceGroup"


class SiteOffersJs(BaseModel):
    """What can be bought for a site."""

    budget: float
    #: What is taken off the price for what is there now.
    trade_in: float
    #: The first turn's changes cost nothing.
    free: bool
    groups: list[ForceGroupJs]

    class Config:
        title = "SiteOffers"

    @staticmethod
    def for_site(tgo: TheaterGroundObject) -> SiteOffersJs:
        return SiteOffersJs(
            budget=tgo.coalition.budget,
            trade_in=tgo.value,
            free=tgo.coalition.game.turn == 0,
            groups=[
                ForceGroupJs(
                    name=group.name,
                    layouts=[
                        SiteLayoutJs(
                            name=layout.name,
                            places=[
                                PlaceJs(
                                    group=place.group_name,
                                    name=place.group.name,
                                    choices=[
                                        PlaceChoiceJs(name=c.name, price=c.price)
                                        for c in place.choices
                                    ],
                                    default_amount=place.group.group_size,
                                    max_amount=place.group.max_size,
                                    optional=place.group.optional,
                                )
                                for place in places_in(group, layout)
                            ],
                        )
                        for layout in group.layouts
                    ],
                )
                for group in force_groups_for(tgo)
            ],
        )
