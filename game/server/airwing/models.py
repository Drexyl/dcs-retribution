"""What the air wing and squadron windows show."""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from pydantic import BaseModel

from game.ato import FlightType
from game.commands.economy import can_manage
from game.commands.errors import InvalidCommandError
from game.commands.revisions import REVISIONS
from game.dcs.aircrafttype import AircraftType
from game.intel.knowledge import known_name
from game.server.bases.models import TradeableJs, squadron_tradeable
from game.server.lookups import find_control_point
from game.server.planning.packages import NamedJs
from game.server.units.routes import thumbnail_name
from game.squadrons import Squadron
from game.squadrons.airwingplan import (
    MAX_SQUADRON_SIZE,
    SquadronPlan,
    available_aircraft,
    can_be_based_at,
    can_have_players,
    plan_for,
)
from game.squadrons.liveries import (
    available_liveries,
    has_livery_overrides,
    liveries_for,
    shown_livery,
)
from game.squadrons.pilot import Pilot, PilotStatus
from game.squadrons.relocation import destinations_for
from game.theater import ParkingType, Player
from game.viewer import Permission, Viewer

if TYPE_CHECKING:
    from game import Game
    from game.coalition import Coalition


class SquadronSummaryJs(BaseModel):
    id: UUID
    name: str
    aircraft: str
    thumbnail: str | None
    base: str
    #: Where it is moving to.
    destination: str | None
    pilots: int
    owned: int
    #: Aircraft with a crew that have no mission.
    available: int

    class Config:
        title = "SquadronSummary"

    @staticmethod
    def of(squadron: Squadron) -> SquadronSummaryJs:
        moving_to = squadron.destination
        return SquadronSummaryJs(
            id=squadron.id,
            name=str(squadron),
            aircraft=squadron.aircraft.display_name,
            thumbnail=thumbnail_name(squadron.aircraft),
            base=squadron.location.name,
            destination=None if moving_to is None else moving_to.name,
            pilots=len(squadron.living_pilots),
            owned=squadron.owned_aircraft,
            available=squadron.untasked_crewed_aircraft,
        )


class AirframeUseJs(BaseModel):
    """What one aircraft is doing this turn."""

    base: str
    aircraft: str
    task: str
    target: str
    pilot: str
    player: bool

    class Config:
        title = "AirframeUse"


def airframes_of(coalition: Coalition) -> list[AirframeUseJs]:
    idle = [
        AirframeUseJs(
            base=squadron.location.name,
            aircraft=squadron.aircraft.display_name,
            task="Idle",
            target="",
            pilot="",
            player=False,
        )
        for squadron in coalition.air_wing.iter_squadrons()
        for _ in range(squadron.untasked_aircraft)
    ]
    busy = [
        AirframeUseJs(
            base=flight.departure.name,
            aircraft=flight.unit_type.display_name,
            task=flight.flight_type.value,
            target=known_name(coalition, package.target),
            pilot="Nobody" if member.pilot is None else member.pilot.name,
            player=member.pilot is not None and member.pilot.player,
        )
        for package in list(coalition.ato.packages)
        for flight in package.flights
        for member in flight.iter_members()
    ]
    return idle + busy


class AirWingJs(BaseModel):
    side: Player
    squadrons: list[SquadronSummaryJs]
    airframes: list[AirframeUseJs]
    #: The admin can replace squadrons, if the campaign's cheats allow it.
    can_configure: bool

    class Config:
        title = "AirWing"

    @staticmethod
    def of(coalition: Coalition, viewer: Viewer) -> AirWingJs:
        return AirWingJs(
            side=coalition.player,
            squadrons=[
                SquadronSummaryJs.of(s)
                for s in sorted(
                    coalition.air_wing.iter_squadrons(),
                    key=lambda s: (s.aircraft.display_name, s.name),
                )
            ],
            airframes=airframes_of(coalition),
            can_configure=viewer.has(Permission.ADMINISTER)
            and coalition.game.settings.enable_air_wing_adjustments,
        )


class RosterPilotJs(BaseModel):
    #: The pilot's place in the roster.
    number: int
    name: str
    player: bool
    alive: bool
    status: str
    skill: str
    missions: int
    on_leave: bool
    can_change_leave: bool

    class Config:
        title = "RosterPilot"

    @staticmethod
    def of(squadron: Squadron, number: int, pilot: Pilot) -> RosterPilotJs:
        return RosterPilotJs(
            number=number,
            name=pilot.name,
            player=pilot.player,
            alive=pilot.alive,
            status=pilot.status.value,
            skill=squadron.pilot_skill(pilot).value,
            missions=pilot.record.missions_flown,
            on_leave=pilot.on_leave,
            can_change_leave=pilot.status is PilotStatus.Active
            or (pilot.on_leave and squadron.has_unfilled_pilot_slots),
        )


class DestinationJs(BaseModel):
    id: UUID
    name: str
    #: How many more aircraft fit.
    room: int
    possible: bool

    class Config:
        title = "SquadronDestination"


