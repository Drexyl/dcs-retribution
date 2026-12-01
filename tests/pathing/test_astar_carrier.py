"""Flies whole missions with the carrier controller against a simulated sea."""

from __future__ import annotations

import math
import random
from typing import Any, Optional

import pytest
from dcs.weather import Wind

from game.missiongenerator.pathingdata import flight_ops_course
from tests.pathing import harness

NM = 1852
KNOT = 0.514444
OPEN_SEA = "return 3"
# Land everywhere north of x = 40 km, and an island to the south east.
COAST = """
if x > 40000 then return 1 end
if math.abs(x + 30000) < 6000 and math.abs(y - 20000) < 6000 then return 1 end
return 3
"""
# A gulf about 50 km long and 30 km wide, closed on all sides.
GULF = "return (math.abs(x) < 25000 and math.abs(y) < 15000) and 3 or 1"


class Mission:
    def __init__(
        self,
        sea: str = OPEN_SEA,
        wind_to: float = 180,
        wind_kt: float = 10,
        windows: str = "",
        recoveries: str = "",
        kind: str = "CV",
        deck: float = -9.1359,
        options: str = "{}",
        escorts: bool = True,
        x: float = 0,
        y: float = 0,
        data: str = "",
    ) -> None:
        names = '"escort"' if escorts else ""
        self.lua = harness.make_lua(
            data=f"""{{ Carriers = {{ {{ group = "cv", unit = "cv-1", name = "CVN-72",
                side = "blue", kind = "{kind}", deckAngle = "{deck}",
                stationX = "{x}", stationY = "{y}", escorts = {{ {names} }},
                windows = {{ {windows} }}, recoveries = {{ {recoveries} }} }} }},
                {data} }}""",
            options=options,
        )
        wx = math.cos(math.radians(wind_to)) * wind_kt * KNOT
        wz = math.sin(math.radians(wind_to)) * wind_kt * KNOT
        self.lua.execute(f"""
            MOCK.surface = function(x, y) {sea} end
            MOCK.wind = {{ x = {wx}, y = 0, z = {wz} }}
            MOCK.add_group({{ name = "cv", side = 2, category = 3,
                units = {{ {{ name = "cv-1", type = "CVN_72", x = {x}, y = {y} }} }},
                route = {{ {{x={x},y={y},speed=8}}, {{x={x}+100000,y={y},speed=8}} }} }})
            local escorts = {str(escorts).lower()}
            MOCK.add_group({{ name = "escort", side = 2, category = 3,
                units = {{ {{ x = {x} + 2500, y = {y} + 2500 }}, {{ x = {x} + 2500, y = {y} - 2000 }} }},
                route = {{ {{x={x},y={y},speed=8}}, {{x={x}+100000,y={y},speed=8}} }} }})
            TRACK = {{}}
            AGROUND = {{}}
            MOCK.on_step = function()
                local cv = MOCK.groups.cv.units[1]
                local c = RETPATH and RETPATH.carriers and RETPATH.carriers.cv
                TRACK[#TRACK + 1] = {{ t = MOCK.now, x = cv.x, y = cv.y, h = cv.heading,
                    v = math.sqrt((cv.vx or 0)^2 + (cv.vz or 0)^2), mode = c and c.mode or "",
                    busy = c and c.busy or false, urgent = c and c.urgent or false,
                    paused = c and c.airboss and c.airboss:IsPaused() or false,
                    turns = c and c.turns or 0 }}
                for _, name in ipairs(escorts and {{"cv", "escort"}} or {{"cv"}}) do
                    for _, u in ipairs(MOCK.groups[name].units) do
                        if MOCK.surface(u.x, u.y) ~= 3 then
                            AGROUND[#AGROUND + 1] = name .. " at " .. MOCK.now
                        end
                    end
                end
            end
            """)

    def start(self) -> Mission:
        harness.start(self.lua)
        return self

    def run(self, minutes: float, dt: float = 2) -> Mission:
        self.lua.execute(f"MOCK.run({minutes * 60}, {dt})")
        assert harness.errors(self.lua) == []
        return self

    def aircraft(
        self, name: str, x: float, y: float, alt: float, vx: float = 0, **kw: Any
    ) -> None:
        player = '"Pilot"' if kw.get("player") else "nil"
        in_air = str(kw.get("in_air", True)).lower()
        self.lua.execute(f"""
            MOCK.add_group({{ name = "{name}", side = {kw.get("side", 2)}, category = 0,
                units = {{ {{ name = "{name}-1", x = {x}, y = {y}, alt = {alt}, vx = {vx},
                    in_air = {in_air}, player = {player} }} }} }})
            """)

    def track(self, start: float = 0, stop: float = 1e9) -> list[Any]:
        return [
            s for s in self.lua.eval("TRACK").values() if start * 60 <= s.t <= stop * 60
        ]

    @property
    def aground(self) -> list[str]:
        return list(self.lua.eval("AGROUND").values())

    def modes(self, start: float = 0, stop: float = 1e9) -> set[str]:
        return {s.mode for s in self.track(start, stop)}


