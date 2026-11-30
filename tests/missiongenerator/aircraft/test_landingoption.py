from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from dcs.planes import B_52H, C_130, E_2C, FA_18C_hornet, KC_135, S_3B, Tu_22M3
from dcs.unittype import FlyingType

from game.ato import FlightType
from game.dcs.aircrafttype import AircraftType
from game.missiongenerator.aircraft.aircraftbehavior import AircraftBehavior
from game.missiongenerator.aircraft.landingoption import OptLanding, landing_options_for
from game.settings import Settings


def _flight(
    large: bool = False,
    restrict_pair: bool = False,
    overhead: bool = False,
    helo: bool = False,
    fleet: bool = False,
) -> MagicMock:
    settings = Settings()
    settings.ai_restrict_large_aircraft_pair_landing = restrict_pair
    settings.ai_overhead_break_landing = overhead
    game = SimpleNamespace(settings=settings)
    flight = MagicMock()
    flight.is_helo = helo
    flight.arrival.is_fleet = fleet
    flight.unit_type.is_large_airplane = large
    flight.coalition.game = game
    flight.squadron.coalition.game = game
    flight.client_count = 0
    return flight


@pytest.mark.parametrize(
    "flight,expected",
    [
        (_flight(), []),
        (_flight(large=True), []),
        (_flight(large=True, restrict_pair=True), [2]),
        (_flight(large=True, restrict_pair=True, overhead=True), [3, 2]),
        (_flight(large=True, overhead=True), [3]),
        (_flight(restrict_pair=True), []),
        (_flight(overhead=True), [3]),
        (_flight(restrict_pair=True, overhead=True), [3]),
        (_flight(overhead=True, helo=True), [3]),
        (_flight(overhead=True, fleet=True), [3]),
        (_flight(large=True, restrict_pair=True, fleet=True), []),
    ],
)
def test_landing_options_for(flight: MagicMock, expected: list[int]) -> None:
    assert [o.value for o in landing_options_for(flight)] == expected


@pytest.mark.parametrize(
    "dcs_type,expected",
    [
        (B_52H, True),
        (KC_135, True),
        (C_130, True),
        (Tu_22M3, True),
        (E_2C, True),
        (S_3B, False),
        (FA_18C_hornet, False),
    ],
)
def test_is_large_airplane(dcs_type: type[FlyingType], expected: bool) -> None:
    aircraft = AircraftType.__new__(AircraftType)
    object.__setattr__(aircraft, "dcs_unit_type", dcs_type)
    assert aircraft.is_large_airplane is expected


def test_options_are_set_on_first_waypoint() -> None:
    flight = _flight(large=True, restrict_pair=True, overhead=True)
    point = SimpleNamespace(tasks=[])
    group = MagicMock(points=[point])
    AircraftBehavior(FlightType.FERRY, MagicMock()).configure_behavior(flight, group)
    options = [t for t in point.tasks if isinstance(t, OptLanding)]
    params = [o.params["action"]["params"] for o in options]
    assert params == [{"name": 36, "value": 3}, {"name": 36, "value": 2}]
    assert all(type(p["value"]) is int for p in params)
