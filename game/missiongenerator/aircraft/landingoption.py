from __future__ import annotations

from enum import IntEnum
from typing import Optional, TYPE_CHECKING

from dcs.task import Option

if TYPE_CHECKING:
    from game.ato import Flight


class OptLanding(Option):
    """The "Landing Options" advanced waypoint option, which pydcs does not model.

    This is a single DCS option, so only one of the values can be active for a group.
    The key and values match those used by MOOSE's CONTROLLABLE:SetOptionLanding*().
    """

    Key = 36

    class Values(IntEnum):
        StraightIn = 0
        ForcePair = 1
        RestrictPair = 2
        OverheadBreak = 3

    def __init__(self, value: Values) -> None:
        super().__init__(int(value))


def landing_option_for(flight: Flight) -> Optional[OptLanding]:
    """Returns the landing option for the flight, or None to use the DCS default."""
    settings = flight.coalition.game.settings

    # Only one value can be set, so the overhead break (which applies to every flight)
    # takes precedence over the large aircraft pair restriction.
    if settings.ai_overhead_break_landing:
        return OptLanding(OptLanding.Values.OverheadBreak)

    if (
        settings.ai_restrict_large_aircraft_pair_landing
        and flight.unit_type.is_large_airplane
        and not flight.arrival.is_fleet
    ):
        return OptLanding(OptLanding.Values.RestrictPair)
    return None
