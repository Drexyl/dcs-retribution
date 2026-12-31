from collections.abc import Iterator

from game.ato.flighttype import FlightType
from game.commander.tasks.primitive.specialmission import PlanSpecialMission
from game.commander.theaterstate import TheaterState
from game.htn import CompoundTask, Method

PAIRS = frozenset({FlightType.HVA_CAP, FlightType.SCUD_HUNT, FlightType.CONVOY_ESCORT})


class PlanSpecialMissions(CompoundTask[TheaterState]):
    """With what is left over, one of each kind."""

    def each_valid_method(self, state: TheaterState) -> Iterator[Method[TheaterState]]:
        for task, target in state.special_missions:
            yield [PlanSpecialMission(target, task, 2 if task in PAIRS else 1)]
