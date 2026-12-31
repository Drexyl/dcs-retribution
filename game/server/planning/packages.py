"""What the package editor shows."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from pydantic import BaseModel

from game.ato import FlightType
from game.ato.loadouts import Loadout
from game.ato.starttype import StartType
from game.commands.flightediting import divert_fields_for, tasks_against
from game.commands.packageediting import (
    NOT_WITH_CAS,
    PRIMARY_TASKS,
    SUPPORT_TASKS,
    capable_squadrons,
    largest_flight,
)
from game.commands.revisions import REVISIONS
from game.dcs.aircrafttype import AircraftType
from game.intel.knowledge import known_name, known_targets
from game.logistics.depot import Depot
from game.radio.allocations import CommsAllocations
from game.server.ato.models import AtoFlightJs
from game.theater import Player
from .comms import FrequencyJs

if TYPE_CHECKING:
    from game.ato import Package
    from game.coalition import Coalition

ESCORT_TASKS = frozenset({FlightType.ESCORT, FlightType.SEAD_ESCORT})


class NamedJs(BaseModel):
    """Something to choose from a list."""

    id: UUID
    name: str

    class Config:
        title = "NamedItem"


class PackageEditorJs(BaseModel):
    id: UUID
    revision: str
    side: Player
    target: str
    task: str
    custom_name: str | None
    time_over_target: datetime
    auto_asap: bool
    #: False once part of it has started.
    can_retime: bool
    frequency: FrequencyJs | None
    flights: list[AtoFlightJs]
    #: There is nobody to escort, so the flights would have nothing to do.
    only_escorts: bool

    class Config:
        title = "PackageEditor"

    @staticmethod
    def for_package(coalition: Coalition, package: Package) -> PackageEditorJs:
        revision = REVISIONS.of(package.id)
        flights = list(package.flights)
        return PackageEditorJs(
            id=package.id,
            revision=revision,
            side=coalition.player,
            target=known_name(coalition, package.target),
            task=package.package_description,
            custom_name=package.custom_name,
            time_over_target=package.time_over_target,
            auto_asap=package.auto_asap,
            can_retime=package.all_flights_waiting_for_start(),
            frequency=FrequencyJs.of(
                package,
                package.frequency,
                CommsAllocations(coalition.game, coalition),
            ),
            flights=[AtoFlightJs.for_flight(f) for f in flights],
            only_escorts=bool(flights)
            and all(f.flight_type in ESCORT_TASKS for f in flights),
        )


class LoadoutJs(BaseModel):
    name: str
    #: A line for each pylon.
    contents: list[str]

    class Config:
        title = "StoredLoadout"

    @staticmethod
    def of(loadout: Loadout) -> LoadoutJs:
        return LoadoutJs(
            name=loadout.name,
            contents=[
                f"Pylon {number}: {weapon.name if weapon else 'Empty'}"
                for number, weapon in sorted(loadout.pylons.items())
            ],
        )


class SquadronChoiceJs(BaseModel):
    id: UUID
    name: str
    base: str
    available: int
    #: How many more full aircraft the base has fuel for. Null if it never runs out.
    fuel_for: int | None
    max_size: int
    #: The only way that flights from this base can start, if it is limited.
    start_type: StartType | None

    class Config:
        title = "SquadronChoice"


class AircraftChoiceJs(BaseModel):
    name: str
    squadrons: list[SquadronChoiceJs]
    loadouts: list[LoadoutJs]
    default_loadout: str | None
    divert_fields: list[NamedJs]

    class Config:
        title = "AircraftChoice"

    @staticmethod
    def for_aircraft(
        coalition: Coalition, task: FlightType, aircraft: AircraftType
    ) -> AircraftChoiceJs:
        loadouts = list(Loadout.iter_for_aircraft(aircraft))
        names = {loadout.name for loadout in loadouts}
        return AircraftChoiceJs(
            name=aircraft.variant_id,
            squadrons=[
                SquadronChoiceJs(
                    id=s.id,
                    name=str(s),
                    base=s.location.name,
                    available=s.untasked_aircraft,
                    fuel_for=Depot(s.location).sorties_left(s),
                    max_size=largest_flight(s),
                    start_type=s.location.required_aircraft_start_type,
                )
                for s in capable_squadrons(coalition, task, aircraft)
            ],
            loadouts=[LoadoutJs.of(loadout) for loadout in loadouts],
            default_loadout=next(
                (n for n in Loadout.default_loadout_names_for(task) if n in names),
                None,
            ),
            divert_fields=[
                NamedJs(id=cp.id, name=cp.name)
                for cp in divert_fields_for(coalition, aircraft)
            ],
        )


class NewFlightOptionsJs(BaseModel):
    """What can be added to a package, for one of its possible tasks."""

    tasks: list[FlightType]
    task: FlightType | None
    aircraft: list[AircraftChoiceJs]
    default_start_type: StartType

    class Config:
        title = "NewFlightOptions"

    @staticmethod
    def for_package(
        coalition: Coalition, package: Package, task: FlightType | None
    ) -> NewFlightOptionsJs:
        tasks = tasks_against(package.target, coalition)
        if task not in tasks:
            task = tasks[0] if tasks else None
        return NewFlightOptionsJs(
            tasks=tasks,
            task=task,
            aircraft=(
                []
                if task is None
                else [
                    AircraftChoiceJs.for_aircraft(coalition, task, aircraft)
                    for aircraft in coalition.air_wing.best_available_aircrafts_for(
                        task
                    )
                ]
            ),
            default_start_type=coalition.game.settings.start_type_for(
                task or FlightType.BARCAP, has_players=False
            ),
        )


class AutoTaskJs(BaseModel):
    task: FlightType
    default_size: int
    aircraft: list[str]
    #: Whether it can go with a CAS flight, which stays over friendly troops.
    with_cas: bool

    class Config:
        title = "AutoTask"


class AutoPackageOptionsJs(BaseModel):
    primary: list[AutoTaskJs]
    support: list[AutoTaskJs]

    class Config:
        title = "AutoPackageOptions"

    @staticmethod
    def for_package(coalition: Coalition, package: Package) -> AutoPackageOptionsJs:
        targets = len(known_targets(coalition, package.target))
        primary_size = max(1, min(4, targets // 2)) if targets else 4

        def option(task: FlightType, size: int) -> AutoTaskJs:
            aircraft = coalition.air_wing.best_available_aircrafts_for(task)
            return AutoTaskJs(
                task=task,
                default_size=size,
                aircraft=[a.variant_id for a in aircraft],
                with_cas=task not in NOT_WITH_CAS,
            )

        possible = tasks_against(package.target, coalition)
        alone = {FlightType.REFUELING, FlightType.RECOVERY}
        return AutoPackageOptionsJs(
            primary=[option(t, primary_size) for t in possible if t in PRIMARY_TASKS],
            support=[option(t, 1 if t in alone else 2) for t in SUPPORT_TASKS],
        )
