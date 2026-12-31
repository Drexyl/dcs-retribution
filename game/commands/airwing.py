"""Running squadrons: their pilots, tasks and bases."""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING
from uuid import UUID

from game import persistency
from game.armedforces.armedforces import ArmedForces
from game.ato import FlightType
from game.ato.flightplans.custom import CustomFlightPlan
from game.ato.flightplans.planningerror import PlanningError
from game.ato.flightwaypointtype import FlightWaypointType
from game.data.doctrine import ALL_DOCTRINES
from game.factions.editing import (
    FactionCategory,
    add_to,
    find_in,
    remove_from,
    usage_of,
)
from game.squadrons import Squadron
from game.squadrons.airwingplan import (
    AirWingPlanError,
    SquadronPlan,
    apply_plans,
    load_config,
    save_config,
)
from game.squadrons.liveries import available_liveries
from game.squadrons.pilot import Pilot, PilotStatus
from game.squadrons.relocation import destinations_for
from game.theater import ControlPoint, Player
from game.viewer import Permission
from .command import Command, CommandContext
from .economy import ManagementCommand
from .errors import InvalidCommandError, NotFoundError
from .flightediting import UNCHANGED, Unchanged
from .planning import announced_packages

if TYPE_CHECKING:
    from game.coalition import Coalition
    from game.factions import Faction


class SquadronCommand(ManagementCommand):
    def __init__(self, squadron: Squadron) -> None:
        self.squadron = squadron

    @property
    def side(self) -> Player:
        return self.squadron.player

    @property
    def target_id(self) -> UUID:
        return self.squadron.id

    def _manage(self, context: CommandContext) -> None:
        self._edit(context)
        context.events.update_squadron(self.squadron)

    def _edit(self, context: CommandContext) -> None:
        raise NotImplementedError


@dataclass(frozen=True)
class SquadronChanges:
    primary_task: FlightType | Unchanged = UNCHANGED
    auto_tasks: frozenset[FlightType] | Unchanged = UNCHANGED
    #: The livery's ID, and whether to use the squadron's own set instead.
    livery: tuple[str | None, bool] | Unchanged = UNCHANGED


class EditSquadron(SquadronCommand):
    def __init__(self, squadron: Squadron, changes: SquadronChanges) -> None:
        super().__init__(squadron)
        self.changes = changes

    def describe(self) -> str:
        return f"change {self.squadron}"

    def _edit(self, context: CommandContext) -> None:
        squadron, changes = self.squadron, self.changes
        updates: list[Callable[[], None]] = []
        if not isinstance(task := changes.primary_task, Unchanged):
            if not squadron.capable_of(task):
                raise InvalidCommandError(f"It can't fly {task.value} missions.")
            setattr_later(updates, squadron, "primary_task", task)
        if not isinstance(tasks := changes.auto_tasks, Unchanged):
            for each in tasks:
                if not squadron.capable_of(each):
                    raise InvalidCommandError(f"It can't fly {each.value} missions.")
            setattr_later(
                updates, squadron, "auto_assignable_mission_types", set(tasks)
            )
        if not isinstance(changes.livery, Unchanged):
            livery, use_set = changes.livery
            if livery is not None and livery not in available_liveries(squadron):
                raise InvalidCommandError("This squadron doesn't have that livery.")
            if use_set and not squadron.livery_set:
                raise InvalidCommandError("This squadron doesn't have its own set.")
            setattr_later(updates, squadron, "livery", livery)
            setattr_later(updates, squadron, "use_livery_set", use_set)
        for update in updates:
            update()


def setattr_later(
    updates: list[Callable[[], None]], target: object, name: str, value: object
) -> None:
    updates.append(lambda: setattr(target, name, value))