class TaskChoiceJs(BaseModel):
    task: FlightType
    auto: bool

    class Config:
        title = "SquadronTask"


class SquadronWindowJs(BaseModel):
    id: UUID
    revision: str
    name: str
    side: Player
    aircraft: str
    unit_type: str
    base: NamedJs
    base_revision: str
    can_manage: bool
    flyable: bool

    initial: int
    owned: int
    destroyed: int
    purchased: int

    primary_task: FlightType
    tasks: list[TaskChoiceJs]
    livery: str | None
    use_livery_set: bool
    has_livery_set: bool
    has_livery_overrides: bool
    liveries: list[NamedLiveryJs]
    pilots: list[RosterPilotJs]

    destination_id: UUID | None
    destinations: list[DestinationJs]
    room_at_base: int
    #: Squadrons that don't fit where they are or are going.
    parking_warnings: list[str]
    #: Null for those who can't trade.
    trade: TradeableJs | None
    budget: float

    class Config:
        title = "SquadronWindow"

    @staticmethod
    def for_viewer(squadron: Squadron, viewer: Viewer) -> SquadronWindowJs:
        game = squadron.coalition.game
        # Both must be read before anything else.
        revision = REVISIONS.of(squadron.id)
        base_revision = REVISIONS.of(squadron.location.id)
        liveries = available_liveries(squadron)
        manages = can_manage(game, viewer, squadron.player)
        choices = list(destinations_for(squadron)) if manages else []
        warnings = [
            f"There isn't enough parking at {choice.base} for "
            + ", ".join(f"{s} ({s.aircraft})" for s in choice.room.overflowing)
            for choice in choices
            if choice.room.overflowing
        ]
        parking = ParkingType().from_squadron(squadron)
        aircraft, moving_to = squadron.aircraft, squadron.destination
        return SquadronWindowJs(
            id=squadron.id,
            revision=revision,
            name=str(squadron),
            side=squadron.player,
            aircraft=aircraft.display_name,
            unit_type=aircraft.variant_id,
            base=NamedJs(id=squadron.location.id, name=squadron.location.name),
            base_revision=base_revision,
            can_manage=manages,
            flyable=aircraft.flyable,
            initial=squadron.initial_aircraft,
            owned=squadron.owned_aircraft,
            destroyed=squadron.destroyed_aircraft,
            purchased=squadron.purchased_aircraft,
            primary_task=squadron.primary_task,
            tasks=[
                TaskChoiceJs(task=t, auto=squadron.can_auto_assign(t))
                for t in FlightType
                if squadron.capable_of(t)
            ],
            livery=shown_livery(squadron.livery, liveries),
            use_livery_set=squadron.use_livery_set,
            has_livery_set=bool(squadron.livery_set),
            has_livery_overrides=has_livery_overrides(squadron),
            liveries=NamedLiveryJs.all_in(liveries),
            pilots=[
                RosterPilotJs.of(squadron, number, pilot)
                for number, pilot in enumerate(list(squadron.current_roster))
            ],
            destination_id=None if moving_to is None else moving_to.id,
            destinations=[
                DestinationJs(
                    id=c.base.id,
                    name=c.base.name,
                    room=c.room.free,
                    possible=c.is_possible,
                )
                for c in choices
            ],
            room_at_base=squadron.location.unclaimed_parking(parking),
            parking_warnings=warnings,
            trade=squadron_tradeable(squadron) if manages else None,
            budget=squadron.coalition.budget,
        )


class NamedLiveryJs(BaseModel):
    id: str
    name: str

    class Config:
        title = "LiveryChoice"

    @staticmethod
    def all_in(liveries: dict[str, str]) -> list[NamedLiveryJs]:
        return [NamedLiveryJs(id=i, name=n) for i, n in liveries.items()]


class SquadronPlanJs(BaseModel):
    """One squadron of an air wing that is being put together."""

    #: Null for a squadron that doesn't exist yet.
    id: UUID | None
    aircraft: str
    #: The preset it is created from, or null to make one up.
    preset: str | None
    name: str
    nickname: str | None
    livery: str | None
    use_livery_set: bool
    has_livery_set: bool = False
    max_size: int
    primary_task: FlightType
    auto_tasks: list[FlightType]
    base_id: UUID
    players: list[str]

    class Config:
        title = "SquadronPlan"

    @staticmethod
    def of(plan: SquadronPlan, has_livery_set: bool) -> SquadronPlanJs:
        return SquadronPlanJs(
            id=plan.id,
            aircraft=plan.aircraft.variant_id,
            preset=plan.preset,
            name=plan.name,
            nickname=plan.nickname,
            livery=plan.livery,
            use_livery_set=plan.use_livery_set,
            has_livery_set=has_livery_set,
            max_size=plan.max_size,
            primary_task=plan.primary_task,
            auto_tasks=[t for t in FlightType if t in plan.auto_tasks],
            base_id=plan.base.id,
            players=list(plan.players),
        )

    def to_plan(self, game: Game, viewer: Viewer) -> SquadronPlan:
        try:
            aircraft = AircraftType.named(self.aircraft)
        except KeyError:
            raise InvalidCommandError(f"There is no aircraft named {self.aircraft}.")
        players = tuple(name.strip() for name in self.players if name.strip())
        return SquadronPlan(
            id=self.id,
            aircraft=aircraft,
            preset=self.preset,
            name=self.name,
            nickname=self.nickname,
            livery=self.livery,
            use_livery_set=self.use_livery_set,
            max_size=self.max_size,
            primary_task=self.primary_task,
            auto_tasks=frozenset(self.auto_tasks),
            base=find_control_point(game, viewer, self.base_id),
            players=players,
        )


