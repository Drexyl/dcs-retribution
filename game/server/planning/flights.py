"""What the flight editor shows."""

from __future__ import annotations

from datetime import datetime
from typing import Any, TYPE_CHECKING
from uuid import UUID

from pydantic import BaseModel

from game.ato import FlightType
from game.ato.flightmember import FlightMember
from game.ato.flightwaypoint import FlightWaypoint
from game.ato.flightwaypointtype import FlightWaypointType
from game.ato.loadouts import Loadout
from game.ato.memberproperties import offered_values
from game.ato.starttype import StartType
from game.commands.flightediting import (
    MAX_FLIGHT_SIZE,
    alternative_squadrons,
    available_tasks,
    bulk_altitude_applies,
    divert_fields,
    editable_properties,
    fitted_loadout,
    has_tacan,
    property_date_limit,
    radio_ranges,
    weapon_laser_codes,
    weapons_by_pylon,
)
from game.commands.revisions import REVISIONS
from game.intel.knowledge import known_name
from game.logistics.depot import Depot, flight_needs
from game.radio.allocations import CommsAllocations
from game.server.ato.models import startup_time
from game.server.units.routes import thumbnail_name
from game.squadrons.liveries import available_liveries, has_livery_overrides
from game.theater import Player
from .comms import CallsignJs, FrequencyJs, TacanJs
from .packages import LoadoutJs, NamedJs

if TYPE_CHECKING:
    from game.ato import Flight
    from game.data.weapons import Weapon
    from game.squadrons import Pilot, Squadron


def pilot_number(squadron: Squadron, pilot: Pilot) -> int:
    """Pilots have no IDs, but the roster only ever grows during a turn."""
    for number, other in enumerate(squadron.current_roster):
        if other is pilot:
            return number
    raise ValueError(f"{pilot.name} isn't in {squadron}")


class PilotJs(BaseModel):
    number: int
    name: str
    player: bool

    class Config:
        title = "PilotChoice"

    @staticmethod
    def of(squadron: Squadron, pilot: Pilot) -> PilotJs:
        return PilotJs(
            number=pilot_number(squadron, pilot), name=pilot.name, player=pilot.player
        )


class CarriedWeaponJs(BaseModel):
    pylon: int
    #: None if the pylon is empty.
    clsid: str | None
    name: str
    configurable: bool

    class Config:
        title = "CarriedWeapon"


class LaserCodeJs(BaseModel):
    code: int
    label: str

    class Config:
        title = "LaserCodeChoice"


class FlightMemberJs(BaseModel):
    pilot: PilotJs | None
    #: The stored loadout it was given. Meaningless for a custom one.
    loadout: str
    custom_loadout: bool
    weapons: list[CarriedWeaponJs]
    #: Only the ones that were changed from their defaults.
    properties: dict[str, Any]
    livery: str | None
    use_livery_set: bool
    own_laser_code: int | None
    weapon_laser_code: int | None
    laser_codes: list[LaserCodeJs]

    class Config:
        title = "FlightMember"

    @staticmethod
    def of(flight: Flight, member: FlightMember, pylons: list[int]) -> FlightMemberJs:
        loadout = fitted_loadout(flight, member, member.loadout)

        def carried(number: int, weapon: Weapon | None) -> CarriedWeaponJs:
            return CarriedWeaponJs(
                pylon=number,
                clsid=weapon.clsid if weapon else None,
                name=weapon.name if weapon else "Empty",
                configurable=weapon is not None and weapon.has_settings(),
            )

        own, weapon_code = member.tgp_laser_code, member.weapon_laser_code
        return FlightMemberJs(
            pilot=(
                None
                if member.pilot is None
                else PilotJs.of(flight.squadron, member.pilot)
            ),
            loadout=member.loadout.name,
            custom_loadout=member.loadout.is_custom,
            weapons=[carried(n, loadout.pylons.get(n)) for n in pylons],
            properties=member.properties,
            livery=member.livery,
            use_livery_set=member.use_livery_set,
            own_laser_code=own.code if own else None,
            weapon_laser_code=weapon_code.code if weapon_code else None,
            laser_codes=[
                LaserCodeJs(code=code.code, label=label)
                for code, label in weapon_laser_codes(flight, member)
            ],
        )


