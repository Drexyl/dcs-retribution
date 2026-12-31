"""What reconnaissance flights photograph."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

from game.ato.flightstate import Completed, InFlight
from game.utils import Distance, nautical_miles

if TYPE_CHECKING:
    from game.ato import Flight
    from game.ato.flightwaypoint import FlightWaypoint

#: How far to either side a flight without a player's hands on the camera can take
#: usable pictures.
CAMERA_RANGE = nautical_miles(5)
#: Helicopters look sideways from low altitude.
HELICOPTER_CAMERA_RANGE = nautical_miles(3)
#: How far a listening aircraft hears radars from.
ELINT_RANGE = nautical_miles(80)
#: How far a flight that watches a place can recognize what is there.
SURVEILLANCE_RANGE = nautical_miles(8)


def camera_range(is_helo: bool) -> Distance:
    return HELICOPTER_CAMERA_RANGE if is_helo else CAMERA_RANGE


def photo_run(flight: Flight) -> list[FlightWaypoint]:
    """The points between which the camera is on."""
    from game.ato.flightplans.recon import ReconFlightPlan

    plan = flight.flight_plan
    return list(plan.layout.targets) if isinstance(plan, ReconFlightPlan) else []


def flown_before_mission(flight: Flight) -> Sequence[FlightWaypoint]:
    """The part of the photo run that was over when the mission was generated.

    That happens when the campaign is fast forwarded. DCS never sees that part.
    """
    run = photo_run(flight)
    if isinstance(flight.state, Completed):
        return run
    if isinstance(flight.state, InFlight):
        return [w for w in run if flight.state.has_passed_waypoint(w)]
    return []
