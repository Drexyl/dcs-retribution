"""Special forces that stay near a target and report what they see."""

from __future__ import annotations

from dataclasses import dataclass

#: How many turns a team lasts before it has to walk home.
TEAM_TURNS = 3


@dataclass(frozen=True)
class ObservationTeam:
    x: float
    y: float
    #: The last turn that it reports on.
    until: int