def off_course(sample: Any, course: float) -> float:
    return abs((math.degrees(sample.h) - course + 180) % 360 - 180)


def into_wind_course(wind_to: float, wind_kt: float, deck: float) -> float:
    return flight_ops_course(Wind(int(wind_to), wind_kt * KNOT), deck, 25)[0].degrees


@pytest.mark.parametrize("deck", [-9.1359, -7.0, 0.0])
@pytest.mark.parametrize("wind_to", [0, 77, 200])
@pytest.mark.parametrize("wind_kt", [0, 6, 14, 30, 45])
def test_course_matches_the_kneeboard(
    deck: float, wind_to: int, wind_kt: float
) -> None:
    lua = harness.make_lua()
    upwind = math.radians(wind_to + 180)
    heading, speed = lua.eval(
        f"{{RETPATH.flight_ops_course({upwind}, {wind_kt}, {deck}, 25, 30)}}"
    ).values()
    course, expected_speed = flight_ops_course(Wind(wind_to, wind_kt * KNOT), deck, 25)
    diff = (math.degrees(heading) - course.degrees + 180) % 360 - 180
    assert abs(diff) <= 0.51
    assert speed == pytest.approx(expected_speed, abs=1e-3)


def test_steams_into_wind_for_every_planned_window() -> None:
    mission = Mission(windows='"300:1800", "5400:7200"').start().run(150)
    course = into_wind_course(180, 10, -9.1359)
    for start, stop in [(8, 30), (90, 120)]:
        for s in mission.track(start, stop):
            assert s.mode == "INTO_WIND", f"{s.mode} at {s.t / 60:.0f} min"
            assert off_course(s, course) < 3
            assert s.v == pytest.approx(
                flight_ops_course(Wind(180, 10 * KNOT), -9.1359, 25)[1] * KNOT, abs=0.1
            )
    assert mission.aground == []


def test_comes_back_towards_station_between_windows() -> None:
    mission = Mission(windows='"300:1800", "9000:10800"').start().run(190)
    furthest = max(math.hypot(s.x, s.y) for s in mission.track())
    # The next leg is centred on the station, so the ship stays within about one leg.
    assert furthest < 25 * NM
    middle = [s for s in mission.track(164, 166)][0]
    assert math.hypot(middle.x, middle.y) < 6 * NM
    assert "REPOSITION" in mission.modes(35, 140)


def test_never_runs_aground_when_the_wind_blows_off_the_land() -> None:
    # Into the wind is straight at the coast, and the whole mission is flight ops.
    mission = Mission(sea=COAST, windows='"0:14400"', x=20000).start().run(240)
    assert mission.aground == []
    flying = [s for s in mission.track(60) if s.mode == "INTO_WIND"]
    assert len(flying) > 0.5 * len(mission.track(60))