class PlannedWaypointJs(BaseModel):
    name: str
    #: The automatic name, which clearing the name goes back to.
    default_name: str
    description: str
    altitude_ft: int
    #: "AGL" or "MSL".
    altitude_reference: str
    timing: str
    #: Moved when the cruise altitude is set.
    cruise: bool

    class Config:
        title = "PlannedWaypoint"

    @staticmethod
    def for_flight(flight: Flight) -> list[PlannedWaypointJs]:
        plan = flight.flight_plan
        result = []
        last: tuple[FlightWaypoint, datetime] | None = None
        for waypoint in plan.waypoints:
            prefix, time = "", None
            try:
                if waypoint.waypoint_type is FlightWaypointType.TAKEOFF:
                    time = plan.takeoff_time()
                else:
                    time = plan.tot_for_waypoint(waypoint)
                    if time is None:
                        prefix = "Depart "
                        time = plan.depart_time_for_waypoint(waypoint)
                    if time is None and last is not None:
                        prefix = ""
                        time = last[1] + plan.travel_time_between_waypoints(
                            last[0], waypoint
                        )
            except Exception:
                # Such as an escort whose package was ordered home.
                time = None
            if time is not None:
                last = (waypoint, time)
            result.append(
                PlannedWaypointJs(
                    name=waypoint.display_name.strip() or waypoint.name,
                    default_name=waypoint.pretty_name.strip() or waypoint.name,
                    description=waypoint.description,
                    altitude_ft=round(waypoint.alt.feet),
                    altitude_reference=(
                        "AGL" if waypoint.alt_type == "RADIO" else "MSL"
                    ),
                    timing="" if time is None else f"{prefix}{time:%H:%M:%S}",
                    cruise=bulk_altitude_applies(waypoint),
                )
            )
        return result


class FlightEditorJs(BaseModel):
    id: UUID
    revision: str
    package_id: UUID
    package: str
    side: Player
    task: FlightType
    custom_name: str | None
    aircraft: str
    thumbnail: str | None
    squadron: str
    flyable: bool
    departure: str
    arrival: str
    divert_id: UUID | None
    #: False once it has started, when nothing can be changed.
    editable: bool
    startup_time: datetime | None
    tot_offset_seconds: int
    start_type: StartType
    #: The base only allows this one.
    start_type_fixed: bool
    max_size: int
    members: list[FlightMemberJs]
    #: Those who aren't in a flight yet.
    pilots: list[PilotJs]
    same_loadout: bool
    same_livery: bool
    fuel_kg: float
    #: Null if the base never runs out of anything.
    supplies: FlightSuppliesJs | None
    frequency: FrequencyJs | None
    callsign: CallsignJs | None
    has_tacan: bool
    tacan: TacanJs | None
    #: Custom plans don't follow the package's timing.
    custom_plan: bool
    waypoints: list[PlannedWaypointJs]

    class Config:
        title = "FlightEditor"

    @staticmethod
    def for_flight(flight: Flight) -> FlightEditorJs:
        # Must be read before anything else. See RevisionTracker.of.
        revision = REVISIONS.of(flight.id)
        coalition, squadron = flight.coalition, flight.squadron
        package = flight.package
        allocations = CommsAllocations(coalition.game, coalition)
        pylons = sorted(flight.unit_type.dcs_unit_type.pylons)
        required = flight.departure.required_aircraft_start_type
        pilots = [PilotJs.of(squadron, p) for p in list(squadron.available_pilots)]
        return FlightEditorJs(
            id=flight.id,
            revision=revision,
            package_id=package.id,
            package=f"{package.package_description} "
            f"{known_name(coalition, package.target)}",
            side=coalition.player,
            task=flight.flight_type,
            custom_name=flight.custom_name,
            aircraft=flight.unit_type.variant_id,
            thumbnail=thumbnail_name(flight.unit_type),
            squadron=str(squadron),
            flyable=flight.unit_type.flyable,
            departure=flight.departure.name,
            arrival=flight.arrival.name,
            divert_id=flight.divert.id if flight.divert else None,
            editable=flight.state.cancelable,
            startup_time=startup_time(flight),
            tot_offset_seconds=round(flight.flight_plan.tot_offset.total_seconds()),
            start_type=flight.start_type,
            start_type_fixed=required is not None,
            max_size=min(MAX_FLIGHT_SIZE, flight.count + squadron.untasked_aircraft),
            members=[
                FlightMemberJs.of(flight, m, pylons)
                for m in list(flight.iter_members())
            ],
            # Players first, then by name.
            pilots=sorted(pilots, key=lambda p: (not p.player, p.name)),
            same_loadout=flight.use_same_loadout_for_all_members,
            same_livery=flight.use_same_livery_for_all_members,
            fuel_kg=flight.fuel,
            supplies=FlightSuppliesJs.of(flight),
            frequency=FrequencyJs.of(flight, flight.frequency, allocations),
            callsign=CallsignJs.of(flight),
            has_tacan=has_tacan(flight),
            tacan=TacanJs.of(flight, allocations) if has_tacan(flight) else None,
            custom_plan=flight.flight_plan.is_custom,
            waypoints=PlannedWaypointJs.for_flight(flight),
        )


