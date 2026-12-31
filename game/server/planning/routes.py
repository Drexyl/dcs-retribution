"""The package and flight editors."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel
from starlette.responses import Response

from game import Game
from game.ato import Flight, FlightType
from game.ato.flightwaypoint import FlightWaypoint
from game.ato.knownplaces import known_places
from game.ato.starttype import StartType
from game.commands.errors import InvalidCommandError
from game.commands.flightediting import (
    AddReturnToBase,
    AddWaypoints,
    BackUpLoadouts,
    ChangeSquadron,
    ChangeTask,
    ConfigureWeapon,
    CustomPlanNeededError,
    DeleteWaypoint,
    EditFlight,
    EditFlightMember,
    EditWaypoint,
    FlightChanges,
    InsertNavPoint,
    MemberChanges,
    SaveLoadout,
    SetCruiseAltitude,
    UNCHANGED,
)
from game.commands.packageediting import (
    AutoFlight,
    CreatePackage,
    EditPackage,
    FillPackage,
    NewFlight,
    PackageChanges,
    PlanFlight,
)
from game.dcs.aircrafttype import AircraftType
from game.server.ato.models import ClonedJs
from game.theater import Player
from ..auth import Viewer, current_viewer
from ..commands import CommandRunner, command_runner
from ..dependencies import GameContext
from ..lookups import (
    TargetKind,
    find_control_point,
    find_flight,
    find_package,
    find_squadron,
    find_target,
)
from .comms import CallsignJs, FrequencyJs, TacanJs
from .flights import (
    FlightEditorJs,
    FlightOptionsJs,
    WeaponSettingJs,
    weapon_settings,
)
from .packages import AutoPackageOptionsJs, NewFlightOptionsJs, PackageEditorJs

router: APIRouter = APIRouter(prefix="/planning")


def changes_in(body: BaseModel, **converted: Any) -> dict[str, Any]:
    """The fields that the request included, where null means something too."""
    return {
        name: converted.get(name, getattr(body, name)) for name in body.model_fields_set
    }


class NewPackageRequest(BaseModel):
    side: Player
    kind: TargetKind
    target_id: UUID


@router.post("/packages", operation_id="create_package", response_model=ClonedJs)
def create_package(
    body: NewPackageRequest,
    viewer: Viewer = Depends(current_viewer),
    commands: CommandRunner = Depends(command_runner),
) -> ClonedJs:
    """The If-Match header holds the number of the turn."""

    def build(game: Game) -> CreatePackage:
        if body.side is Player.NEUTRAL:
            raise InvalidCommandError("Neutral has no air tasking order.")
        target = find_target(game, viewer, body.kind, body.target_id)
        return CreatePackage(game.coalition_for(body.side), target)

    command = commands.run_this_turn(build)
    return ClonedJs(package_id=command.package.id, flight_id=None)


@router.get(
    "/packages/{package_id}",
    operation_id="get_package_editor",
    response_model=PackageEditorJs,
)
def get_package(
    package_id: UUID,
    game: Game = Depends(GameContext.require),
    viewer: Viewer = Depends(current_viewer),
) -> PackageEditorJs:
    return PackageEditorJs.for_package(*find_package(game, viewer, package_id))


class PackageEditRequest(BaseModel):
    """Only the fields that are sent are changed."""

    custom_name: str | None = None
    time_over_target: datetime | None = None
    auto_asap: bool | None = None
    #: Null for automatic.
    frequency: FrequencyJs | None = None


@router.patch(
    "/packages/{package_id}",
    operation_id="edit_package",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def edit_package(
    package_id: UUID,
    body: PackageEditRequest,
    viewer: Viewer = Depends(current_viewer),
    commands: CommandRunner = Depends(command_runner),
) -> None:
    changes = changes_in(
        body,
        frequency=body.frequency and (body.frequency.mhz, body.frequency.modulation),
        # The campaign's times are in the theater's own time zone, without saying so.
        time_over_target=body.time_over_target
        and body.time_over_target.replace(tzinfo=None),
    )
    for name in ("time_over_target", "auto_asap"):
        if changes.get(name, UNCHANGED) is None:
            raise InvalidCommandError("Enter a time.")
    commands.run(
        lambda game: EditPackage(
            *find_package(game, viewer, package_id), PackageChanges(**changes)
        )
    )


@router.get(
    "/packages/{package_id}/new-flight",
    operation_id="get_new_flight_options",
    response_model=NewFlightOptionsJs,
)
def get_new_flight_options(
    package_id: UUID,
    task: FlightType | None = None,
    game: Game = Depends(GameContext.require),
    viewer: Viewer = Depends(current_viewer),
) -> NewFlightOptionsJs:
    coalition, package = find_package(game, viewer, package_id)
    return NewFlightOptionsJs.for_package(coalition, package, task)


class NewFlightRequest(BaseModel):
    task: FlightType
    squadron_id: UUID
    size: int
    #: Null for whichever the settings say.
    start_type: StartType | None = None
    divert_id: UUID | None = None
    loadout: str | None = None
    custom_name: str | None = None


@router.post(
    "/packages/{package_id}/flights",
    operation_id="add_flight",
    response_model=ClonedJs,
)
def add_flight(
    package_id: UUID,
    body: NewFlightRequest,
    viewer: Viewer = Depends(current_viewer),
    commands: CommandRunner = Depends(command_runner),
) -> ClonedJs:
    def build(game: Game) -> PlanFlight:
        coalition, package = find_package(game, viewer, package_id)
        divert = body.divert_id and find_control_point(game, viewer, body.divert_id)
        new = NewFlight(
            body.task,
            find_squadron(game, viewer, body.squadron_id),
            body.size,
            body.start_type,
            divert or None,
            body.loadout,
            body.custom_name,
        )
        return PlanFlight(coalition, package, new)

    command = commands.run(build)
    return ClonedJs(package_id=package_id, flight_id=command.flight.id)


@router.get(
    "/packages/{package_id}/auto-create",
    operation_id="get_auto_package_options",
    response_model=AutoPackageOptionsJs,
)
def get_auto_package_options(
    package_id: UUID,
    game: Game = Depends(GameContext.require),
    viewer: Viewer = Depends(current_viewer),
) -> AutoPackageOptionsJs:
    return AutoPackageOptionsJs.for_package(*find_package(game, viewer, package_id))


class AutoFlightRequest(BaseModel):
    task: FlightType
    size: int
    aircraft: str | None = None


class AutoPackageRequest(BaseModel):
    #: The first one is the main one.
    flights: list[AutoFlightRequest]


def aircraft_named(name: str | None) -> AircraftType | None:
    if name is None:
        return None
    try:
        return AircraftType.named(name)
    except KeyError:
        raise InvalidCommandError("There is no such aircraft.")


@router.post(
    "/packages/{package_id}/auto-create",
    operation_id="auto_create_package",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def auto_create_package(
    package_id: UUID,
    body: AutoPackageRequest,
    viewer: Viewer = Depends(current_viewer),
    commands: CommandRunner = Depends(command_runner),
) -> None:
    flights = [
        AutoFlight(f.task, f.size, aircraft_named(f.aircraft)) for f in body.flights
    ]
    commands.run(
        lambda game: FillPackage(*find_package(game, viewer, package_id), flights)
    )


@router.get(
    "/flights/{flight_id}",
    operation_id="get_flight_editor",
    response_model=FlightEditorJs,
)
def get_flight(
    flight_id: UUID,
    game: Game = Depends(GameContext.require),
    viewer: Viewer = Depends(current_viewer),
) -> FlightEditorJs:
    return FlightEditorJs.for_flight(find_flight(game, viewer, flight_id))


@router.get(
    "/flights/{flight_id}/options",
    operation_id="get_flight_options",
    response_model=FlightOptionsJs,
)
def get_flight_options(
    flight_id: UUID,
    game: Game = Depends(GameContext.require),
    viewer: Viewer = Depends(current_viewer),
) -> FlightOptionsJs:
    return FlightOptionsJs.for_flight(find_flight(game, viewer, flight_id))


class FlightEditRequest(BaseModel):
    """Only the fields that are sent are changed."""

    custom_name: str | None = None
    start_type: StartType | None = None
    divert_id: UUID | None = None
    tot_offset_seconds: int | None = None
    size: int | None = None
    fuel_kg: float | None = None
    same_loadout: bool | None = None
    same_livery: bool | None = None
    #: These three are null for automatic.
    frequency: FrequencyJs | None = None
    callsign: CallsignJs | None = None
    tacan: TacanJs | None = None


#: What null means something for.
CLEARABLE = {"custom_name", "divert_id", "frequency", "callsign", "tacan"}


@router.patch(
    "/flights/{flight_id}",
    operation_id="edit_flight",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def edit_flight(
    flight_id: UUID,
    body: FlightEditRequest,
    viewer: Viewer = Depends(current_viewer),
    commands: CommandRunner = Depends(command_runner),
) -> None:
    changes = changes_in(
        body,
        frequency=body.frequency and (body.frequency.mhz, body.frequency.modulation),
        callsign=body.callsign and (body.callsign.name, body.callsign.number),
        tacan=body.tacan and (body.tacan.channel, body.tacan.band, body.tacan.name),
    )
    if any(changes[name] is None for name in changes.keys() - CLEARABLE):
        raise InvalidCommandError("Enter a value.")
    if "size" in changes:
        changes["count"] = changes.pop("size")
    if "tot_offset_seconds" in changes:
        try:
            changes["tot_offset"] = timedelta(seconds=changes.pop("tot_offset_seconds"))
        except OverflowError:
            raise InvalidCommandError("The offset must be under an hour.")
    has_divert = "divert_id" in changes
    divert_id = changes.pop("divert_id", None)

    def build(game: Game) -> EditFlight:
        flight = find_flight(game, viewer, flight_id)
        if has_divert:
            changes["divert"] = (
                None
                if divert_id is None
                else find_control_point(game, viewer, divert_id)
            )
        return EditFlight(flight, FlightChanges(**changes))

    commands.run(build)


class ChangeSquadronRequest(BaseModel):
    squadron_id: UUID


@router.post(
    "/flights/{flight_id}/squadron",
    operation_id="change_flight_squadron",
    response_model=ClonedJs,
)
def change_squadron(
    flight_id: UUID,
    body: ChangeSquadronRequest,
    viewer: Viewer = Depends(current_viewer),
    commands: CommandRunner = Depends(command_runner),
) -> ClonedJs:
    """The answer holds the ID of the flight that takes this one's place."""
    command = commands.run(
        lambda game: ChangeSquadron(
            find_flight(game, viewer, flight_id),
            find_squadron(game, viewer, body.squadron_id),
        )
    )
    return ClonedJs(package_id=command.package.id, flight_id=command.replacement.id)


