"""What each side is told about a mission's results."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any, TYPE_CHECKING

from game.intel.knowledge import knows_strength
from game.theater.player import Player

if TYPE_CHECKING:
    from game import Game
    from game.debriefing import Debriefing


@dataclass(frozen=True)
class Loss:
    name: str
    count: int


@dataclass(frozen=True)
class PilotNews:
    name: str
    squadron: str
    aircraft: str
    #: For prisoners.
    held_at: str | None = None


@dataclass(frozen=True)
class SideResults:
    side: Player
    country: str
    #: Totals by kind, such as "Aircraft lost".
    totals: tuple[Loss, ...]
    #: What was lost. Empty until the results are accepted.
    losses: tuple[Loss, ...] = ()
    rescued: tuple[PilotNews, ...] = ()
    captured: tuple[PilotNews, ...] = ()
    #: False if fog of war hides some of it.
    complete: bool = True


#: Everyone sees an aircraft go down, or the front line move. The rest is behind the
#: enemy's lines, and only reconnaissance can tell.
WITNESSED = frozenset(
    {"Aircraft lost", "Front line units lost", "Bases captured", "Bases lost"}
)


@dataclass(frozen=True)
class MissionReport:
    """Taken once, because the units it names are gone after the turn ends."""

    turn: int
    sides: dict[Player, SideResults]
    #: What each side sees of the other.
    witnessed: dict[Player, SideResults]

    def of(
        self, game: Game | None, side: Player, seen_by: Player | None
    ) -> SideResults:
        """There is nothing left to hide once the campaign has ended."""
        if game is None or seen_by in (None, side) or knows_strength(game, seen_by):
            return self.sides[side]
        return self.witnessed[side]


def _losses(entries: Iterable[tuple[Any, int]], origin: str = "") -> list[Loss]:
    return [
        Loss(f"{getattr(kind, 'display_name', None) or kind}{origin}", count)
        for kind, count in entries
        if count
    ]


def _results(debriefing: Debriefing, side: Player, detailed: bool) -> SideResults:
    counts = debriefing.loss_counts(side)
    totals = (
        Loss("Aircraft lost", counts.aircraft),
        Loss("Front line units lost", counts.front_line),
        Loss("Motorpool units lost", counts.motorpool),
        Loss("Convoy units lost", counts.convoy),
        Loss("Shipping cargo lost", counts.cargo_ships),
        Loss("Airlift cargo lost", counts.airlift_cargo),
        Loss("Ground objects lost", counts.ground_objects),
        Loss("Scenery objects lost", counts.scenery),
        Loss("Bases captured", counts.bases_captured),
        Loss("Bases lost", counts.bases_lost),
        Loss("Runways destroyed", counts.runways_destroyed),
        Loss("Pilots rescued", counts.pilots_rescued),
    )
    country = debriefing.player_country if side.is_blue else debriefing.enemy_country
    if not detailed:
        return SideResults(side, country, totals)
    d = debriefing
    return SideResults(
        side,
        country,
        totals,
        losses=tuple(
            _losses(d.air_losses.by_type(side).items())
            + _losses(d.front_line_losses_by_type(side).items())
            + _losses(d.motorpool_losses_by_type(side).items(), " from motorpool")
            + _losses(d.convoy_losses_by_type(side).items(), " from convoy")
            + _losses(d.cargo_ship_losses_by_type(side).items(), " from cargo ship")
            + _losses(d.airlift_losses_by_type(side).items(), " from airlift")
            + _losses(d.ground_object_losses_by_type(side).items())
            + _losses(d.scenery_losses_by_type(side).items())
        ),
        rescued=tuple(
            PilotNews(p.name, p.squadron, p.aircraft)
            for p in d.rescued_pilots_for(side)
        ),
        captured=tuple(
            PilotNews(p.name, p.squadron, p.aircraft, p.control_point)
            for p in d.captured_pilots_for(side)
        ),
    )


def _witnessed(debriefing: Debriefing, full: SideResults) -> SideResults:
    side = full.side
    losses: list[Loss] = []
    if full.losses:
        losses = _losses(debriefing.air_losses.by_type(side).items()) + _losses(
            debriefing.front_line_losses_by_type(side).items()
        )
    return SideResults(
        side,
        full.country,
        tuple(t for t in full.totals if t.name in WITNESSED),
        losses=tuple(losses),
        # Whoever sees this is holding them.
        captured=full.captured,
        complete=False,
    )


def report_on(debriefing: Debriefing, turn: int, detailed: bool) -> MissionReport:
    sides = {
        side: _results(debriefing, side, detailed) for side in (Player.BLUE, Player.RED)
    }
    return MissionReport(
        turn, sides, {s: _witnessed(debriefing, full) for s, full in sides.items()}
    )
