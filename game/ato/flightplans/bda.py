from __future__ import annotations

from datetime import timedelta
from typing import Type

from .recon import Builder as ReconBuilder, ReconFlightPlan


class BdaFlightPlan(ReconFlightPlan):
    """Photographs a target once the others have attacked it."""

    @staticmethod
    def builder_type() -> Type[Builder]:
        return Builder

    def default_tot_offset(self) -> timedelta:
        # Late enough for the smoke to clear and the last bombs to fall.
        return timedelta(minutes=10)


class Builder(ReconBuilder):
    def build(self, dump_debug_info: bool = False) -> BdaFlightPlan:
        return BdaFlightPlan(self.flight, self.layout())
