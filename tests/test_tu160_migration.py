"""Old saves have Tu-160 squadrons with tasks that crash mission generation."""

from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

from dcs.planes import Tu_160, Tu_22M3

from game.ato import FlightType
from game.migrator import Migrator


def test_tu160_squadrons_and_missions_are_limited_to_strike() -> None:
    def flight(plane: Any, task: FlightType) -> Any:
        return SimpleNamespace(
            unit_type=SimpleNamespace(dcs_unit_type=plane), flight_type=task
        )

    def package(*flights: Any) -> Any:
        return MagicMock(flights=list(flights), primary_flight=flights[0])

    tasks = {FlightType.STRIKE, FlightType.DEAD, FlightType.BAI}
    squadrons = [
        SimpleNamespace(
            aircraft=SimpleNamespace(dcs_unit_type=plane),
            auto_assignable_mission_types=set(tasks),
        )
        for plane in (Tu_160, Tu_22M3)
    ]
    bad = package(flight(Tu_160, FlightType.DEAD), flight(Tu_22M3, FlightType.ESCORT))
    good = package(flight(Tu_160, FlightType.STRIKE))
    mixed = package(flight(Tu_22M3, FlightType.DEAD), flight(Tu_160, FlightType.BAI))
    coalition = MagicMock()
    coalition.air_wing.iter_squadrons.return_value = squadrons
    coalition.ato.packages = [bad, good, mixed]
    migrator = Migrator.__new__(Migrator)
    migrator.game = MagicMock(coalitions=[coalition])

    migrator._limit_tu160_to_strike()

    assert squadrons[0].auto_assignable_mission_types == {FlightType.STRIKE}
    assert squadrons[1].auto_assignable_mission_types == tasks
    coalition.ato.remove_package.assert_called_once_with(bad)
    good.remove_flight.assert_not_called()
    mixed.remove_flight.assert_called_once_with(mixed.flights[1])
