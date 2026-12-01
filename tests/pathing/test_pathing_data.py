from __future__ import annotations

import math
from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Any, cast

import pytest
from dcs.action import AITaskPush, DoScript
from dcs.mapping import Point
from dcs.weather import Wind

from game.ground_forces.combat_stance import CombatStance
from game.missiongenerator.flotgenerator import FlotGenerator
from game.missiongenerator.luagenerator import LuaData
from game.missiongenerator.missiondata import FrontLinePathingInfo, MissionData
from game.missiongenerator.pathingdata import (
    PathingDataGenerator,
    airboss_controls,
    flight_ops_course,
    merge_windows,
    pathing_enabled,
    pathing_option,
)
from game.plugins import LuaPluginManager
from game.settings import Settings
from game.theater.player import Player
from tests.pathing import harness

START = datetime(2000, 6, 1, 12)


def settings(**plugins: Any) -> Any:
    return SimpleNamespace(
        plugins={k.replace("__", "."): v for k, v in plugins.items()},
        perf_frontline_units_prefer_roads=False,
    )


def test_plugin_is_off_by_default_and_loads_after_airboss() -> None:
    plugins = LuaPluginManager.plugins()
    names = [p.definition.identifier for p in plugins]
    assert names.index("astarpathing") > names.index("airboss")
    plugin = plugins[names.index("astarpathing")]
    assert plugin.definition.enabled_by_default is False


def test_plugin_files_exist_and_are_not_blocked_by_pretense() -> None:
    plugin = next(
        p
        for p in LuaPluginManager.plugins()
        if p.definition.identifier == "astarpathing"
    )
    orders = plugin.definition.work_orders + plugin.definition.config_work_orders
    assert [o.filename for o in orders] == harness.LIBRARY_FILES + [harness.MAIN_FILE]
    for order in orders:
        assert (harness.PLUGIN_DIR / order.filename).exists()
        assert "moose" not in order.filename.lower()
        assert "moose" not in order.mnemonic.lower()


def test_options_need_the_plugin() -> None:
    off = settings(astarpathing__ground=True)
    assert not pathing_enabled(off) and not pathing_option(off, "ground")
    on = settings(astarpathing=True, astarpathing__ground=False)
    assert pathing_enabled(on)
    assert not pathing_option(on, "ground")
    assert pathing_option(on, "ships")
    assert not pathing_enabled(Settings())