def test_confined_gulf_is_survivable() -> None:
    mission = Mission(
        sea=GULF, windows='"600:3600", "7200:10800"', wind_to=250, wind_kt=12
    )
    mission.start().run(240)
    assert mission.aground == []
    assert any(s.mode == "INTO_WIND" for s in mission.track(12, 60))


def test_template_route_into_land_would_have_run_aground() -> None:
    # Shows what the controller is for: same mission, controller not started.
    mission = Mission(sea=COAST, x=20000, escorts=False).run(120)
    assert mission.aground


def test_turns_for_inbound_aircraft_without_a_plan() -> None:
    mission = Mission().start().run(20)
    assert mission.track(19)[-1].mode != "INTO_WIND"
    mission.aircraft("hornet", 30000, 0, 3000, vx=-150)
    mission.run(6)
    assert mission.track()[-1].mode == "INTO_WIND"
    # Gone again: after a while the ship goes back to its own business.
    mission.lua.execute("MOCK.groups.hornet.units[1].alive = false")
    mission.run(20)
    assert mission.track()[-1].mode != "INTO_WIND"


@pytest.mark.parametrize(
    "x, alt, vx, side",
    [
        (30000, 8000, -200, 2),  # high transit
        (30000, 3000, 200, 2),  # outbound
        (80000, 3000, -200, 2),  # out of range
        (30000, 3000, -200, 1),  # hostile
    ],
)
def test_ignores_aircraft_that_are_not_coming(
    x: float, alt: float, vx: float, side: int
) -> None:
    mission = Mission().start().run(15)
    mission.aircraft("other", x, 0, alt, vx=vx, side=side)
    mission.run(4)
    assert mission.track()[-1].mode != "INTO_WIND"


def test_airboss_support_aircraft_do_not_count() -> None:
    mission = Mission().start()
    mission.aircraft("RescueHeloGroup#001", 800, 400, 60)
    mission.run(15)
    assert "INTO_WIND" not in mission.modes()


def test_player_on_deck_brings_the_ship_into_wind_but_not_forever() -> None:
    mission = Mission().start()
    mission.aircraft("player", 10, 10, 20, player=True, in_air=False)
    # The mock does not carry the aircraft along, so keep it on the deck.
    mission.lua.execute("""
        local inner = MOCK.on_step
        MOCK.on_step = function()
            inner()
            local cv, p = MOCK.groups.cv.units[1], MOCK.groups.player.units[1]
            p.x, p.y = cv.x, cv.y
        end
        """)
    mission.run(15)
    assert mission.track()[-1].mode == "INTO_WIND"
    mission.run(45)
    assert mission.track()[-1].mode != "INTO_WIND"


def test_does_not_turn_out_of_the_wind_with_aircraft_in_the_pattern() -> None:
    mission = Mission(windows='"60:1500"').start().run(20)
    assert mission.track()[-1].mode == "INTO_WIND"
    mission.aircraft("late", 0, 0, 250)
    mission.lua.execute("""
        local inner = MOCK.on_step
        MOCK.on_step = function()
            inner()
            local cv, p = MOCK.groups.cv.units[1], MOCK.groups.late.units[1]
            p.x, p.y = cv.x - 3000, cv.y
        end
        """)
    mission.run(30)
    assert all(s.mode == "INTO_WIND" for s in mission.track(22))


def test_menu_request_and_status() -> None:
    mission = Mission().start().run(12)
    mission.lua.execute("MOCK.menu['Request flight ops (30 min)|CVN-72']()")
    mission.run(6)
    assert mission.track()[-1].mode == "INTO_WIND"
    mission.lua.execute("MOCK.menu['Report status|CVN-72']()")
    assert "into the wind" in mission.lua.eval("MOCK.messages[#MOCK.messages].text")
    mission.lua.execute("MOCK.menu['End requested flight ops|CVN-72']()")
    mission.run(8)
    assert mission.track()[-1].mode != "INTO_WIND"


