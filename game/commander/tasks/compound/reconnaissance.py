from collections.abc import Iterator

from game.commander.tasks.primitive.recon import PlanRecon
from game.commander.theaterstate import TheaterState
from game.htn import CompoundTask, Method


class PlanReconnaissance(CompoundTask[TheaterState]):
    def each_valid_method(self, state: TheaterState) -> Iterator[Method[TheaterState]]:
        for target in state.recon_targets:
            yield [PlanRecon(target)]
