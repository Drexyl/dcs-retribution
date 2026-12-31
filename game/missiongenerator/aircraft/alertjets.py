"""Which parked fighters are armed and wait for a scramble. See reckoning_alert.lua."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, TYPE_CHECKING

from dcs.unitgroup import FlyingGroup

from game.ato.flighttype import FlightType
from game.logistics.depot import Depot
from game.logistics.needs import sortie_fuel
from game.theater import Airfield, ControlPoint, Player
from game.utils import nautical_miles

if TYPE_CHECKING:
    from game.ato.flight import Flight
    from game.settings import Settings
    from game.squadrons import Squadron

DEFAULT_PER_BASE = 4


@dataclass(frozen=True)
class AlertJet:
    """An aircraft that the mission script may start."""

    group_name: str
    squadron: Squadron
    flight: Flight


def alert_jets_per_base(settings: Settings, player: Player) -> int:
    """How many fighters each base of a side keeps ready. Zero if it is switched off."""
    plugins = settings.plugins
    option = "blueAlert" if player.is_blue else "redGci"
    if not plugins.get("reckoning") or not plugins.get(f"reckoning.{option}"):
        return 0
    try:
        # The choices read "4 per base".
        return int(str(plugins["reckoning.alertJets"]).split()[0])
    except (KeyError, ValueError, IndexError):
        return DEFAULT_PER_BASE


def assign_alert_jets(settings: Settings, base: ControlPoint) -> dict[Squadron, int]:
    """Returns how many idle aircraft of which squadrons are on alert at a base.

    They fly in pairs, so a squadron gives two at a time.
    """
    # AI fighters can't come back to anything but an airfield without problems.
    if not isinstance(base, Airfield) or not base.runway_is_operational():
        return {}
    wanted = alert_jets_per_base(settings, base.captured)
    depot = Depot(base)
    fuel_left = depot.free.fuel if depot.supplied else math.inf
    jets: dict[Squadron, int] = {}
    for squadron in base.squadrons:
        if (
            squadron.aircraft.helicopter
            or not squadron.capable_of(FlightType.BARCAP)
            or not squadron.can_auto_assign(FlightType.BARCAP)
        ):
            continue
        count = min(wanted, squadron.untasked_crewed_aircraft)
        count = int(min(count, fuel_left / sortie_fuel(squadron)))
        count -= count % 2
        if count > 0:
            jets[squadron] = count
            wanted -= count
            fuel_left -= count * sortie_fuel(squadron)
    return jets


def add_departure_waypoint(group: FlyingGroup[Any], base: ControlPoint) -> None:
    """Without a second waypoint, DCS wouldn't let the aircraft take off."""
    enemies = [
        cp
        for cp in base.coalition.game.theater.controlpoints
        if cp.captured is base.captured.opponent
    ]
    position = base.position
    distance = nautical_miles(8).meters
    if enemies:
        nearest = min(enemies, key=lambda cp: cp.position.distance_to_point(position))
        heading = position.heading_between_point(nearest.position)
    else:
        heading = 0
    group.add_waypoint(position.point_from_heading(heading, distance), 3000, 700)