def test_lha_steams_straight_into_wind() -> None:
    mission = Mission(kind="LHA", deck=0, wind_to=90, windows='"60:3600"')
    mission.start().run(30)
    assert all(off_course(s, 270) < 2 for s in mission.track(12, 30))


def test_calm_does_not_crash_or_wander() -> None:
    mission = Mission(wind_kt=0, windows='"60:3600"').start().run(60)
    assert mission.aground == []
    assert "INTO_WIND" in mission.modes()


def test_stays_out_of_a_coastal_battery() -> None:
    threats = """Threats = { { group = "battery", side = "red", domain = "naval",
        x = "-35000", y = "0", range = "30000" } }"""
    mission = Mission(windows='"300:1800", "9000:10800"', data=threats)
    mission.lua.execute("""MOCK.add_group({ name = "battery", side = 1, category = 2,
        units = { {x=-35000,y=0} } })""")
    mission.start().run(150)
    # Regaining sea room downwind would be straight at the battery.
    assert min(math.hypot(s.x + 35000, s.y) for s in mission.track()) > 24000


def test_escorts_keep_formation() -> None:
    mission = Mission(windows='"300:3600"').start().run(45)
    cv = mission.lua.eval("MOCK.groups.cv.units[1]")
    escort = mission.lua.eval("MOCK.groups.escort.units[1]")
    assert math.hypot(cv.x - escort.x, cv.y - escort.y) < 7000
    assert mission.aground == []


def test_sunk_carrier_stops_cleanly() -> None:
    mission = Mission(windows='"300:3600"').start().run(8)
    mission.lua.execute("MOCK.groups.cv.units[1].alive = false")
    mission.run(10)
    assert mission.lua.eval("RETPATH.carriers.cv") is None


def archipelago(rng: random.Random) -> str:
    islands: list[str] = []
    while len(islands) < 14:
        x, y = rng.uniform(-80000, 80000), rng.uniform(-80000, 80000)
        radius = rng.uniform(2000, 12000)
        if math.hypot(x, y) > radius + 9000:
            islands.append(
                f"if (x-({x:.0f}))^2 + (y-({y:.0f}))^2 < {radius:.0f}^2 then return 1 end"
            )
    return " ".join(islands) + " return 3"


@pytest.mark.parametrize("seed", range(12))
def test_random_archipelagos(seed: int) -> None:
    rng = random.Random(seed)
    windows = []
    t = rng.randint(0, 1800)
    while t < 4 * 3600:
        stop = t + rng.randint(1200, 5400)
        windows.append(f'"{t}:{stop}"')
        t = stop + rng.randint(1200, 5400)
    mission = Mission(
        sea=archipelago(rng),
        wind_to=rng.uniform(0, 360),
        wind_kt=rng.uniform(0, 25),
        windows=", ".join(windows),
        kind=rng.choice(["CV", "LHA"]),
    )
    mission.start().run(240)
    carrier_aground = [a for a in mission.aground if a.startswith("cv")]
    assert carrier_aground == []
    assert mission.aground == []
    assert any(s.mode == "INTO_WIND" for s in mission.track())


# AIRBOSS ------------------------------------------------------------------------------


