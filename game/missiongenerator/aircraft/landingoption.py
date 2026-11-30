from __future__ import annotations

from enum import IntEnum
from typing import TYPE_CHECKING

from dcs.task import Option

if TYPE_CHECKING:
    from game.ato import Flight


class OptLanding(Option):
    """The "Landing Options" advanced waypoint option, which pydcs does not model.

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


def landing_options_for(flight: Flight) -> list[OptLanding]:
    """Returns the landing options for the flight. Empty to use the DCS default."""
    settings = flight.coalition.game.settings
    options = []
    if settings.ai_overhead_break_landing:
        options.append(OptLanding(OptLanding.Values.OverheadBreak))

    # Both options share a key, so keep this last. If DCS only honors the most recent
    # one, large aircraft still won't land in pairs.
    if (
        settings.ai_restrict_large_aircraft_pair_landing
        and flight.unit_type.is_large_airplane
        and not flight.arrival.is_fleet
    ):
        options.append(OptLanding(OptLanding.Values.RestrictPair))
    return options
