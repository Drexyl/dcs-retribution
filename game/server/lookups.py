"""Finds campaign objects by ID on behalf of a viewer.

An object the viewer may not see produces the same answer as one that doesn't exist.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, TypeVar
from uuid import UUID

from game.commands.errors import NotFoundError
from game.db import Database
from game.intel.knowledge import is_known
from game.viewer import Viewer

if TYPE_CHECKING:
    from game import Game
    from game.ato import Flight, Package
    from game.coalition import Coalition
    from game.squadrons.downedpilot import DownedPilot
    from game.theater import ControlPoint, FrontLine, TheaterGroundObject

T = TypeVar("T")


def _get(database: Database[T], object_id: UUID, kind: str) -> T:
    try:
        return database.get(object_id)
    except KeyError:
        raise NotFoundError(f"Game has no {kind} with ID {object_id}")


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