class FlightWeaponJs(BaseModel):
    name: str
    needed: int
    #: Without this flight's.
    available: int

    class Config:
        title = "FlightWeapon"


class FlightSuppliesJs(BaseModel):
    """What a flight takes from its base, and what is there for it. In tonnes."""

    base: str
    fuel_needed: float
    fuel_available: float
    munitions_needed: float
    munitions_available: float
    weapons: list[FlightWeaponJs]

    class Config:
        title = "FlightSupplies"

    @staticmethod
    def of(flight: Flight) -> FlightSuppliesJs | None:
        depot = Depot(flight.departure, without=flight)
        if not depot.supplied:
            return None
        needs, free = flight_needs(flight, depot.counted), depot.free
        return FlightSuppliesJs(
            base=flight.departure.name,
            fuel_needed=needs.fuel,
            fuel_available=free.fuel,
            munitions_needed=needs.munitions,
            munitions_available=free.munitions,
            weapons=[
                FlightWeaponJs(name=n, needed=c, available=free.weapons.get(n, 0))
                for n, c in sorted(needs.weapons.items())
            ],
        )


class RadioRangeJs(BaseModel):
    min_mhz: float
    #: Not included.
    max_mhz: float
    step_mhz: float
    modulation: str

    class Config:
        title = "RadioRange"


class WeaponJs(BaseModel):
    clsid: str
    name: str

    class Config:
        title = "WeaponChoice"


class PylonJs(BaseModel):
    number: int
    weapons: list[WeaponJs]

    class Config:
        title = "Pylon"


class PropertyChoiceJs(BaseModel):
    value: Any
    label: str

    class Config:
        title = "AircraftPropertyChoice"


class PropertyJs(BaseModel):
    id: str
    label: str
    #: "checkbox", "comboList", "slider", "spinbox" or "editbox".
    control: str
    default: Any
    minimum: float | None
    maximum: float | None
    choices: list[PropertyChoiceJs]

    class Config:
        title = "AircraftProperty"


class LiveryJs(BaseModel):
    id: str
    name: str

    class Config:
        title = "Livery"


