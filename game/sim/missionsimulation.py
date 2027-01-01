from __future__ import annotations

import json
import time
from datetime import timedelta
from pathlib import Path
from typing import Any, Optional, TYPE_CHECKING

from game.debriefing import Debriefing
from game.missiongenerator import MissionGenerator
from game.settings.settings import FastForwardStopCondition, CombatResolutionMethod
from game.unitmap import UnitMap
from .aircraftsimulation import AircraftSimulation
from .missionresultsprocessor import MissionResultsProcessor
from ..profiling import logged_duration

if TYPE_CHECKING:
    from game import Game
    from .gameupdateevents import GameUpdateEvents


TICK = timedelta(seconds=1)


class SimulationAlreadyCompletedError(RuntimeError):
    def __init__(self) -> None:
        super().__init__("Simulation already completed")


class MissionSimulation:
    def __init__(self, game: Game) -> None:
        self.game = game
        self.unit_map: Optional[UnitMap] = None
        self.aircraft_simulation = AircraftSimulation(self.game)
        self.completed = False
        self.time = self.game.conditions.start_time
        self.miz_generated_at: float = 0.0
        self.mission_id: str | None = None

    def begin_simulation(self) -> None:
        self.time = self.game.conditions.start_time
        self.aircraft_simulation.begin_simulation()

    def tick(
        self,
        events: GameUpdateEvents,
        combat_resolution_method: CombatResolutionMethod,
        force_continue: bool,
    ) -> GameUpdateEvents:
        self.time += TICK
        if self.completed:
            raise RuntimeError("Simulation already completed")
        if (
            self.game.settings.fast_forward_stop_condition
            == FastForwardStopCondition.DISABLED
        ):
            events.complete_simulation()
            return events

        # Stop fast forward if there are no clients and the settings require a player to reach a certain state.
        if (
            not self.game.ato_has_clients()
            and self.game.settings.fast_forward_stop_condition
            in {
                FastForwardStopCondition.PLAYER_TAKEOFF,
                FastForwardStopCondition.PLAYER_TAXI,
                FastForwardStopCondition.PLAYER_STARTUP,
                FastForwardStopCondition.PLAYER_AT_IP,
            }
        ):
            events.complete_simulation()
            return events

        self.aircraft_simulation.on_game_tick(
            events, self.time, TICK, combat_resolution_method, force_continue
        )
        self.completed = events.simulation_complete
        return events

    def generate_miz(self, output: Path) -> None:
        with logged_duration("Mission generation"):
            generator = MissionGenerator(self.game, self.time)
            self.unit_map = generator.generate_miz(output)
        self.mission_id = generator.mission_data.mission_id
        self.miz_generated_at = time.time()

    def debrief_current_state(self, state_path: Path) -> Debriefing | None:
        """Returns None if the file holds the results of another mission."""
        with state_path.open("r", encoding="utf-8") as state_file:
            data = json.load(state_file)
        # A mission that was given up may still be running on a server.
        if data.get("mission_id", self.mission_id) != self.mission_id:
            return None
        return self.debrief(data)

    def debrief(self, data: dict[str, Any]) -> Debriefing:
        if self.unit_map is None:
            raise RuntimeError(
                "Simulation has no unit map. Results processing began before a mission "
                "was generated."
            )

        debriefing = Debriefing(data, self.game, self.unit_map)
        debriefing.merge_simulation_results(self.aircraft_simulation.results)
        return debriefing

    def process_results(self, debriefing: Debriefing, events: GameUpdateEvents) -> None:
        if self.unit_map is None:
            raise RuntimeError(
                "Simulation has no unit map. Results processing began before a mission "
                "was generated."
            )

        MissionResultsProcessor(self.game).commit(debriefing, events)

    def finish(self) -> None:
        self.unit_map = None