class EditPilot(SquadronCommand):
    def __init__(
        self,
        squadron: Squadron,
        number: int,
        name: str | None = None,
        player: bool | None = None,
        on_leave: bool | None = None,
    ) -> None:
        super().__init__(squadron)
        self.number = number
        self.name = name
        self.player = player
        self.on_leave = on_leave

    def describe(self) -> str:
        return f"change pilot {self.number} of {self.squadron}"

    def _edit(self, context: CommandContext) -> None:
        squadron = self.squadron
        if not 0 <= self.number < len(squadron.current_roster):
            raise NotFoundError("There is no such pilot.")
        pilot = squadron.current_roster[self.number]
        if not pilot.alive:
            raise InvalidCommandError(f"{pilot.name} is no longer with us.")
        if self.name is not None and not 1 <= len(self.name.strip()) <= 100:
            raise InvalidCommandError("Names have from 1 to 100 characters.")
        if self.player and not squadron.aircraft.flyable:
            raise InvalidCommandError("Players can't fly this aircraft.")
        if self.on_leave is not None and self.on_leave != pilot.on_leave:
            self._change_leave(pilot)
        if self.name is not None:
            pilot.name = self.name.strip()
        if self.player is not None:
            pilot.player = self.player

    def _change_leave(self, pilot: Pilot) -> None:
        squadron = self.squadron
        if pilot.on_leave:
            if not squadron.has_unfilled_pilot_slots:
                raise InvalidCommandError(f"{squadron} has no room for another pilot.")
            squadron.return_from_leave(pilot)
        elif pilot.status is PilotStatus.Active:
            squadron.send_on_leave(pilot)
        else:
            raise InvalidCommandError(f"{pilot.name} is {pilot.status.value.lower()}.")


class MoveSquadron(SquadronCommand):
    """Orders a squadron to another base, or None to stay where it is."""

    def __init__(self, squadron: Squadron, destination: ControlPoint | None) -> None:
        super().__init__(squadron)
        self.destination = destination

    def describe(self) -> str:
        return f"move {self.squadron} to {self.destination or self.squadron.location}"

    def _edit(self, context: CommandContext) -> None:
        squadron, events = self.squadron, context.events
        before = {squadron.location, squadron.destination}
        with announced_packages(squadron.coalition, events):
            try:
                if self.destination in (None, squadron.location):
                    if squadron.destination is not None:
                        squadron.cancel_relocation()
                else:
                    self._move(self.destination, context)
            except RuntimeError as ex:
                raise InvalidCommandError(str(ex)) from ex
        for base in before | {squadron.location, squadron.destination}:
            if base is not None:
                events.update_control_point_orders(base)

    def _move(self, destination: ControlPoint | None, context: CommandContext) -> None:
        squadron = self.squadron
        choices = {d.base: d for d in destinations_for(squadron)}
        if destination is None or destination not in choices:
            raise InvalidCommandError(f"{squadron} can't move there.")
        if not choices[destination].is_possible:
            raise InvalidCommandError(f"There isn't enough room at {destination}.")
        if not context.game.settings.enable_transfer_cheat:
            if destination is not squadron.destination:
                squadron.plan_relocation(destination, context.now)
            return
        squadron.destination = None
        squadron.relocate_to(destination)
        for package in squadron.coalition.ato.packages:
            for flight in package.flights:
                if flight.squadron != squadron:
                    continue
                if isinstance(flight.flight_plan, CustomFlightPlan):
                    for waypoint in flight.flight_plan.waypoints:
                        if waypoint.waypoint_type is FlightWaypointType.LANDING_POINT:
                            waypoint.control_point = destination
                            waypoint.position = destination.position
                            break
                try:
                    flight.recreate_flight_plan()
                except PlanningError:
                    logging.exception(f"{flight} can't be planned from {destination}")
                context.events.update_flight(flight)


class SideCommand(Command):
    """Something about a whole side that only the admin does."""

    permission = Permission.ADMINISTER

    def __init__(self, coalition: Coalition) -> None:
        self.coalition = coalition

    @property
    def side(self) -> Player:
        return self.coalition.player