class AirbossMission(Mission):
    def __init__(self, start: int = 30, stop: int = 60, **kw: Any) -> None:
        super().__init__(**kw)
        # A real AIRBOSS object, with only the parts that need DCS radio, players and
        # wrappers replaced. Its state machine, recovery windows and wind maths are real.
        self.lua.execute(f"""
            local cv = MOCK.groups.cv
            local unit = cv.units[1]
            local function coord()
                return COORDINATE:New(unit.x, 0, unit.y)
            end
            local wrapper = {{
                GetName = function() return "cv-1" end,
                GetHeading = function() return math.deg(unit.heading) % 360 end,
                GetSpeedMax = function() return 55 end,
                GetVelocityKNOTS = function() return 0 end,
                GetGroup = function() return {{ GetName = function() return "cv" end }} end,
                Route = function() AIRBOSS_ROUTED = (AIRBOSS_ROUTED or 0) + 1 end,
                GetOrientationX = function() return {{ x = math.cos(unit.heading), y = 0, z = math.sin(unit.heading) }} end,
            }}
            AB = BASE:Inherit(AIRBOSS, FSM:New())
            AB.lid, AB.alias = "AIRBOSS | ", "CVN-72"
            AB.carrier = wrapper
            AB.carrierparam = {{ rwyangle = -9.1359 }}
            AB.recoverytimes, AB.windowcount, AB.flights = {{}}, 0, {{}}
            AB.Qpattern, AB.Qmarshal, AB.players = {{}}, {{}}, {{}}
            AB.defaultcase, AB.defaultoffset, AB.case, AB.holdingoffset = 1, 0, 1, 0
            AB.dTturn = 300
            AB.magvar = 0
            AB.currentwp = 1
            AB.waypoints = {{}}
            AB:SetStartState("Idle")
            AB:AddTransition("Idle", "RecoveryStart", "Recovering")
            AB:AddTransition("Recovering", "RecoveryStop", "Idle")
            AB:AddTransition("Recovering", "RecoveryPause", "Paused")
            AB:AddTransition("Paused", "RecoveryUnpause", "Recovering")
            AB:AddTransition("*", "RecoveryCase", "*")
            AB.GetCoordinate = function() return coord() end
            AB.GetHeading = function() return math.deg(unit.heading) % 360 end
            AB.GetWind = function()
                return (math.deg(math.atan2(-MOCK.wind.z, -MOCK.wind.x)) + 360) % 360,
                    math.sqrt(MOCK.wind.x ^ 2 + MOCK.wind.z ^ 2)
            end
            for _, n in ipairs({{ "_MarshalCallRecoveryStart", "_MarshalCallRecoveryStopped",
                "_MarshalCallRecoveryPausedResumedAt", "_MarshalCallResumeRecovery",
                "MessageToPattern" }}) do
                AB[n] = function() end
            end
            AB._GetQueueInfo = function(self, q) return #q, #q end
            AirbossInstances = {{ ["cv-1"] = AB }}
            AB:AddRecoveryWindow({start} * 60, {stop} * 60, 1, nil, true, 20, true)
            timer.scheduleFunction(function(_, now)
                AB:_CheckRecoveryTimes()
                return now + 30
            end, nil, 20)
            """)

    def state(self) -> str:
        return str(self.lua.eval("AB:GetState()"))


def airboss_course(mission: Mission) -> float:
    return float(mission.lua.eval("(AB:GetHeadingIntoWind(20))")) % 360


def test_airboss_window_is_flown_on_airboss_course() -> None:
    mission = AirbossMission(wind_kt=12)
    mission.start().run(75)
    course = airboss_course(mission)
    samples = mission.track(31, 59)
    assert all(s.mode == "INTO_WIND" for s in samples)
    assert all(off_course(s, course) < 3 for s in samples)
    assert mission.state() == "Idle"
    assert not mission.lua.eval("AB.turnintowind") and not mission.lua.eval("AB.detour")
    assert mission.track()[-1].mode != "INTO_WIND"
    # AIRBOSS's own route (a straight leg 24 hours long) must never be issued.
    assert mission.lua.eval("AIRBOSS_ROUTED") is None


def test_airboss_next_waypoint_stays_usable() -> None:
    mission = AirbossMission()
    mission.start().run(40)
    assert mission.lua.eval("AB:_GetNextWaypoint():GetVelocity()") > 0
    assert mission.lua.eval("#AB.waypoints") >= 2


