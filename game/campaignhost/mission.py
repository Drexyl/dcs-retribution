"""Where the campaign is between planning a mission and debriefing it."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import TYPE_CHECKING
from uuid import UUID

from game.ato.flightstate import Uninitialized
from game.ato.traveltime import TotEstimator

if TYPE_CHECKING:
    from game import Game
    from game.ato import Package
    from game.debriefingreport import MissionReport


class MissionPhase(Enum):
    PLANNING = "planning"
    #: The simulation is running to the point where players join, or the mission is
    #: being written.
    PREPARING = "preparing"
    #: The mission can be flown, and its results are awaited.
    FLYING = "flying"
    #: The mission ended, and its results wait to be accepted.
    OVER = "over"
    PROCESSING = "processing"


@dataclass(frozen=True)
class MissionProgress:
    phase: MissionPhase = MissionPhase.PLANNING
    #: What DCS has reported so far.
    results: MissionReport | None = None

    @property
    def in_progress(self) -> bool:
        return self.phase is not MissionPhase.PLANNING


class LateStarts(Enum):
    """What to do with packages that should have started before the mission does."""

    FIX = "fix"
    KEEP = "keep"


@dataclass(frozen=True)
class TakeOffProblems:
    """What somebody has to decide or correct before the mission can be made."""

    no_players: bool = False
    #: These must be corrected.
    missing_pilots: tuple[str, ...] = ()
    late_packages: tuple[str, ...] = ()

    def __bool__(self) -> bool:
        return bool(self.no_players or self.missing_pilots or self.late_packages)


def describe(package: Package) -> str:
    return f"{package.primary_task} {package.target.name}"


def flights_missing_pilots(game: Game) -> list[str]:
    return [
        f"{describe(package)}: {flight}"
        for coalition in (game.blue, game.red)
        for package in coalition.ato.packages
        for flight in package.flights
        # Red is usually flown by the AI, which copes.
        if flight.missing_pilots > 0
        and (coalition.player.is_blue or flight.client_count > 0)
    ]


def late_packages(game: Game, now: datetime) -> list[Package]:
    late = []
    for coalition in (game.blue, game.red):
        if coalition.player.is_red and coalition.plans_automatically:
            continue
        for package in coalition.ato.packages:
            for flight in package.flights:
                if isinstance(flight.state, Uninitialized):
                    flight.state.reinitialize(now)
                if (
                    flight.state.is_waiting_for_start
                    and flight.flight_plan.startup_time() < now
                ):
                    late.append(package)
                    break
    return late


def fix_start_times(packages: list[Package], now: datetime) -> set[UUID]:
    for package in packages:
        package.time_over_target = TotEstimator(package).earliest_tot(now)
    return {p.id for p in packages}