class ConfigureAirWing(SideCommand):
    """Replaces a side's squadrons in the middle of a campaign."""

    def __init__(self, coalition: Coalition, plans: Sequence[SquadronPlan]) -> None:
        super().__init__(coalition)
        self.plans = plans

    def describe(self) -> str:
        return f"CHEAT: configure the {self.side.value} air wing"

    def _apply(self, context: CommandContext) -> None:
        if not context.game.settings.enable_air_wing_adjustments:
            raise InvalidCommandError("This cheat is off in the campaign's settings.")
        try:
            apply_plans(self.coalition, self.plans)
        except AirWingPlanError as ex:
            raise InvalidCommandError(str(ex)) from ex
        # The missions were planned with the squadrons there were.
        self.coalition.initialize_turn(context.game.turn == 0, context.events)
        context.events.begin_new_turn()


def air_wing_file(name: str) -> Path:
    """Where an air wing with a name chosen by the user is kept."""
    return persistency.airwing_dir() / f"{check_file_name(name)}.yaml"


def check_file_name(name: str) -> str:
    name = name.strip()
    if not re.fullmatch(r"[\w\-(),. ]{1,80}", name) or name.endswith("."):
        raise InvalidCommandError(
            "Names can have up to 80 letters, digits, spaces and dashes."
        )
    return name


class SaveAirWing(SideCommand):
    """Writes a planned air wing to a file, to use in another campaign."""

    def __init__(
        self, coalition: Coalition, plans: Sequence[SquadronPlan], name: str
    ) -> None:
        super().__init__(coalition)
        self.plans = plans
        self.name = name

    def describe(self) -> str:
        return f"save an air wing as {self.name}"

    def _apply(self, context: CommandContext) -> None:
        try:
            save_config(self.coalition, self.plans, air_wing_file(self.name))
        except AirWingPlanError as ex:
            raise InvalidCommandError(str(ex)) from ex
        except OSError as ex:
            raise InvalidCommandError("The file couldn't be written.") from ex


class LoadAirWing(SideCommand):
    """Works out what a saved air wing would be like. The campaign stays as it is.

    It is a command because squadrons are created and removed again on the way.
    """

    def __init__(self, coalition: Coalition, name: str) -> None:
        super().__init__(coalition)
        self.name = name
        self.plans: list[SquadronPlan] = []

    def describe(self) -> str:
        return f"look at the saved air wing {self.name}"

    def _apply(self, context: CommandContext) -> None:
        try:
            self.plans = load_config(self.coalition, air_wing_file(self.name))
        except AirWingPlanError as ex:
            raise InvalidCommandError(str(ex)) from ex


@dataclass(frozen=True)
class FactionChanges:
    add: tuple[FactionCategory, str] | None = None
    remove: tuple[FactionCategory, str] | None = None
    doctrine: str | None = None
    has_jtac: bool | None = None


def change_faction(
    faction: Faction, changes: FactionChanges, used_by: Coalition | None = None
) -> None:
    """Keeps what the coalition already uses, if there is one yet."""
    doctrine = None
    if changes.doctrine is not None:
        doctrine = next((d for d in ALL_DOCTRINES if d.name == changes.doctrine), None)
        if doctrine is None:
            raise InvalidCommandError("There is no such doctrine.")
    try:
        if changes.remove is not None:
            item = find_in(faction, *changes.remove)
            if used_by is not None and (reason := usage_of(used_by, item)):
                raise InvalidCommandError(f"{item} is still in use: {reason}.")
            remove_from(faction, *changes.remove)
        if changes.add is not None:
            add_to(faction, *changes.add)
    except KeyError as ex:
        raise InvalidCommandError("There is no such unit.") from ex
    if doctrine is not None:
        faction.doctrine = doctrine
    if changes.has_jtac is not None:
        faction.has_jtac = changes.has_jtac


class EditFaction(SideCommand):
    """Changes what a side can buy from now on."""

    def __init__(self, coalition: Coalition, changes: FactionChanges) -> None:
        super().__init__(coalition)
        self.changes = changes

    def describe(self) -> str:
        return f"change the {self.side.value} faction"

    def _apply(self, context: CommandContext) -> None:
        faction = self.coalition.faction
        change_faction(faction, self.changes, self.coalition)
        # What can be bought was worked out from the faction when the game started.
        self.coalition.armed_forces = ArmedForces(faction)
        context.events.update_status(self.side)