@pytest.mark.parametrize(
    "airboss, lha_option, is_lha, side, expected",
    [
        (True, True, False, Player.BLUE, True),
        (True, True, True, Player.BLUE, True),
        (True, False, True, Player.BLUE, False),
        (True, True, False, Player.RED, False),
        (False, True, False, Player.BLUE, False),
    ],
)
def test_airboss_control(
    airboss: bool,
    lha_option: bool,
    is_lha: bool,
    side: Player,
    expected: bool,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeNavalCp:
        captured = side

    FakeNavalCp.is_lha = is_lha  # type: ignore[attr-defined]
    monkeypatch.setattr(
        "game.missiongenerator.pathingdata.NavalControlPoint", FakeNavalCp
    )
    config = settings(airboss=airboss, airboss__enableForLHA=lha_option)
    assert airboss_controls(config, cast(Any, FakeNavalCp())) is expected


def apparent_wind(
    direction: float, speed: float, course: float, ship: float
) -> tuple[float, float]:
    wx = speed * math.cos(math.radians(direction))
    wy = speed * math.sin(math.radians(direction))
    return (
        wx - ship * math.cos(math.radians(course)),
        wy - ship * math.sin(math.radians(course)),
    )


@pytest.mark.parametrize("direction", [0, 45, 180, 270, 359])
@pytest.mark.parametrize("wind_speed_kt", [6, 10, 18])
def test_wind_is_down_the_angled_deck(direction: int, wind_speed_kt: float) -> None:
    angle = -9.1359
    wind = Wind(direction, wind_speed_kt * 0.514444)
    course, speed = flight_ops_course(wind, angle, 25)
    ax, ay = apparent_wind(direction, wind_speed_kt, course.degrees, speed)
    deck = math.radians(course.degrees + angle)
    headwind = -(ax * math.cos(deck) + ay * math.sin(deck))
    crosswind = abs(ax * math.sin(deck) - ay * math.cos(deck))
    assert headwind == pytest.approx(25, abs=1.5)
    assert crosswind < 0.5


def test_straight_deck_steams_straight_into_wind() -> None:
    course, speed = flight_ops_course(Wind(90, 5), 0, 25)
    assert course.degrees == 270
    assert speed == pytest.approx(25 - 5 / 0.514444, abs=0.1)


def test_speed_limits_in_calm_and_gale() -> None:
    assert flight_ops_course(Wind(0, 0), -9, 25)[1] == pytest.approx(25, abs=0.5)
    assert flight_ops_course(Wind(0, 25), -9, 25)[1] == 4
    assert flight_ops_course(Wind(0, 0), -9, 35)[1] == 30


def test_merge_windows() -> None:
    assert merge_windows([(100, 200), (0, 50), (190, 300)], 10) == [
        (0, 50),
        (100, 300),
    ]
    assert merge_windows([(0, 50), (55, 60)], 10) == [(0, 60)]
    assert merge_windows([], 10) == []


def test_front_line_and_threat_export_is_valid_lua() -> None:
    data = MissionData()
    data.pathing_front_line = [
        FrontLinePathingInfo(
            "tanks",
            Player.BLUE,
            cast(Any, SimpleNamespace(x=1, y=2)),
            False,
            9000,
            4,
            cast(Any, SimpleNamespace(x=-100, y=5)),
        ),
        FrontLinePathingInfo(
            "guns", Player.RED, cast(Any, SimpleNamespace(x=3, y=4)), True, 0
        ),
    ]
    data.pathing_convoys = [("Convoy 001", Player.RED)]
    data.pathing_cargo_ships = [("Cargo 001", Player.BLUE)]
    game = SimpleNamespace(
        settings=settings(astarpathing=True),
        theater=SimpleNamespace(ground_objects=[], controlpoints=[]),
    )
    lua_data = LuaData("dcsRetribution")
    PathingDataGenerator(cast(Any, game), data, START).generate(
        lua_data.add_item("Pathing")
    )

    lua = harness.make_lua(moose=False, load=False)
    lua.execute(lua_data.create_operations_lua())
    get = lua.eval
    assert get("dcsRetribution.Pathing.FrontLine[1].group") == "tanks"
    assert get("dcsRetribution.Pathing.FrontLine[1].retreatIndex") == "4"
    assert get("tonumber(dcsRetribution.Pathing.FrontLine[1].retreatX)") == -100
    assert get("dcsRetribution.Pathing.FrontLine[2].artillery") == "true"
    assert get("dcsRetribution.Pathing.FrontLine[2].retreatIndex") == "0"
    assert get("dcsRetribution.Pathing.Convoys[1].side") == "red"
    assert get("dcsRetribution.Pathing.Ships[1].kind") == "cargo"
    # Indirect fire is not a threat, and direct fire is capped.
    assert get("#dcsRetribution.Pathing.Threats") == 1
    assert get("dcsRetribution.Pathing.Threats[1].range") == "4000"


class Plan:
    def __init__(self, takeoff: float, landing: float | None) -> None:
        self.takeoff = START + timedelta(minutes=takeoff)
        self.landing = landing

    def takeoff_time(self) -> datetime:
        return self.takeoff

    def startup_time(self) -> datetime:
        return self.takeoff - timedelta(minutes=4)

    @property
    def landing_time(self) -> datetime:
        if self.landing is None:
            raise NotImplementedError
        return START + timedelta(minutes=self.landing)


def flight_ops(*flights: Any) -> tuple[list[tuple[float, float]], Any]:
    cp = SimpleNamespace(captured=Player.BLUE)
    made = [
        SimpleNamespace(
            flight_plan=Plan(takeoff, landing),
            departure=cp if dep else None,
            arrival=cp if arr else None,
        )
        for takeoff, landing, dep, arr in flights
    ]
    game = SimpleNamespace(
        ato_for=lambda _: SimpleNamespace(packages=[SimpleNamespace(flights=made)])
    )
    generator = PathingDataGenerator(cast(Any, game), MissionData(), START)
    return generator._flight_ops(cast(Any, cp))


def test_flight_ops_windows() -> None:
    windows, recoveries = flight_ops((10, 90, True, True))
    assert windows == [(6 * 60, 20 * 60), (80 * 60, 105 * 60)]
    assert recoveries == [(80 * 60, 105 * 60)]


def test_flight_ops_merges_close_events_and_drops_past_ones() -> None:
    windows, recoveries = flight_ops(
        (-60, 40, True, True), (30, None, True, True), (5, 200, False, False)
    )
    assert windows == [(26 * 60, 55 * 60)]
    assert recoveries == [(30 * 60, 55 * 60)]


def fallback_action(config: Any) -> Any:
    generator: Any = object.__new__(FlotGenerator)
    generator.game = SimpleNamespace(settings=config)
    group = SimpleNamespace(id=7, name="tank group", tasks=[1, 2])
    return generator._fallback_action(group)


def test_fallback_trigger_is_unchanged_when_off() -> None:
    for config in (
        settings(),
        settings(astarpathing=False),
        settings(astarpathing=True, astarpathing__ground=False),
    ):
        action = fallback_action(config)
        assert isinstance(action, AITaskPush)
        assert (action.groupid, action.task_index) == (7, 2)


def test_fallback_trigger_asks_the_plugin_first() -> None:
    action = fallback_action(settings(astarpathing=True))
    assert isinstance(action, DoScript)
    script = action.params[0].id
    lua = harness.make_lua(moose=False, load=False)
    lua.execute("""
        MOCK.add_group({ name = "tank group", side = 2, category = 2, units = { {x=0,y=0} } })
        """)
    lua.execute(script)  # plugin missing: the original task runs
    assert lua.eval("MOCK.pushed[1].group") == "tank group"
    assert lua.eval("MOCK.pushed[1].index") == 2
    lua.execute("RETPATH = { retreat = function(n) ASKED = n; return true end }")
    lua.execute(script)
    assert lua.eval("ASKED") == "tank group"
    assert lua.eval("#MOCK.pushed") == 1
    lua.execute("RETPATH = { retreat = function(n) return false end }")
    lua.execute(script)
    assert lua.eval("#MOCK.pushed") == 2


def test_record_pathing_info() -> None:
    generator: Any = object.__new__(FlotGenerator)
    generator.mission_data = MissionData()
    generator.retreat_indices = {1: 3}
    from game.data.units import UnitClass
    from game.ground_forces.ai_ground_planner import CombatGroupRole

    def made(group_id: int, role: Any, unit_class: UnitClass) -> Any:
        points = [
            SimpleNamespace(position=Point(i, 0, cast(Any, None))) for i in range(3)
        ]
        unit_type = SimpleNamespace(
            unit_class=unit_class, dcs_unit_type=SimpleNamespace(threat_range=3500)
        )
        return (
            SimpleNamespace(id=group_id, name=f"g{group_id}", points=points),
            SimpleNamespace(role=role, unit_type=unit_type),
        )

    groups = [
        made(1, CombatGroupRole.TANK, UnitClass.TANK),
        made(2, CombatGroupRole.ARTILLERY, UnitClass.ARTILLERY),
    ]
    generator._record_pathing_info(Player.BLUE, CombatStance.AGGRESSIVE, groups)
    tank, guns = generator.mission_data.pathing_front_line
    assert tank.retreat_index == 3
    assert tank.retreat is not None and tank.retreat.x == 2
    assert tank.direct_fire_range == 3500 and not tank.artillery
    assert guns.artillery and guns.direct_fire_range == 0 and guns.retreat is None
