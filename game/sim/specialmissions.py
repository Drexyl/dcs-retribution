"""What medevac, special forces and runway repair flights achieved."""

from __future__ import annotations

from collections.abc import Iterator
from typing import TYPE_CHECKING

from game.ato.flightplans.rtb import RtbFlightPlan
from game.ato.flighttype import FlightType
from game.intel.teams import TEAM_TURNS, ObservationTeam
from game.theater import ControlPoint

if TYPE_CHECKING:
    from game import Game
    from game.ato.flight import Flight
    from game.debriefing import Debriefing

#: The module of the Reckoning plugin that watches these flights.
MODULE = "missions"

#: Vehicle crews that one helicopter brings back, and what a trained crew is worth as a
#: share of its vehicle's price.
CREWS_PER_HELICOPTER = 3
WORTH_OF_CREW = 0.25
#: Turns of work that one flight of engineers saves.
REPAIR_TURNS_SAVED = 2


class SpecialMissionResults:
    def __init__(self, game: Game, debriefing: Debriefing) -> None:
        self.game = game
        self.debriefing = debriefing
        self.repaired: list[ControlPoint] = []
        reckoning = debriefing.state_data.reckoning
        self.watched = MODULE in reckoning.working_modules
        self.succeeded = {t.id for t in reckoning.tasks if t.result == "success"}
        self.flown = {
            id(entry.flight) for entry in debriefing.unit_map.aircraft.values()
        }

    def commit(self) -> None:
        crews = self._crews_lost()
        for flight in self._flights():
            if not self._was_successful(flight):
                continue
            if flight.flight_type is FlightType.MEDEVAC:
                self._bring_crews_home(flight, crews)
            elif flight.flight_type is FlightType.SPECIAL_FORCES:
                self._drop_team(flight)
            elif flight.flight_type is FlightType.RUNWAY_REPAIR:
                self._repair_runway(flight)

    def _flights(self) -> Iterator[Flight]:
        for coalition in (self.game.blue, self.game.red):
            for package in coalition.ato.packages:
                yield from package.flights

    def _was_successful(self, flight: Flight) -> bool:
        if self.watched and id(flight) in self.flown:
            # The mission saw what happened.
            return str(flight.id) in self.succeeded
        if flight.client_count:
            # Players who never took off didn't do anything.
            return False
        if isinstance(flight.flight_plan, RtbFlightPlan):
            # It was called back.
            return False
        return self.debriefing.air_losses.surviving_flight_members(flight) > 0

    def _crews_lost(self) -> dict[bool, list[float]]:
        """The prices of the vehicles that each side lost at the front."""
        lost: dict[bool, list[float]] = {True: [], False: []}
        for loss in self.debriefing.front_line_losses:
            lost[loss.origin.captured.is_blue].append(loss.unit_type.price)
        for prices in lost.values():
            prices.sort()
        return lost

    def _bring_crews_home(self, flight: Flight, crews: dict[bool, list[float]]) -> None:
        coalition = flight.coalition
        waiting = crews[coalition.player.is_blue]
        survivors = self.debriefing.air_losses.surviving_flight_members(flight)
        rescued = [
            waiting.pop()
            for _ in range(min(len(waiting), survivors * CREWS_PER_HELICOPTER))
        ]
        if not rescued:
            return
        worth = sum(rescued) * WORTH_OF_CREW
        coalition.adjust_budget(worth)
        self.game.message(
            "Medevac",
            f"{flight.squadron} brought {len(rescued)} vehicle crews home from the "
            f"front. Not having to train new ones saves ${worth:.1f}M.",
            side=coalition.player,
        )

    def _drop_team(self, flight: Flight) -> None:
        coalition = flight.coalition
        target = flight.package.target.position
        coalition.intel.teams.append(
            ObservationTeam(target.x, target.y, self.game.turn + TEAM_TURNS)
        )
        self.game.message(
            "Special forces",
            f"A team is in place at {flight.package.target.name}. It will report what "
            f"it sees for {TEAM_TURNS} turns.",
            side=coalition.player,
        )

    def _repair_runway(self, flight: Flight) -> None:
        base = flight.package.target
        if (
            not isinstance(base, ControlPoint)
            or base.captured is not flight.coalition.player
            or base.runway_status is None
            or not base.runway_status.damaged
        ):
            return
        status = base.runway_status
        left = status.repair_turns_remaining
        if left is None or base in self.repaired:
            # They help with a repair that was paid for, once each turn.
            return
        self.repaired.append(base)
        # Never at once: this turn's work is counted when the turn ends.
        status.repair_turns_remaining = max(1, left - REPAIR_TURNS_SAVED)
        self.game.message(
            "Runway repair",
            f"Engineers arrived at {base.name}.",
            side=flight.coalition.player,
        )
