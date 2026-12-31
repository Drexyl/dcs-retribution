"""Places on the map that a flight can be sent past by name."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import TYPE_CHECKING

from game.ato.flightwaypoint import FlightWaypoint
from game.ato.flightwaypointtype import FlightWaypointType
from game.intel.knowledge import can_target, known_name, known_targets
from game.missiongenerator.frontlineconflictdescription import (
    FrontLineConflictDescription,
)
from game.utils import Distance, meters

if TYPE_CHECKING:
    from dcs import Point

    from game import Game
    from game.theater import Player


@dataclass(frozen=True)
class KnownPlace:
    """Something with a name, and the points at it that a waypoint could be over."""

    id: str
    name: str
    kind: str
    waypoints: list[FlightWaypoint]


def _waypoint(
    name: str, position: Point, description: str, alt: Distance = meters(0)
) -> FlightWaypoint:
    return FlightWaypoint(
        name,
        FlightWaypointType.CUSTOM,
        position,
        alt,
        "RADIO",
        description=description,
        pretty_name=name,
    )


def known_places(
    game: Game, side: Player, intel_side: Player | None
) -> Iterator[KnownPlace]:
    """Lists what one side could fly to.

    `intel_side` is the side whose knowledge applies, or None to hide nothing.
    """
    for front in game.theater.conflicts():
        position, _ = FrontLineConflictDescription.frontline_position(
            front, game.theater, game.settings
        )
        name = f"Frontline {front.name} [CAS]"
        waypoint = _waypoint(name, position, "Frontline", meters(800))
        yield KnownPlace(f"front-line:{front.id}", name, "Front line", [waypoint])

    knows = None if intel_side is None else game.coalition_for(intel_side)
    for tgo in game.theater.ground_objects:
        units = tgo.strike_targets if knows is None else known_targets(knows, tgo)
        friendly = tgo.is_friendly(to_player=side)
        waypoints = []
        for index, unit in enumerate(units):
            waypoint = _waypoint(
                f"[{tgo.obj_name}] : {unit.name} #{index}",
                unit.position,
                f"{'Friendly' if friendly else 'Enemy'} unit: {unit.name}",
            )
            waypoint.obj_name = tgo.obj_name
            waypoint.targets.append(unit)
            if not friendly:
                waypoint.waypoint_type = FlightWaypointType.TARGET_POINT
            waypoints.append(waypoint)
        if waypoints:
            kind = "Friendly units" if friendly else "Enemy units"
            yield KnownPlace(f"tgo:{tgo.id}", tgo.obj_name, kind, waypoints)

    for cp in game.theater.controlpoints:
        if cp.captured.is_neutral or (knows is not None and not can_target(knows, cp)):
            continue
        friendly = cp.captured is side
        name = cp.name if knows is None else known_name(knows, cp)
        waypoint = _waypoint(
            name,
            cp.position,
            f"Position of {name} [{'Friendly' if friendly else 'Enemy'} Airbase]",
        )
        kind = "Friendly bases" if friendly else "Enemy bases"
        yield KnownPlace(f"control-point:{cp.id}", name, kind, [waypoint])
