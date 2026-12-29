from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest
from dcs.mapping import Point
from dcs.planes import C_130J_30
from dcs.task import ControlledTask
from dcs.terrain import Caucasus

from game import persistency
from game.ato.flightplans.airassault import AirAssaultLayout
from game.ato.flighttype import FlightType
from game.dcs.aircrafttype import AircraftType
from game.missiongenerator.aircraft.waypoints.airassaultingress import (
    AirAssaultIngressBuilder,
)
from pydcs_extensions.hercules.hercules import Hercules


def _tasks_for(unit_type: Any) -> list[Any]:
    terrain = Caucasus()
    # Bypass __init__, which needs a full mission and flight.
    builder: Any = object.__new__(AirAssaultIngressBuilder)
    builder.register_special_ingress_points = MagicMock()
    builder.group = MagicMock()
    builder.group.name = "Herc group"
    builder.group.units = [MagicMock(unit_type=unit_type)]
    layout = MagicMock(spec=AirAssaultLayout)
    layout.ingress = MagicMock(position=Point(0, 0, terrain))
    builder.flight = MagicMock()
    builder.flight.flight_plan.layout = layout
    builder.flight.package.target.position = Point(20000, 0, terrain)
    waypoint = MagicMock()
    builder.add_tasks(waypoint)
    return [call.args[0] for call in waypoint.add_task.call_args_list]


def test_anubis_hercules_drops_once_and_stops_when_dropped() -> None:
    (task,) = _tasks_for(Hercules)
    assert isinstance(task, ControlledTask)
    bombing = task.params["task"]
    assert bombing["id"] == "CarpetBombing"
    assert bombing["params"]["attackQtyLimit"] is True
    assert bombing["params"]["attackQty"] == 1
    # The target is at x = 20000 and the flight comes from x = 0. The AI releases about
    # 1800 m before its aim point, which centres the drop 3100 m short of the target.
    assert bombing["params"]["x"] == pytest.approx(20000 - 1300)
    assert bombing["params"]["carpetLength"] == 1200
    # Must match the flag set by Hercules_Cargo.lua.
    assert task.params["stopCondition"] == {
        "userFlag": "airdrop-Herc group",
        "userFlagValue": True,
    }


def test_other_aircraft_do_not_bomb() -> None:
    assert not _tasks_for(C_130J_30)


def test_c130j_30_is_offered_for_air_assault(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Loading the aircraft looks for the user's overrides in the saved games folder.
    monkeypatch.setattr(persistency, "_dcs_saved_game_folder", str(tmp_path))
    aircraft = AircraftType.named("C-130J-30")
    assert aircraft.capable_of(FlightType.AIR_ASSAULT)
    # Transport stays its main job.
    assert aircraft.task_priority(FlightType.TRANSPORT) > aircraft.task_priority(
        FlightType.AIR_ASSAULT
    )