class ChangeTaskRequest(BaseModel):
    task: FlightType


@router.post(
    "/flights/{flight_id}/task",
    operation_id="change_flight_task",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def change_task(
    flight_id: UUID,
    body: ChangeTaskRequest,
    viewer: Viewer = Depends(current_viewer),
    commands: CommandRunner = Depends(command_runner),
) -> None:
    commands.run(
        lambda game: ChangeTask(find_flight(game, viewer, flight_id), body.task)
    )


class LiveryChoiceRequest(BaseModel):
    #: Null for whatever the squadron uses.
    livery: str | None
    use_livery_set: bool


class MemberEditRequest(BaseModel):
    """Only the fields that are sent are changed."""

    #: The pilot's number, or null to leave the seat empty.
    pilot: int | None = None
    is_player: bool | None = None
    loadout: str | None = None
    custom_loadout: bool | None = None
    #: The weapon's CLSID by pylon number, with null for an empty pylon.
    pylons: dict[int, str | None] | None = None
    #: Null goes back to the default.
    properties: dict[str, Any] | None = None
    livery: LiveryChoiceRequest | None = None
    own_laser_code: bool | None = None
    #: Null for the default code.
    weapon_laser_code: int | None = None


@router.patch(
    "/flights/{flight_id}/members/{member}",
    operation_id="edit_flight_member",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def edit_member(
    flight_id: UUID,
    member: int,
    body: MemberEditRequest,
    viewer: Viewer = Depends(current_viewer),
    commands: CommandRunner = Depends(command_runner),
) -> None:
    changes = changes_in(
        body, livery=body.livery and (body.livery.livery, body.livery.use_livery_set)
    )
    if any(
        changes[name] is None
        for name in changes.keys() - {"pilot", "weapon_laser_code"}
    ):
        raise InvalidCommandError("Enter a value.")

    def build(game: Game) -> EditFlightMember:
        flight = find_flight(game, viewer, flight_id)
        if body.pilot is not None:
            roster = flight.squadron.current_roster
            if not 0 <= body.pilot < len(roster):
                raise InvalidCommandError("That pilot is no longer in the squadron.")
            changes["pilot"] = roster[body.pilot]
        return EditFlightMember(flight, member, MemberChanges(**changes))

    commands.run(build)


@router.get(
    "/flights/{flight_id}/members/{member}/pylons/{pylon}/settings",
    operation_id="get_weapon_settings",
    response_model=list[WeaponSettingJs],
)
def get_weapon_settings(
    flight_id: UUID,
    member: int,
    pylon: int,
    game: Game = Depends(GameContext.require),
    viewer: Viewer = Depends(current_viewer),
) -> list[WeaponSettingJs]:
    return weapon_settings(find_flight(game, viewer, flight_id), member, pylon)


class SaveLoadoutRequest(BaseModel):
    name: str


class SavedLoadoutsJs(BaseModel):
    #: The file on the computer running the app. Null if there was nothing to save.
    path: str | None

    class Config:
        title = "SavedLoadouts"


@router.post(
    "/flights/{flight_id}/members/{member}/save-loadout",
    operation_id="save_loadout",
    response_model=SavedLoadoutsJs,
)
def save_loadout(
    flight_id: UUID,
    member: int,
    body: SaveLoadoutRequest,
    viewer: Viewer = Depends(current_viewer),
    commands: CommandRunner = Depends(command_runner),
) -> SavedLoadoutsJs:
    """Adds a loadout to the mission editor's, for use in later flights."""
    command = commands.run(
        lambda game: SaveLoadout(
            find_flight(game, viewer, flight_id), member, body.name
        )
    )
    return SavedLoadoutsJs(path=str(command.path))


@router.post(
    "/flights/{flight_id}/back-up-loadouts",
    operation_id="back_up_loadouts",
    response_model=SavedLoadoutsJs,
)
def back_up_loadouts(
    flight_id: UUID,
    viewer: Viewer = Depends(current_viewer),
    commands: CommandRunner = Depends(command_runner),
) -> SavedLoadoutsJs:
    """Copies the mission editor's loadouts for this aircraft."""
    command = commands.run(
        lambda game: BackUpLoadouts(find_flight(game, viewer, flight_id))
    )
    return SavedLoadoutsJs(path=None if command.path is None else str(command.path))


class WeaponSettingsRequest(BaseModel):
    #: The settings to change, or null to go back to the defaults.
    values: dict[str, Any] | None


@router.patch(
    "/flights/{flight_id}/members/{member}/pylons/{pylon}/settings",
    operation_id="edit_weapon_settings",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def edit_weapon_settings(
    flight_id: UUID,
    member: int,
    pylon: int,
    body: WeaponSettingsRequest,
    viewer: Viewer = Depends(current_viewer),
    commands: CommandRunner = Depends(command_runner),
) -> None:
    commands.run(
        lambda game: ConfigureWeapon(
            find_flight(game, viewer, flight_id), member, pylon, body.values
        )
    )


class WaypointEditRequest(BaseModel):
    """Only the fields that are sent are changed."""

    #: Null for the automatic name.
    name: str | None = None
    altitude_ft: float | None = None


@router.patch(
    "/flights/{flight_id}/waypoints/{waypoint}",
    operation_id="edit_waypoint",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def edit_waypoint(
    flight_id: UUID,
    waypoint: int,
    body: WaypointEditRequest,
    viewer: Viewer = Depends(current_viewer),
    commands: CommandRunner = Depends(command_runner),
) -> None:
    """Waypoints are counted from the takeoff point, which is 0."""
    changes = changes_in(body)
    if changes.get("altitude_ft", UNCHANGED) is None:
        raise InvalidCommandError("Enter an altitude.")
    commands.run(
        lambda game: EditWaypoint(
            find_flight(game, viewer, flight_id), waypoint, **changes
        )
    )


class DeletedWaypointJs(BaseModel):
    #: False if the task needs it, so nothing was done.
    deleted: bool

    class Config:
        title = "DeletedWaypoint"


@router.delete(
    "/flights/{flight_id}/waypoints/{waypoint}",
    operation_id="delete_waypoint",
    response_model=DeletedWaypointJs,
)
def delete_waypoint(
    flight_id: UUID,
    waypoint: int,
    allow_custom: bool = False,
    viewer: Viewer = Depends(current_viewer),
    commands: CommandRunner = Depends(command_runner),
) -> DeletedWaypointJs:
    """`allow_custom` accepts losing the task's own plan if it needs the waypoint."""
    try:
        commands.run(
            lambda game: DeleteWaypoint(
                find_flight(game, viewer, flight_id), waypoint, allow_custom
            )
        )
    except CustomPlanNeededError:
        return DeletedWaypointJs(deleted=False)
    return DeletedWaypointJs(deleted=True)


@router.post(
    "/flights/{flight_id}/waypoints/{waypoint}/insert",
    operation_id="insert_nav_point",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def insert_nav_point(
    flight_id: UUID,
    waypoint: int,
    viewer: Viewer = Depends(current_viewer),
    commands: CommandRunner = Depends(command_runner),
) -> None:
    commands.run(
        lambda game: InsertNavPoint(find_flight(game, viewer, flight_id), waypoint)
    )


class CruiseAltitudeRequest(BaseModel):
    altitude_ft: float


@router.put(
    "/flights/{flight_id}/cruise-altitude",
    operation_id="set_cruise_altitude",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def set_cruise_altitude(
    flight_id: UUID,
    body: CruiseAltitudeRequest,
    viewer: Viewer = Depends(current_viewer),
    commands: CommandRunner = Depends(command_runner),
) -> None:
    commands.run(
        lambda game: SetCruiseAltitude(
            find_flight(game, viewer, flight_id), body.altitude_ft
        )
    )


@router.post(
    "/flights/{flight_id}/return-to-base",
    operation_id="add_return_to_base",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def add_return_to_base(
    flight_id: UUID,
    viewer: Viewer = Depends(current_viewer),
    commands: CommandRunner = Depends(command_runner),
) -> None:
    commands.run(lambda game: AddReturnToBase(find_flight(game, viewer, flight_id)))


class KnownPlaceJs(BaseModel):
    id: str
    name: str
    kind: str
    #: What each point at it is called.
    points: list[str]

    class Config:
        title = "KnownPlace"


@router.get(
    "/flights/{flight_id}/known-places",
    operation_id="list_known_places",
    response_model=list[KnownPlaceJs],
)
def list_known_places(
    flight_id: UUID,
    game: Game = Depends(GameContext.require),
    viewer: Viewer = Depends(current_viewer),
) -> list[KnownPlaceJs]:
    flight = find_flight(game, viewer, flight_id)
    return [
        KnownPlaceJs(
            id=place.id,
            name=place.name,
            kind=place.kind,
            points=[w.pretty_name for w in place.waypoints],
        )
        for place in known_places(game, flight.blue, viewer.intel_side)
    ]


class AddPlaceRequest(BaseModel):
    place: str
    #: Which of its points to fly over, or null for all of them.
    point: int | None = None


@router.post(
    "/flights/{flight_id}/known-places",
    operation_id="add_known_place",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def add_known_place(
    flight_id: UUID,
    body: AddPlaceRequest,
    viewer: Viewer = Depends(current_viewer),
    commands: CommandRunner = Depends(command_runner),
) -> None:
    def build(game: Game) -> AddWaypoints:
        flight = find_flight(game, viewer, flight_id)
        return AddWaypoints(flight, lambda: waypoints(game, flight))

    def waypoints(game: Game, flight: Flight) -> list[FlightWaypoint]:
        for place in known_places(game, flight.blue, viewer.intel_side):
            if place.id == body.place:
                if body.point is None:
                    return place.waypoints
                if 0 <= body.point < len(place.waypoints):
                    return [place.waypoints[body.point]]
        return []

    commands.run(build)