class FlightOptionsJs(BaseModel):
    """The choices that don't change while a flight is being edited.

    Kept apart from the rest because there are hundreds of weapons.
    """

    tasks: list[FlightType]
    start_types: list[StartType]
    divert_fields: list[NamedJs]
    squadrons: list[NamedJs]
    loadouts: list[LoadoutJs]
    default_loadout: str
    pylons: list[PylonJs]
    properties: list[PropertyJs]
    liveries: list[LiveryJs]
    #: Liveries that the squadron rotates through.
    has_livery_set: bool
    has_livery_overrides: bool
    max_fuel_kg: float
    callsigns: list[str]
    radio_ranges: list[RadioRangeJs]
    max_altitude_ft: int

    class Config:
        title = "FlightOptions"

    @staticmethod
    def for_flight(flight: Flight) -> FlightOptionsJs:
        squadron = flight.squadron
        limit = property_date_limit(flight)
        return FlightOptionsJs(
            tasks=available_tasks(flight),
            start_types=list(StartType),
            divert_fields=[
                NamedJs(id=cp.id, name=cp.name) for cp in divert_fields(flight)
            ],
            squadrons=[
                NamedJs(id=s.id, name=f"{s.name} - {s.aircraft.variant_id}")
                for s in alternative_squadrons(flight)
            ],
            loadouts=sorted(
                (LoadoutJs.of(loadout) for loadout in Loadout.iter_for(flight)),
                key=lambda loadout: loadout.name,
            ),
            default_loadout=Loadout.default_for(flight).name,
            pylons=[
                PylonJs(
                    number=number,
                    weapons=[WeaponJs(clsid=w.clsid, name=w.name) for w in weapons],
                )
                for number, weapons in weapons_by_pylon(flight).items()
            ],
            properties=[
                PropertyJs(
                    id=prop.identifier,
                    label=prop.label or prop.identifier,
                    control=prop.control,
                    default=prop.default,
                    minimum=prop.minimum,
                    maximum=prop.maximum,
                    choices=[
                        PropertyChoiceJs(value=value, label=label)
                        for value, label in offered_values(
                            flight.unit_type, prop, limit
                        ).items()
                    ],
                )
                for prop in editable_properties(flight)
            ],
            liveries=[
                LiveryJs(id=ident, name=name)
                for ident, name in available_liveries(squadron).items()
            ],
            has_livery_set=bool(squadron.livery_set),
            has_livery_overrides=has_livery_overrides(squadron),
            max_fuel_kg=flight.unit_type.dcs_unit_type.fuel_max,
            callsigns=flight.available_callsigns,
            radio_ranges=[
                RadioRangeJs(
                    min_mhz=r.minimum.mhz,
                    max_mhz=r.maximum.mhz,
                    step_mhz=r.step.mhz,
                    modulation=r.modulation.name,
                )
                for r in radio_ranges(flight)
            ],
            max_altitude_ft=60000,
        )


class WeaponSettingChoiceJs(BaseModel):
    value: Any
    label: str

    class Config:
        title = "WeaponSettingChoice"


class WeaponSettingJs(BaseModel):
    id: str
    label: str
    #: "comboList", "spinbox" or "doubleSpinbox".
    control: str
    value: Any
    unit: str
    read_only: bool
    minimum: float | None
    maximum: float | None
    choices: list[WeaponSettingChoiceJs]

    class Config:
        title = "WeaponSetting"


#: Beyond this, a limit is DCS's way of writing "none", and the setting is internal.
ABSURD_LIMIT = 1_000_000_000_000


def weapon_settings(flight: Flight, index: int, pylon: int) -> list[WeaponSettingJs]:
    if not 0 <= index < flight.count:
        return []
    member = flight.roster.members[index]
    loadout = fitted_loadout(flight, member, member.loadout)
    weapon = loadout.pylons.get(pylon)
    if weapon is None:
        return []
    settings = weapon.create_settings(loadout.pylon_settings.get(pylon))
    if settings is None:
        return []
    return [
        WeaponSettingJs(
            id=s.id,
            label=s.label,
            control=s.control,
            value=s.current_value,
            unit=s.dimension or "",
            read_only=s.read_only,
            minimum=s.min_value,
            maximum=s.max_value,
            choices=[
                WeaponSettingChoiceJs(value=v["id"], label=str(v["dispName"]))
                for v in s.values
            ],
        )
        for s in settings.get_visible_settings()
        if s.control in ("comboList", "spinbox", "doubleSpinbox")
        and not (s.max_value and s.max_value >= ABSURD_LIMIT)
    ]