def test_launches_before_the_airboss_window_are_covered() -> None:
    mission = AirbossMission(start=60, stop=90, windows='"300:1200"')
    mission.start().run(100)
    assert all(s.mode == "INTO_WIND" for s in mission.track(6, 20))
    assert "INTO_WIND" not in mission.modes(35, 50)
    assert all(s.mode == "INTO_WIND" for s in mission.track(61, 89))


def test_positions_for_the_airboss_window_near_a_coast() -> None:
    mission = AirbossMission(
        start=70, stop=110, sea=COAST, x=30000, wind_kt=8, escorts=False
    )
    mission.start().run(120)
    assert mission.aground == []
    # It moved early enough that the whole window is flown on one leg.
    assert all(s.mode == "INTO_WIND" for s in mission.track(71, 109))
    assert mission.state() == "Idle"


def test_recovery_is_paused_while_repositioning_and_then_resumed() -> None:
    mission = AirbossMission(
        start=12, stop=200, sea=COAST, x=25000, wind_kt=8, escorts=False
    )
    mission.start().run(195)
    assert mission.aground == []
    moving = [s for s in mission.track(20) if s.mode == "REPOSITION"]
    assert moving and any(s.paused for s in moving)
    pauses = [
        (a.t, b.t)
        for a, b in zip(mission.track(), mission.track()[1:])
        if a.paused != b.paused
    ]
    assert len(pauses) >= 4, "recovery has to resume after each pause"
    # Always steady on the recovery course again before recovery resumes.
    for a, b in zip(mission.track(), mission.track()[1:]):
        if a.paused and not b.paused:
            assert b.mode == "INTO_WIND"
            assert off_course(b, airboss_course(mission)) < 5


def test_no_reposition_with_aircraft_in_the_airboss_pattern_until_it_must() -> None:
    mission = AirbossMission(
        start=12, stop=200, sea=COAST, x=0, wind_kt=8, escorts=False
    )
    mission.lua.execute("AB.Qpattern = { {} }")
    mission.start().run(195)
    assert mission.aground == []
    started: Optional[Any] = None
    for a, b in zip(mission.track(13), mission.track(13)[1:]):
        if a.mode == "INTO_WIND" and b.mode == "REPOSITION":
            started = b
            break
    assert started is not None
    # Land is at x = 40000: it used (almost) all the water it had.
    assert started.x > 34000


def test_skipper_menu_window_is_honoured() -> None:
    mission = AirbossMission(start=120, stop=150)
    mission.start().run(20)
    mission.lua.execute("AB:AddRecoveryWindow(5 * 60, 25 * 60, 1, nil, true, 20, true)")
    mission.run(26)
    assert all(s.mode == "INTO_WIND" for s in mission.track(26, 44))


def test_ato_windows_are_added_only_when_asked_and_free() -> None:
    recoveries = '"2400:3000", "7200:9000"'  # the first overlaps the AIRBOSS window
    off = AirbossMission(recoveries=recoveries)
    off.start().run(1)
    assert off.lua.eval("#AB.recoverytimes") == 1
    on = AirbossMission(recoveries=recoveries, options="{ airbossAtoWindows = true }")
    on.start().run(1)
    assert on.lua.eval("#AB.recoverytimes") == 2
    added = on.lua.eval("AB.recoverytimes[2]")
    assert added.START - on.lua.eval("timer.getTime0()") == pytest.approx(7200, abs=2)
    assert added.CASE == 1 and added.WIND


def test_resume_called_by_an_old_route_is_redirected() -> None:
    mission = AirbossMission()
    mission.start().run(1)
    mission.lua.execute("AB.turnintowind = true; AIRBOSS._ResumeRoute({}, AB, nil)")
    assert not mission.lua.eval("AB.turnintowind")
    mission.lua.execute("AIRBOSS._PassingWaypoint({}, AB, 2, 2)")
    assert mission.lua.eval("AIRBOSS_ROUTED") is None
