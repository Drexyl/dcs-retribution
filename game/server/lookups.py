"""Finds campaign objects by ID on behalf of a viewer.

An object the viewer may not see produces the same answer as one that doesn't exist.
"""

from __future__ import annotations

from enum import Enum
from typing import TYPE_CHECKING, TypeVar
from uuid import UUID, uuid5

from game.commands.errors import InvalidCommandError, NotAllowedError, NotFoundError
from game.db import Database
from game.intel.knowledge import can_target, is_known, sees_everything
from game.viewer import Viewer

if TYPE_CHECKING:
    from game import Game
    from game.ato import Flight, Package
    from game.coalition import Coalition
    from game.squadrons import Squadron
    from game.squadrons.downedpilot import DownedPilot
    from game.theater import (
        ControlPoint,
        FrontLine,
        MissionTarget,
        Player,
        TheaterGroundObject,
    )
    from game.transfers import MultiGroupTransport

T = TypeVar("T")


def _get(database: Database[T], object_id: UUID, kind: str) -> T:
    try:
        return database.get(object_id)
    except KeyError:
        raise NotFoundError(f"Game has no {kind} with ID {object_id}")


def find_coalition(game: Game, viewer: Viewer, side: Player) -> Coalition:
    if side.is_neutral or not viewer.on_side(side):
        raise NotAllowedError("You can only look at your own side.")
    return game.coalition_for(side)


def find_flight(game: Game, viewer: Viewer, flight_id: UUID) -> Flight:
    flight = _get(game.db.flights, flight_id, "flight")
    if not viewer.on_side(flight.blue):
        raise NotFoundError(f"Game has no flight with ID {flight_id}")
    return flight


def find_package(
    game: Game, viewer: Viewer, package_id: UUID
) -> tuple[Coalition, Package]:
    for coalition in (game.blue, game.red):
        if viewer.on_side(coalition.player):
            for package in coalition.ato.packages:
                if package.id == package_id:
                    return coalition, package
    raise NotFoundError(f"Game has no package with ID {package_id}")


def find_downed_pilot(game: Game, viewer: Viewer, pilot_id: UUID) -> DownedPilot:
    pilot = _get(game.db.downed_pilots, pilot_id, "downed pilot")
    if not viewer.on_side(pilot.player):
        raise NotFoundError(f"Game has no downed pilot with ID {pilot_id}")
    return pilot


def find_tgo(game: Game, viewer: Viewer, tgo_id: UUID) -> TheaterGroundObject:
    tgo = _get(game.db.tgos, tgo_id, "ground object")
    if not is_known(game, viewer.intel_side, tgo):
        raise NotFoundError(f"Game has no ground object with ID {tgo_id}")
    return tgo


class TargetKind(Enum):
    FRONT_LINE = "front-line"
    GROUND_OBJECT = "tgo"
    CONTROL_POINT = "control-point"
    DOWNED_PILOT = "downed-pilot"
    #: A convoy or a cargo ship.
    TRANSPORT = "transport"


def find_target(
    game: Game, viewer: Viewer, kind: TargetKind, target_id: UUID
) -> MissionTarget:
    """Finds something to send aircraft to. Refused unless its position is known."""
    target: MissionTarget
    match kind:
        case TargetKind.TRANSPORT:
            return find_transport(game, viewer, target_id)
        case TargetKind.FRONT_LINE:
            return find_front_line(game, target_id)
        case TargetKind.DOWNED_PILOT:
            return find_downed_pilot(game, viewer, target_id)
        case TargetKind.GROUND_OBJECT:
            target = find_tgo(game, viewer, target_id)
        case TargetKind.CONTROL_POINT:
            target = find_control_point(game, viewer, target_id)
    side = viewer.intel_side
    if side is not None and not can_target(game.coalition_for(side), target):
        raise InvalidCommandError(
            "We don't know exactly where that is, so it can't be attacked yet."
        )
    return target


def transport_id(transport: MultiGroupTransport) -> UUID:
    """Transports have no ID of their own, but there is only one for each trip."""
    kind = type(transport).__name__
    return uuid5(transport.origin.id, f"{kind} {transport.destination.id}")


def find_transport(game: Game, viewer: Viewer, target_id: UUID) -> MultiGroupTransport:
    for coalition in (game.blue, game.red):
        if sees_everything(game, viewer.intel_side, coalition.player):
            transports = coalition.transfers
            for transport in (*transports.convoys, *transports.cargo_ships):
                if transport_id(transport) == target_id:
                    return transport
    raise NotFoundError(f"Game has no transport with ID {target_id}")


def find_squadron(game: Game, viewer: Viewer, squadron_id: UUID) -> Squadron:
    for coalition in (game.blue, game.red):
        if viewer.on_side(coalition.player):
            for squadron in coalition.air_wing.iter_squadrons():
                if squadron.id == squadron_id:
                    return squadron
    raise NotFoundError(f"Game has no squadron with ID {squadron_id}")


def find_front_line(game: Game, front_line_id: UUID) -> FrontLine:
    return _get(game.db.front_lines, front_line_id, "front line")


def find_control_point(game: Game, viewer: Viewer, cp_id: UUID) -> ControlPoint:
    try:
        cp = game.theater.find_control_point_by_id(cp_id)
    except KeyError:
        raise NotFoundError(f"Game has no control point with ID {cp_id}")
    if not is_known(game, viewer.intel_side, cp):
        raise NotFoundError(f"Game has no control point with ID {cp_id}")
    return cp