class PresetJs(BaseModel):
    name: str
    nickname: str | None
    livery: str | None
    has_livery_set: bool
    players: list[str]

    class Config:
        title = "SquadronPreset"


class SetupBaseJs(BaseModel):
    id: UUID
    name: str
    #: How many of the aircraft there are places for.
    parking: int
    #: How many places are large enough, or null if that isn't known.
    fitting: int | None

    class Config:
        title = "SquadronBase"


class SetupAircraftJs(BaseModel):
    """What a squadron with some type of aircraft can be like."""

    id: str
    name: str
    thumbnail: str | None
    can_be_added: bool
    can_have_players: bool
    tasks: list[FlightType]
    bases: list[SetupBaseJs]
    liveries: list[NamedLiveryJs]
    #: Including those in use, because their squadron might be removed.
    presets: list[PresetJs]

    class Config:
        title = "SquadronAircraft"


def planned_squadrons(coalition: Coalition) -> list[SquadronPlanJs]:
    return [
        SquadronPlanJs.of(plan_for(s), bool(s.livery_set))
        for s in coalition.air_wing.iter_squadrons()
    ]


class AirWingSetupJs(BaseModel):
    side: Player
    squadrons: list[SquadronPlanJs]
    aircraft: list[SetupAircraftJs]
    default_size: int
    max_size: int
    nicknames: list[str]
    #: False while a new game is being set up, when squadrons don't have aircraft.
    in_campaign: bool

    class Config:
        title = "AirWingSetup"

    @staticmethod
    def of(coalition: Coalition, in_campaign: bool) -> AirWingSetupJs:
        from game.campaignloader.campaignairwingconfig import DEFAULT_SQUADRON_SIZE

        air_wing = coalition.air_wing
        addable = available_aircraft(coalition)
        shown = {a.variant_id: a for a in addable}
        shown.update({a.variant_id: a for a, s in air_wing.squadrons.items() if s})
        return AirWingSetupJs(
            side=coalition.player,
            squadrons=planned_squadrons(coalition),
            aircraft=[
                _setup_aircraft(coalition, a, a in addable)
                for a in sorted(shown.values(), key=lambda a: a.display_name)
            ],
            default_size=DEFAULT_SQUADRON_SIZE,
            max_size=MAX_SQUADRON_SIZE,
            # Chosen here, because the names come with the app.
            nicknames=sorted(
                {air_wing.squadron_def_generator.random_nickname() for _ in range(100)}
            ),
            in_campaign=in_campaign,
        )


def _setup_aircraft(
    coalition: Coalition, aircraft: AircraftType, can_be_added: bool
) -> SetupAircraftJs:
    game = coalition.game
    liveries = liveries_for(aircraft, coalition.faction)
    parking = ParkingType().from_aircraft(
        aircraft, game.settings.ground_start_ai_planes
    )
    return SetupAircraftJs(
        id=aircraft.variant_id,
        name=aircraft.display_name,
        thumbnail=thumbnail_name(aircraft),
        can_be_added=can_be_added,
        can_have_players=can_have_players(coalition, aircraft),
        tasks=sorted(aircraft.iter_task_capabilities(), key=lambda t: t.value),
        bases=[
            SetupBaseJs(
                id=base.id,
                name=base.name,
                parking=base.total_aircraft_parking(parking),
                fitting=(
                    None
                    if base.dcs_airport is None
                    else len(
                        base.dcs_airport.free_parking_slots(aircraft.dcs_unit_type)
                    )
                ),
            )
            for base in sorted(
                game.theater.control_points_for(coalition.player), key=str
            )
            if can_be_based_at(aircraft, base)
        ],
        liveries=NamedLiveryJs.all_in(liveries),
        presets=[
            PresetJs(
                name=d.name,
                nickname=d.nickname,
                livery=shown_livery(d.livery, liveries),
                has_livery_set=bool(d.livery_set),
                players=[p.name for p in d.pilot_pool if p.player],
            )
            for d in sorted(
                coalition.air_wing.squadron_defs.get(aircraft, []), key=lambda d: d.name
            )
        ],
    )


SquadronWindowJs.model_rebuild()
