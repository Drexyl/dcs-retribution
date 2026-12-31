"""Changing what stands at a site, and how."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import Any, Type
from uuid import UUID

from dcs import Point
from dcs.unittype import UnitType as DcsUnitType

from game.armedforces.forcegroup import ForceGroup
from game.data.groups import GroupRole, GroupTask
from game.layout.layout import TgoLayout, TgoLayoutUnitGroup
from game.theater import Player, TheaterGroundObject
from game.theater.theatergroundobject import (
    CoastalSiteGroundObject,
    EwrGroundObject,
    MissileSiteGroundObject,
    SamGroundObject,
    ShipGroundObject,
    VehicleGroupGroundObject,
)
from game.utils import Heading
from game.viewer import Permission
from .command import Command, CommandContext
from .economy import ManagementCommand
from .errors import InvalidCommandError


class SiteCommand(ManagementCommand):
    def __init__(self, tgo: TheaterGroundObject) -> None:
        self.tgo = tgo

    @property
    def side(self) -> Player:
        return self.tgo.control_point.captured

    @property
    def target_id(self) -> UUID:
        return self.tgo.id

    def _composition_changed(self, context: CommandContext) -> None:
        game, events = context.game, context.events
        self.tgo.invalidate_threat_poly()
        events.update_tgo(self.tgo)
        game.theater.iads_network.update_tgo(self.tgo, events)
        events.update_supply_routes()
        # Red's missions against this site were planned for what stood here before.
        # Blue's are never planned again without being asked.
        if (
            self.side.is_blue
            and game.red.plans_automatically
            and any(package.target is self.tgo for package in game.red.ato.packages)
        ):
            game.initialize_turn(events, for_red=True, for_blue=False)


class RepairUnit(SiteCommand):
    def __init__(self, tgo: TheaterGroundObject, unit_id: int) -> None:
        super().__init__(tgo)
        self.unit_id = unit_id

    def describe(self) -> str:
        return f"repair unit {self.unit_id} at {self.tgo}"

    def _manage(self, context: CommandContext) -> None:
        unit = next((u for u in self.tgo.units if u.id == self.unit_id), None)
        if unit is None or unit.unit_type is None:
            raise InvalidCommandError("That can't be repaired.")
        if unit.alive:
            raise InvalidCommandError("That has already been repaired.")
        coalition, price = self.tgo.coalition, unit.unit_type.price
        if coalition.budget < price:
            raise InvalidCommandError(f"Repairing it costs ${price}M.")
        coalition.adjust_budget(-price)
        unit.revive(context.events)
        # The wreck goes away.
        destroyed = context.game.get_destroyed_units()
        terrain = context.game.theater.terrain
        destroyed[:] = [
            wreck
            for wreck in destroyed
            if Point(float(wreck["x"]), float(wreck["z"]), terrain).distance_to_point(
                unit.position
            )
            >= 15
        ]
        self._composition_changed(context)


class DisbandSite(SiteCommand):
    def describe(self) -> str:
        return f"disband {self.tgo}"

    def _manage(self, context: CommandContext) -> None:
        if not self.tgo.purchasable:
            raise InvalidCommandError("This site can't be sold.")
        if not self.tgo.groups:
            raise InvalidCommandError("There is nothing here to sell.")
        self.tgo.coalition.adjust_budget(self.tgo.value)
        self.tgo.groups = []
        self._composition_changed(context)


@dataclass(frozen=True)
class UnitChoice:
    """A kind of unit that can fill a place in a layout."""

    dcs_type: Type[DcsUnitType]
    name: str
    price: int


@dataclass(frozen=True)
class LayoutPlace:
    """A number of units of the same kind within a layout."""

    group_name: str
    group: TgoLayoutUnitGroup
    choices: list[UnitChoice]


def force_groups_for(tgo: TheaterGroundObject) -> list[ForceGroup]:
    """What can be bought for a site, by name."""
    tasks: list[GroupTask]
    if isinstance(tgo, EwrGroundObject):
        tasks = [GroupTask.EARLY_WARNING_RADAR]
    elif isinstance(tgo, SamGroundObject):
        tasks = GroupRole.AIR_DEFENSE.tasks
    elif isinstance(tgo, VehicleGroupGroundObject):
        tasks = GroupRole.GROUND_FORCE.tasks
    elif isinstance(tgo, ShipGroundObject):
        tasks = [GroupTask.NAVY]
    elif isinstance(tgo, MissileSiteGroundObject):
        tasks = [GroupTask.MISSILE]
    elif isinstance(tgo, CoastalSiteGroundObject):
        tasks = [GroupTask.COASTAL]
    else:
        return []
    return tgo.coalition.armed_forces.groups_for_tasks(tasks)


def places_in(force_group: ForceGroup, layout: TgoLayout) -> Iterator[LayoutPlace]:
    for group in layout.groups:
        for unit_group in group.unit_groups:
            choices = [
                UnitChoice(u.dcs_unit_type, u.display_name, u.price)
                for u in force_group.unit_types_for_group(unit_group)
            ] + [
                UnitChoice(static, f"{static.name} (static)", 0)
                for static in force_group.statics_for_group(unit_group)
            ]
            if choices:
                yield LayoutPlace(group.group_name, unit_group, choices)


@dataclass(frozen=True)
class PlacedUnits:
    """The choices for one place, or an amount of 0 to leave it out."""

    unit: int
    amount: int


class BuySite(SiteCommand):
    """Replaces what stands at a site. What is still there is traded in."""

    def __init__(
        self,
        tgo: TheaterGroundObject,
        force_group: str,
        layout: str,
        placed: Sequence[PlacedUnits],
    ) -> None:
        super().__init__(tgo)
        self.force_group = force_group
        self.layout = layout
        self.placed = placed

    def describe(self) -> str:
        return f"buy {self.force_group} for {self.tgo}"

    def _manage(self, context: CommandContext) -> None:
        tgo, game = self.tgo, context.game
        if not tgo.purchasable:
            raise InvalidCommandError("Nothing can be bought for this site.")
        force_group, layout = self._find()
        places = list(places_in(force_group, layout))
        if len(places) != len(self.placed):
            raise InvalidCommandError("What is on offer has changed. Choose again.")
        orders = []
        cost = -tgo.value
        for place, chosen in zip(places, self.placed):
            self._check(place, chosen)
            if chosen.amount:
                unit = place.choices[chosen.unit]
                cost += unit.price * chosen.amount
                orders.append((place, unit, chosen.amount))
        if not orders:
            raise InvalidCommandError("Choose something to buy.")
        coalition = tgo.coalition
        # The first turn is for setting the campaign up, so everything is free.
        if game.turn:
            if cost > coalition.budget:
                raise InvalidCommandError(f"That costs ${cost}M.")
            coalition.adjust_budget(-cost)
        heading = game.theater.heading_to_conflict_from(tgo.position)
        tgo.heading = heading or tgo.heading
        tgo.groups = []
        for place, unit, amount in orders:
            force_group.create_theater_group_for_tgo(
                tgo,
                place.group,
                f"{tgo.name} ({place.group_name})",
                game,
                unit.dcs_type,
                amount,
            )
        self._composition_changed(context)

    def _find(self) -> tuple[ForceGroup, TgoLayout]:
        for force_group in force_groups_for(self.tgo):
            if force_group.name == self.force_group:
                for layout in force_group.layouts:
                    if layout.name == self.layout:
                        return force_group, layout
        raise InvalidCommandError("That is no longer on offer.")

    @staticmethod
    def _check(place: LayoutPlace, chosen: PlacedUnits) -> None:
        if not 0 <= chosen.unit < len(place.choices):
            raise InvalidCommandError("That unit isn't on offer.")
        if not 0 <= chosen.amount <= place.group.max_size:
            raise InvalidCommandError(
                f"{place.group.name} takes up to {place.group.max_size} units."
            )


class ArrangeSite(Command):
    """Turns a site, or hides it from displays in the cockpit. Both are free."""

    permission = Permission.COMMAND_SIDE

    def __init__(
        self,
        tgo: TheaterGroundObject,
        heading: int | None = None,
        hide_on_mfd: bool | None = None,
    ) -> None:
        self.tgo = tgo
        self.heading = heading
        self.hide_on_mfd = hide_on_mfd

    @property
    def side(self) -> Player:
        return self.tgo.control_point.captured

    @property
    def target_id(self) -> UUID:
        return self.tgo.id

    def describe(self) -> str:
        return f"arrange {self.tgo}"

    def _apply(self, context: CommandContext) -> None:
        if self.heading is not None:
            if not 0 <= self.heading < 360:
                raise InvalidCommandError("Headings run from 0 to 359.")
            self.tgo.rotate(Heading.from_degrees(self.heading))
        if self.hide_on_mfd is not None:
            self.tgo.hide_on_mfd = self.hide_on_mfd
        context.events.update_tgo_orders(self.tgo)
