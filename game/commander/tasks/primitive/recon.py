from __future__ import annotations

from dataclasses import dataclass

from game.ato.flighttype import FlightType
from game.commander.missionproposals import EscortType
from game.commander.tasks.packageplanningtask import PackagePlanningTask
from game.commander.theaterstate import TheaterState
from game.theater import MissionTarget
from game.utils import meters

FLIGHT_SIZE = 2


@dataclass
class PlanRecon(PackagePlanningTask[MissionTarget]):
    def preconditions_met(self, state: TheaterState) -> bool:
        if self.target not in state.recon_targets:
            return False
        if state.recon_flights_planned >= state.context.settings.max_recon_flights:
            return False
        # Not target_area_preconditions_met, which notes what is in the way as worth
        # destroying. That is for the attacks to decide.
        if any(
            self._get_weighted_threat_range(threat, state) < meters(0)
            for threat in self.iter_iads_threats(state)
        ):
            return False
        # Failing to plan a package orders aircraft for it. There is always something to
        # photograph, so that would buy more of them every turn.
        if not state.context.coalition.air_wing.best_squadrons_for(
            self.target, FlightType.RECON, FLIGHT_SIZE, heli=False, this_turn=True
        ):
            return False
        return super().preconditions_met(state)

    def apply_effects(self, state: TheaterState) -> None:
        state.recon_targets.remove(self.target)
        state.recon_flights_planned += 1
        super().apply_effects(state)

    def propose_flights(self) -> None:
        # A second aircraft, in case the first doesn't bring its pictures home.
        self.propose_flight(FlightType.RECON, FLIGHT_SIZE)
        # Optional, because what they find out is worth more than the escort, and they
        # stay out of the reach of known air defenses anyway.
        self.propose_flight(FlightType.SEAD_ESCORT, 2, EscortType.Sead, optional=True)
        self.propose_flight(FlightType.ESCORT, 2, EscortType.AirToAir, optional=True)
