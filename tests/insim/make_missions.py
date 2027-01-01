"""Writes the test missions. See README.md."""

from __future__ import annotations

import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from typing import Any, cast

from dcs import Mission, Point
from dcs.action import SetFlag
from dcs.condition import GroupDead
from dcs.country import Country
from dcs.countries import Russia, USA
from dcs.helicopters import Mi_8MT, UH_1H
from dcs.lua.serialize import dumps
from dcs.mapping import LatLng, Vector2
from dcs.planes import (
    A_10A,
    C_130,
    C_130J_30,
    C_17A,
    E_3A,
    FA_18C_hornet,
    F_14B,
    F_15C,
    MQ_9_Reaper,
    MiG_29A,
)
from dcs.point import MovingPoint, PointAction
from dcs.ships import CVN_71, Dry_cargo_ship_1, PERRY, USS_Arleigh_Burke_IIa
from dcs.statics import Warehouse
from dcs.task import (
    AWACS,
    AWACSTaskAction,
    ActivateBeaconCommand,
    CAP,
    AttackGroup,
    ControlledTask,
    Embarking,
    EmbarkToTransport,
    EngageTargetsInZone,
    Escort,
    EscortTaskAction,
    FireAtPoint,
    GroundAttack,
    Hold,
    Land,
    Reconnaissance,
    SEAD,
    AFAC,
    OptROE,
    OrbitAction,
    SetImmortalCommand,
    Targets,
    Task,
    OptVerticalTakeoffLanding,
    Transport,
)
from dcs.terrain import Caucasus
from dcs.triggers import TriggerOnce, TriggerStart, Event
from dcs.action import DoScript, DoScriptFile
from dcs.translation import String
from dcs.unitgroup import FlyingGroup, MovingGroup, VehicleGroup
from dcs.vehicles import AirDefence, Armor, Artillery, Infantry, Unarmed
from dcs.weather import Wind

from game import Game
from game.ground_forces.ai_ground_planner import CombatGroupRole
from game.missiongenerator.airdefence import AirDefenceEngine
from game.missiongenerator.formations import arrange
from game.missiongenerator.luagenerator import LuaGenerator
from game.missiongenerator.luatables import lua_table
from game.missiongenerator.missiondata import MissionData
from game.missiongenerator.movers import Mover, MoverKind
from game.missiongenerator.scriptedgroups import (
    ScriptedGroup,
    ScriptedGroupExtractor,
    scripted_groups_lua,
)
from game.plugins import LuaPluginManager
from game.radio.radios import RadioRegistry
from game.settings import Settings
from game.theater import ConflictTheater
from game.theater.landmap import load_landmap
from game.theater.pathing import around_land, patrol_box, sea_paths
from game.unitmap import UnitMap
from game.utils import Heading

HERE = Path(__file__).parent
OUTPUT = Path("dcs-test-missions")

_AIRPLANE, _GROUND, _SHIP = 0, 2, 3


@contextmanager
def only_reckoning(options: dict[str, Any]) -> Iterator[Settings]:
    """Switches the other plugins off for a while.

    The plugins are shared by everything that runs in this process, such as other tests.
    """
    settings = Settings()
    LuaPluginManager.load_settings(settings)
    for identifier in list(settings.plugins):
        if "." not in identifier:
            settings.plugins[identifier] = identifier in ("base", "reckoning")
    settings.plugins["reckoning.diagnostics"] = True
    for name, value in options.items():
        cast(dict[str, Any], settings.plugins)[f"reckoning.{name}"] = value
    LuaPluginManager.load_settings(settings)
    try:
        yield settings
    finally:
        LuaPluginManager.load_settings(Settings())


class TestMission:
    # Not a test case, whatever pytest thinks of the name.
    __test__ = False

    def __init__(self) -> None:
        self.mission = Mission(Caucasus())
        self.usa = cast(Country, self.mission.country(USA.name))
        self.russia = cast(Country, self.mission.country(Russia.name))
        for name in ("Batumi", "Kobuleti", "Senaki-Kolkhi", "Kutaisi"):
            self.mission.terrain.airports[name].set_blue()
        self.scripted: list[ScriptedGroup] = []
        self.expected: dict[str, Any] = {}

    def point(self, x: float, y: float) -> Point:
        return Point(x, y, self.mission.terrain)

    def airport(self, name: str) -> Point:
        return self.mission.terrain.airports[name].position

    def rename_units(self, group: MovingGroup[Any]) -> None:
        for number, unit in enumerate(group.units, 1):
            unit.name = f"{group.name}-{number}"

    def by_script(
        self, country: Country, group: MovingGroup[Any], at_start: bool = True
    ) -> None:
        """Moves a group from the mission file to the script."""
        kinds: list[tuple[int, list[Any]]] = [
            (_AIRPLANE, country.plane_group),
            (_GROUND, country.vehicle_group),
            (_SHIP, country.ship_group),
        ]
        category, groups = next(k for k in kinds if group in k[1])
        groups.remove(group)
        side = 2 if country is self.usa else 1
        table = ScriptedGroupExtractor(self.mission, UnitMap()).as_table(group)
        self.scripted.append(ScriptedGroup(side, country.id, category, table, at_start))
        self.expected[group.name] = {
            "group": group.id,
            "units": {u.name: u.id for u in group.units},
        }

    def save(
        self,
        path: Path,
        script: str,
        before: str = "",
        placement: str = "Off",
        options: dict[str, Any] | None = None,
    ) -> None:
        mission = self.mission
        # Something to get into, so that the mission can be started and watched.
        mission.flight_group_from_airport(
            self.usa,
            "Observer",
            A_10A,
            mission.terrain.airports["Batumi"],
        ).set_client()
        with only_reckoning({"placement": placement, **(options or {})}) as settings:
            self._save_with_plugins(path, script, before, settings)

    def _save_with_plugins(
        self, path: Path, script: str, before: str, settings: Settings
    ) -> None:
        mission = self.mission
        # There is no campaign, but its settings say which air defence scripts run.
        game = cast(Game, SimpleNamespace(settings=settings))
        generator = LuaGenerator(
            game, mission, cast(MissionData, None), RadioRegistry()
        )
        generator.inject_lua_trigger(
            "-- Don't touch the results of a real mission.\n"
            "if os then\n"
            "    local original = os.getenv\n"
            "    os.getenv = function(name)\n"
            '        if name == "RETRIBUTION_EXPORT_DIR" then return nil end\n'
            "        return original(name)\n"
            "    end\n"
            "end\n"
            "dcsRetribution = { plugins = {}, Reckoning = {\n"
            "    radio = { [2] = { frequency = 251, modulation = 0 } },\n"
            '    pools = { ["vehicle/test"] = { side = 2, kind = "vehicle", '
            'type = "M-1 Abrams", count = 4 } },\n'
            "} }\n" + str(dumps(self.expected, "EXPECTED")) + "\n" + before,
            "Set up the test",
        )
        with TemporaryDirectory() as folder:
            generator.inject_generated_script(
                "reckoning_groups.lua", scripted_groups_lua(self.scripted)
            )
            generator.inject_plugins()
            for name in ("harness.lua", script):
                trigger = TriggerStart(comment=f"Load {name}")
                key = mission.map_resource.add_resource_file(HERE / name)
                trigger.add_action(DoScriptFile(key))
                mission.triggerrules.triggers.append(trigger)
            path.parent.mkdir(parents=True, exist_ok=True)
            mission.save(path)
        generator.clean_up()


def _add_attack(test: TestMission, kind: str, position: Point) -> None:
    trucks = test.mission.vehicle_group(
        test.russia, f"{kind} trucks", Unarmed.Ural_375, position, group_size=4
    )
    test.rename_units(trucks)
    start = position.point_from_heading(270, 30000)
    attackers = test.mission.flight_group_inflight(
        test.usa, f"Attackers of {kind.lower()}", A_10A, start, 2500, 550, GroundAttack
    )
    for unit in attackers.units:
        for pylon in (3, 4, 8, 9):
            stations = getattr(A_10A, f"Pylon{pylon}")
            unit.load_pylon(stations.Mk_82___500lb_GP_Bomb_LD)
    ingress = attackers.add_waypoint(position.point_from_heading(270, 15000), 2500, 550)
    ingress.tasks.append(OptROE(OptROE.Values.OpenFire))
    ingress.tasks.append(AttackGroup(trucks.id))
    attackers.add_waypoint(position.point_from_heading(270, 60000), 3000, 550)
    if kind == "Scripted":
        test.by_script(test.russia, trucks)


def _add_escort(test: TestMission, kind: str, start: Point) -> None:
    transport = test.mission.flight_group_inflight(
        test.usa, f"{kind} transport", C_17A, start, 8000, 800, Transport
    )
    test.rename_units(transport)
    transport.add_waypoint(start.point_from_heading(300, 200000), 8000, 800)
    escort = test.mission.flight_group_inflight(
        test.usa,
        f"Escort of {kind.lower()}",
        F_15C,
        start.point_from_heading(210, 3000),
        8500,
        800,
        Escort,
    )
    test.rename_units(escort)
    escort.points[0].tasks.append(
        EscortTaskAction(
            group_id=transport.id, position={"x": -500.0, "y": 500.0, "z": 500.0}
        )
    )
    # Where it goes if it has nobody to escort: the other way.
    escort.add_waypoint(start.point_from_heading(120, 30000), 8500, 800)
    if kind == "Scripted":
        test.by_script(test.usa, transport)


PICKUPS = {
    "Campaign": "as CSAR flights do it",
    "Scripted": "the same, soldier created by script",
    "Nobody": "waits in full if the soldier can't board",
    "Cluster": "two soldiers, both named in the orders",
    "Unnamed": "two soldiers, but the orders name only the first",
}


def _add_soldier(
    test: TestMission, name: str, position: Point, boards: bool = True
) -> VehicleGroup:
    soldier = test.mission.vehicle_group(test.usa, name, Infantry.Soldier_M4, position)
    test.rename_units(soldier)
    if boards:
        soldier.points[0].tasks.append(
            EmbarkToTransport(position=Vector2(position.x, position.y), zone_radius=300)
        )
    return soldier


def _add_pickup(test: TestMission, kind: str, position: Point) -> None:
    infantry = _add_soldier(test, f"{kind} soldier", position, kind != "Nobody")
    passengers = [infantry.id]
    if kind in ("Cluster", "Unnamed"):
        # As far from the helicopter as the other one.
        mate = _add_soldier(test, f"{kind} mate", position.point_from_heading(270, 300))
        if kind == "Cluster":
            passengers.append(mate.id)
    touchdown = position.point_from_heading(270, 150)
    helicopter = test.mission.flight_group_inflight(
        test.usa,
        f"{kind} helicopter",
        UH_1H,
        position.point_from_heading(270, 6000),
        300,
        180,
        Transport,
    )
    test.rename_units(helicopter)
    landing = helicopter.add_waypoint(touchdown, 100, 150)
    landing.tasks.append(OptVerticalTakeoffLanding(True))
    landing.tasks.append(
        Embarking(
            position=Vector2(touchdown.x, touchdown.y),
            groupids=passengers,
            duration=300,
        )
    )
    helicopter.add_waypoint(position.point_from_heading(270, 10000), 300, 180)
    # Above the ground: some of the airfields lie higher than these numbers.
    for item in [*helicopter.units, *helicopter.points]:
        item.alt_type = "RADIO"
    if kind == "Scripted":
        test.by_script(test.usa, infantry)


def _add_target(test: TestMission, kind: str, position: Point, flag: int) -> None:
    target = test.mission.vehicle_group(
        test.russia, f"{kind} target", Unarmed.Ural_375, position
    )
    test.rename_units(target)
    trigger = TriggerOnce(Event.NoEvent, f"{kind} target is dead")
    trigger.add_condition(GroupDead(target.id))
    trigger.add_action(SetFlag(flag))
    test.mission.triggerrules.triggers.append(trigger)
    if kind == "Scripted":
        test.by_script(test.russia, target)


def make_scripted_groups_mission(folder: Path) -> Path:
    test = TestMission()
    senaki = test.airport("Senaki-Kolkhi")
    kobuleti = test.airport("Kobuleti")
    _add_attack(test, "Scripted", test.point(senaki.x + 9000, senaki.y))
    # On an airfield, where nothing hides them.
    _add_attack(test, "Control", test.airport("Sukhumi-Babushara"))
    _add_escort(test, "Scripted", test.point(kobuleti.x - 20000, kobuleti.y - 60000))
    _add_escort(test, "Control", test.point(kobuleti.x + 40000, kobuleti.y - 60000))
    _add_target(test, "Scripted", test.point(kobuleti.x + 300, kobuleti.y - 200), 71)
    _add_target(test, "Control", test.point(kobuleti.x + 300, kobuleti.y + 200), 72)

    ship = test.mission.ship_group(
        test.usa,
        "Scripted ship",
        Dry_cargo_ship_1,
        test.point(kobuleti.x, kobuleti.y - 30000),
    )
    test.rename_units(ship)
    test.by_script(test.usa, ship)
    for name, offset, at_start in (
        ("Scripted infantry", 400, True),
        ("Scripted late group", 500, True),
        ("Scripted request", 700, False),
    ):
        group = test.mission.vehicle_group(
            test.usa,
            name,
            Infantry.Soldier_M4 if "infantry" in name else Unarmed.M_818,
            test.point(kobuleti.x + offset, kobuleti.y),
        )
        test.rename_units(group)
        group.late_activation = "late" in name
        test.by_script(test.usa, group, at_start)

    path = folder / "reckoning-test-1-scripted-groups.miz"
    test.save(path, "scripted_groups.lua")
    return path


def make_cohorts_mission(folder: Path) -> Path:
    test = TestMission()
    for kind, base in (("Scripted", "Kobuleti"), ("Control", "Senaki-Kolkhi")):
        position = test.airport(base)
        for name, offset in ((f"{kind} depot", 900), (f"{kind} hangar", 700)):
            building = test.mission.static_group(
                test.usa,
                name,
                Warehouse.Warehouse,
                test.point(position.x + offset, position.y),
            )
            building.units[0].name = name
        tanks: VehicleGroup = test.mission.vehicle_group(
            test.usa,
            f"{kind} tanks",
            Armor.M_1_Abrams,
            test.point(position.x + 1200, position.y),
            group_size=2,
        )
        fighters: FlyingGroup[Any] = test.mission.flight_group_inflight(
            test.usa, f"{kind} fighters", F_15C, position, 5000, 700
        )
        for template in (tanks, fighters):
            test.rename_units(template)
            template.late_activation = True
            if kind == "Scripted":
                test.by_script(test.usa, template)
    path = folder / "reckoning-test-2-moose-reserves.miz"
    test.save(path, "cohorts.lua")
    return path


def make_placement_mission(folder: Path) -> Path:
    test = TestMission()
    senaki, kobuleti = test.airport("Senaki-Kolkhi"), test.airport("Kobuleti")
    wood = test.point(senaki.x - 9000, senaki.y + 4000)
    _add_attack(test, "Hidden", wood)
    trucks = test.russia.vehicle_group[0]
    trucks.name = "Trucks in the wood"
    apron = test.mission.terrain.airports["Kobuleti"].parking_slots[0].position
    batumi = Point.from_latlng(LatLng(41.6458, 41.6417), test.mission.terrain)
    groups: list[tuple[str, Any, Point, int, bool]] = [
        (
            "Scripted trucks in the wood",
            Unarmed.Ural_375,
            test.point(wood.x + 150, wood.y),
            4,
            True,
        ),
        ("Truck in the city", Unarmed.Ural_375, batumi, 1, False),
        (
            "Scripted truck in the sea",
            Unarmed.Ural_375,
            test.point(kobuleti.x, kobuleti.y - 8300),
            1,
            True,
        ),
        (
            "Truck in the open",
            Unarmed.Ural_375,
            test.point(kobuleti.x + 300, kobuleti.y - 200),
            1,
            False,
        ),
        ("Truck on the runway", Unarmed.Ural_375, kobuleti, 1, False),
        ("Truck on the apron", Unarmed.Ural_375, apron, 1, False),
        (
            "Soldier in the wood",
            Infantry.Soldier_M4,
            test.point(wood.x + 40, wood.y),
            1,
            False,
        ),
    ]
    made: list[VehicleGroup] = [trucks]
    for name, kind, position, size, scripted in groups:
        group = test.mission.vehicle_group(
            test.russia, name, kind, position, group_size=size
        )
        made.append(group)
    starts, ids = {}, {}
    for group in made:
        test.rename_units(group)
        ids[group.name] = group.id
        for unit in group.units:
            starts[unit.name] = {"x": unit.position.x, "y": unit.position.y}
    for group, (*_, scripted) in zip(made[1:], groups):
        if scripted:
            at_start = "sea" not in group.name
            test.by_script(test.russia, group, at_start)
    path = folder / "reckoning-test-3-placement.miz"
    test.save(
        path,
        "placement.lua",
        before=f"{dumps(starts, 'STARTS')}\n{dumps(ids, 'EXPECTED_IDS')}",
        placement="All ground units",
    )
    return path


def make_pickups_mission(folder: Path) -> Path:
    test = TestMission()
    # Airfields are flat and open.
    places = [
        test.airport(name)
        for name in (
            "Senaki-Kolkhi",
            "Kutaisi",
            "Kobuleti",
            "Sukhumi-Babushara",
            "Gudauta",
        )
    ]
    for kind, position in zip(PICKUPS, places, strict=True):
        _add_pickup(test, kind, position)
    path = folder / "reckoning-test-4-pickups.miz"
    test.save(path, "pickups.lua", before=str(dumps(PICKUPS, "PICKUPS")))
    return path


def make_movement_mission(folder: Path) -> Path:
    test = TestMission()
    mission = test.mission
    landmap = load_landmap(Path("resources/theaters/caucasus/landmap.p"))
    theater = object.__new__(ConflictTheater)
    theater.landmap = landmap
    senaki, kobuleti = test.airport("Senaki-Kolkhi"), test.airport("Kobuleti")
    movers = []

    for number, name in enumerate(("Convoy", "Held convoy")):
        start = test.point(kobuleti.x + 300 + 150 * number, kobuleti.y - 200)
        convoy = mission.vehicle_group(
            test.usa, name, Unarmed.Ural_375, start, group_size=4
        )
        convoy.add_waypoint(senaki, PointAction.OnRoad, 40)
        if name == "Held convoy":
            convoy.points[0].tasks.append(Hold())
        movers.append(Mover.from_group(convoy, MoverKind.CONVOY, 2))

    # Around the cape at Pitsunda. Halfway along this line, the sea is 6 km away.
    start = test.point(-197383, 502323)
    goal = test.point(-182710, 483998)
    paths = sea_paths(theater)
    assert paths is not None and not paths.is_open(start, goal)
    direct, planned = [start, goal], around_land(theater, [start, goal])
    assert len(planned) > 2
    for name, route in (("Lost freighter", direct), ("Freighter", planned)):
        ship = mission.ship_group(
            test.usa,
            name,
            Dry_cargo_ship_1,
            start.point_from_heading(270, 1500 if name == "Freighter" else 0),
        )
        for point in route[1:]:
            ship.add_waypoint(point, 28)
        movers.append(Mover.from_group(ship, MoverKind.CARGO_SHIP, 2))

    station = test.point(kobuleti.x + 5000, kobuleti.y - 40000)
    corners = patrol_box(theater, station, 0)
    assert corners is not None
    fleet = mission.ship_group(test.usa, "Fleet", PERRY, station, group_size=3)
    for corner in corners * 2:
        fleet.add_waypoint(corner, 28)
    movers.append(Mover.from_group(fleet, MoverKind.FLEET, 2))

    formations = []
    kinds: list[tuple[str, CombatGroupRole, Any, int]] = [
        ("Tanks 1", CombatGroupRole.TANK, Armor.M_1_Abrams, 4),
        ("Tanks 2", CombatGroupRole.TANK, Armor.M_1_Abrams, 5),
        ("Tanks 3", CombatGroupRole.TANK, Armor.M_1_Abrams, 3),
        ("Fighting vehicles", CombatGroupRole.IFV, Armor.M_2_Bradley, 5),
        ("Scouts", CombatGroupRole.RECON, Armor.M1043_HMMWV_Armament, 3),
        ("Soldiers", CombatGroupRole.INFANTRY, Infantry.Soldier_M4, 8),
    ]
    for number, (name, role, kind, size) in enumerate(kinds):
        # Open fields with a lake in the way of some, which the campaign's map of the
        # sea doesn't have.
        position = test.point(senaki.x - 9000, senaki.y + 4000 + 700 * number)
        group = mission.vehicle_group(test.usa, name, kind, position, group_size=size)
        formation = arrange(group, role, Heading.from_degrees(0), theater)
        group.add_waypoint(position.point_from_heading(0, 1500), formation.movement, 15)
        formations.append(name)

    names = [m.group_name for m in movers] + formations
    data = {m.group_name: m.as_lua() for m in movers}
    path = folder / "reckoning-test-5-movement.miz"
    test.save(
        path,
        "movement.lua",
        before="\n".join(
            [
                lua_table(data, "dcsRetribution.Reckoning.movers"),
                lua_table(names, "WATCHED"),
                lua_table(formations, "FORMATIONS"),
                "dcsRetribution.Reckoning.front_groups = FORMATIONS",
                f"FLEET_HEADING = {station.heading_between_point(corners[0])}",
            ]
        ),
    )
    return path


def make_recon_mission(folder: Path) -> Path:
    test = TestMission()
    mission = test.mission
    senaki, batumi = test.airport("Senaki-Kolkhi"), test.airport("Batumi")
    sukhumi = test.airport("Sukhumi-Babushara")
    # Open fields, as seen in the other missions, and airfields.
    places = {
        "depot": test.point(senaki.x + 9000, senaki.y),
        "wayside": test.point(senaki.x - 9000, senaki.y + 4000),
        "camp": test.airport("Gudauta"),
        "column": sukhumi,
        "hidden": test.airport("Sochi-Adler"),
        "visible": test.point(batumi.x + 300, batumi.y + 300),
    }
    sites = {}
    for name, position in places.items():
        trucks = mission.vehicle_group(
            test.russia,
            name.capitalize(),
            Unarmed.Ural_375,
            position,
            group_size=1 if name == "visible" else 4,
        )
        test.rename_units(trucks)
        sites[name] = {
            "name": name.capitalize(),
            "side": 1,
            "kind": "ground forces",
            "groups": [trucks.name],
            "statics": [],
            "x": position.x,
            "y": position.y,
        }

    target = places["depot"]
    run_in = target.point_from_heading(180, 45000)
    flights: dict[str, Any] = {}
    for name in ("Photo flight", "Camera"):
        start = run_in.point_from_heading(270, 0 if name == "Photo flight" else 4000)
        jets = mission.flight_group_inflight(
            test.usa, name, F_14B, start, 5000, 750, Reconnaissance, group_size=1
        )
        test.rename_units(jets)
        jets.units[0].load_pylon(
            F_14B.Pylon6.Tactical_Airborne_Reconnaissance_Pod_System
        )
        photo = jets.add_waypoint(target, 5000, 750)
        photo.name = "PHOTO"
        jets.add_waypoint(target.point_from_heading(20, 15000), 4000, 750)
        jets.land_at(mission.terrain.airports["Senaki-Kolkhi"])
        flights[name] = {
            "side": 2,
            "task": "Recon",
            "players": name == "Camera",
            "recon": {"range": 9260, "points": [{"x": target.x, "y": target.y}]},
        }
        if name == "Camera":
            jets.set_client()

    drone = mission.flight_group_inflight(
        test.usa,
        "Drone",
        MQ_9_Reaper,
        places["camp"].point_from_heading(200, 12000),
        4000,
        300,
        AFAC,
    )
    drone.add_waypoint(places["camp"], 4000, 300)
    drone.add_waypoint(places["camp"].point_from_heading(20, 20000), 4000, 300)
    attackers = mission.flight_group_inflight(
        test.usa,
        "Attackers",
        A_10A,
        places["column"].point_from_heading(150, 20000),
        1500,
        500,
        GroundAttack,
    )
    attackers.points[0].tasks.append(OptROE(OptROE.Values.WeaponHold))
    attackers.add_waypoint(places["column"], 1000, 450)
    attackers.add_waypoint(places["column"].point_from_heading(150, 30000), 1500, 500)
    flights["Drone"] = {"side": 2, "task": "BAI", "players": False, "drone": True}
    flights["Attackers"] = {"side": 2, "task": "BAI", "players": False}

    path = folder / "reckoning-test-6-recon.miz"
    test.save(
        path,
        "recon.lua",
        before="\n".join(
            [
                lua_table(flights, "dcsRetribution.Reckoning.flights"),
                lua_table(sites, "dcsRetribution.Reckoning.sites"),
                "dcsRetribution.Reckoning.intel = { [1] = {}, [2] = {} }",
            ]
        ),
    )
    return path


def _add_alert_jets(
    test: TestMission, country: Country, name: str, kind: Any, base: str, towards: Point
) -> list[str]:
    """Parks two armed fighters, in the way the campaign does."""
    airport = test.mission.terrain.airports[base]
    names = []
    for number in (1, 2):
        jet = test.mission.flight_group_from_airport(
            country, f"{name} {number}", kind, airport, CAP
        )
        jet.uncontrolled = True
        for pylon in (kind.Pylon3, kind.Pylon5):
            missile = (
                pylon.AIM_120C_AMRAAM___Active_Radar_AAM
                if kind is F_15C
                else pylon.R_27R__AA_10_Alamo_A____Semi_Act_Rdr
            )
            jet.load_pylon(missile)
        heading = airport.position.heading_between_point(towards)
        jet.add_waypoint(airport.position.point_from_heading(heading, 15000), 3000, 700)
        test.rename_units(jet)
        names.append(jet.name)
    return names


def _add_raid(
    test: TestMission, country: Country, name: str, kind: Any, start: Point, end: Point
) -> str:
    """Aircraft that don't shoot and can't be shot down, to and fro between two points."""
    raid = test.mission.flight_group_inflight(
        country, name, kind, start, 6000, 750, CAP, group_size=2
    )
    raid.points[0].tasks.clear()
    raid.points[0].tasks.append(SetImmortalCommand(True))
    raid.points[0].tasks.append(OptROE(OptROE.Values.WeaponHold))
    for number in range(10):
        raid.add_waypoint(start if number % 2 else end, 6000, 750)
    test.rename_units(raid)
    return name


def make_air_defence_mission(folder: Path) -> Path:
    test = TestMission()
    mission = test.mission
    airports = mission.terrain.airports
    for name in ("Gudauta", "Sukhumi-Babushara", "Sochi-Adler", "Maykop-Khanskaya"):
        airports[name].set_red()
    gudauta, kutaisi = test.airport("Gudauta"), test.airport("Kutaisi")
    sochi = test.airport("Sochi-Adler")

    def site(name: str, position: Point) -> None:
        group = mission.vehicle_group(
            test.russia, name, AirDefence.Kub_1S91_str, position
        )
        for number in (1, 2):
            launcher = mission.vehicle(
                f"{name} launcher {number}", AirDefence.Kub_2P25_ln
            )
            launcher.position = position.point_from_heading(180 * number, 60)
            group.add_unit(launcher)
        test.rename_units(group)

    site("Missile site", sochi.point_from_heading(135, 1500))
    # Far from everything that flies here.
    site("Control site", test.airport("Maykop-Khanskaya").point_from_heading(90, 1500))
    for country, name, position in (
        (test.russia, "Red radar", gudauta.point_from_heading(60, 2000)),
        (test.usa, "Blue radar", kutaisi.point_from_heading(90, 2500)),
    ):
        mission.vehicle_group(country, name, AirDefence.x_1L13_EWR, position)

    aircraft = ["Observer", "Eagle", "Magic", "Target"]
    aircraft += _add_alert_jets(
        test, test.russia, "Red alert", MiG_29A, "Gudauta", kutaisi
    )
    aircraft += _add_alert_jets(test, test.usa, "Blue alert", F_15C, "Kutaisi", gudauta)
    # Over the sea, and out of reach of the missile site.
    aircraft.append(
        _add_raid(
            test,
            test.usa,
            "Blue raid",
            F_15C,
            gudauta.point_from_heading(190, 140000),
            gudauta.point_from_heading(170, 60000),
        )
    )
    aircraft.append(
        _add_raid(
            test,
            test.russia,
            "Red raid",
            MiG_29A,
            kutaisi.point_from_heading(20, 140000),
            kutaisi.point_from_heading(20, 60000),
        )
    )
    # A lone aircraft comes in to the missile site from the sea.
    target = mission.flight_group_inflight(
        test.usa,
        "Target",
        A_10A,
        sochi.point_from_heading(240, 90000),
        5000,
        600,
        GroundAttack,
    )
    target.points[0].tasks.append(SetImmortalCommand(True))
    target.points[0].tasks.append(OptROE(OptROE.Values.WeaponHold))
    target.add_waypoint(sochi.point_from_heading(240, 8000), 5000, 600)
    target.add_waypoint(sochi.point_from_heading(240, 90000), 5000, 600)

    batumi = test.airport("Batumi")
    awacs = mission.flight_group_inflight(
        test.usa, "Magic", E_3A, batumi.point_from_heading(100, 40000), 9000, 700, AWACS
    )
    awacs.points[0].tasks.append(AWACSTaskAction())
    awacs.points[0].tasks.append(
        OrbitAction(9000, 700, OrbitAction.OrbitPattern.Circle)
    )
    awacs.set_frequency(255)
    test.rename_units(awacs)
    eagle = mission.flight_group_inflight(
        test.usa, "Eagle", F_15C, kutaisi.point_from_heading(200, 20000), 5000, 700, CAP
    )
    eagle.add_waypoint(kutaisi, 5000, 700)
    eagle.set_client()

    bases = {
        name: {
            "name": name,
            "airbase": name,
            "kind": "airfield",
            "side": side,
            "x": test.airport(name).x,
            "y": test.airport(name).y,
        }
        for name, side in (("Kutaisi", 2), ("Gudauta", 1))
    }
    alert, pools = [], {}
    for side, name, kind, base in (
        (2, "Blue alert", F_15C, "Kutaisi"),
        (1, "Red alert", MiG_29A, "Gudauta"),
    ):
        pool = f"aircraft/{base}"
        pools[pool] = {"side": side, "kind": "aircraft", "type": kind.id, "count": 2}
        for number in (1, 2):
            alert.append(
                {
                    "group": f"{name} {number}",
                    "side": side,
                    "base": base,
                    "pool": pool,
                    "type": kind.id,
                }
            )

    def radar(name: str) -> dict[str, Any]:
        return {"group": name, "range": 0, "sees": 250000, "power": [], "comms": []}

    network = {
        1: {
            "sites": [
                {
                    **radar("Missile site"),
                    "range": 25000,
                    "sees": 70000,
                    "early_warning": False,
                }
            ],
            "radars": [radar("Red radar")],
            "command": [],
        },
        2: {"sites": [], "radars": [radar("Blue radar")], "command": []},
        "engine": AirDefenceEngine.MOOSE.name.lower(),
    }
    controller = {
        "group": "Magic",
        "side": 2,
        "callsign": "Magic11",
        "frequency": 255,
        "modulation": 0,
    }
    path = folder / "reckoning-test-7-air-defence.miz"
    test.save(
        path,
        "airdefence.lua",
        before="\n".join(
            [
                lua_table(bases, "dcsRetribution.Reckoning.bases"),
                lua_table(alert, "dcsRetribution.Reckoning.alert"),
                lua_table(pools, "dcsRetribution.Reckoning.pools"),
                lua_table(network, "dcsRetribution.Reckoning.air_defence"),
                lua_table([controller], "dcsRetribution.Reckoning.awacs"),
                "dcsRetribution.Reckoning.flights = {}",
                lua_table({name: True for name in aircraft}, "AIRCRAFT"),
            ]
        ),
        options={
            "airDefence": AirDefenceEngine.MOOSE.value,
            "redGci": True,
            "blueAlert": True,
            "blueAwacs": True,
        },
    )
    return path


def make_logistics_mission(folder: Path) -> Path:
    test = TestMission()
    mission = test.mission
    airports = mission.terrain.airports
    for name in ("Gudauta", "Sochi-Adler"):
        airports[name].set_red()
    kutaisi, senaki = test.airport("Kutaisi"), test.airport("Senaki-Kolkhi")
    airports["Kutaisi"].unlimited_fuel = False
    airports["Kutaisi"].jet_init = 200

    # Two missile sites with an aircraft coming in to each. One has no missiles.
    for site, base in (("Empty site", "Gudauta"), ("Supplied site", "Sochi-Adler")):
        position = test.airport(base).point_from_heading(135, 1500)
        group = mission.vehicle_group(
            test.russia, site, AirDefence.Kub_1S91_str, position
        )
        for number in (1, 2):
            launcher = mission.vehicle(
                f"{site} launcher {number}", AirDefence.Kub_2P25_ln
            )
            launcher.position = position.point_from_heading(180 * number, 60)
            group.add_unit(launcher)
        test.rename_units(group)
        target = mission.flight_group_inflight(
            test.usa,
            f"{site} target",
            A_10A,
            position.point_from_heading(225, 40000),
            5000,
            600,
            GroundAttack,
        )
        target.points[0].tasks.append(SetImmortalCommand(True))
        target.points[0].tasks.append(OptROE(OptROE.Values.WeaponHold))
        for number in range(12):
            target.add_waypoint(
                position.point_from_heading(225, 40000 if number % 2 else 5000),
                5000,
                600,
            )
        test.rename_units(target)

    # One flight takes off, flies a circuit and lands. Another drops its bombs.
    circuit = mission.flight_group_from_airport(
        test.usa, "Circuit", F_15C, airports["Kutaisi"], CAP
    )
    circuit.add_waypoint(kutaisi.point_from_heading(90, 25000), 2500, 650)
    circuit.add_waypoint(kutaisi.point_from_heading(130, 25000), 2500, 650)
    circuit.land_at(airports["Kutaisi"])
    test.rename_units(circuit)
    _add_attack(test, "Bombers", senaki.point_from_heading(200, 12000))

    for name, kind in (("Player Huey", UH_1H), ("Player Hip", Mi_8MT)):
        client = mission.flight_group_from_airport(
            test.usa, name, kind, airports["Kutaisi"], Transport
        )
        client.set_client()

    bases = {
        name: {
            "name": name,
            "airbase": name,
            "kind": "airfield",
            "side": side,
            "x": test.airport(name).x,
            "y": test.airport(name).y,
        }
        for name, side in (
            ("Kutaisi", 2),
            ("Senaki-Kolkhi", 2),
            ("Gudauta", 1),
            ("Sochi-Adler", 1),
        )
    }
    sites = {
        site: {
            "name": site,
            "side": 1,
            "kind": "air defenses",
            "base": base,
            "groups": [site],
            "statics": [],
            "x": test.airport(base).x,
            "y": test.airport(base).y,
        }
        for site, base in (("Empty site", "Gudauta"), ("Supplied site", "Sochi-Adler"))
    }
    supply = {
        "level": "full",
        "bases": {
            "Kutaisi": {"fuel": 200, "munitions": 100, "weapons": 20},
            "Senaki-Kolkhi": {"fuel": 0, "munitions": 0, "weapons": 0},
            "Gudauta": {"fuel": 50, "munitions": 0, "weapons": 0},
            "Sochi-Adler": {"fuel": 50, "munitions": 50, "weapons": 0},
        },
        "silent": [{"group": "Empty site", "base": "Gudauta"}],
    }
    path = folder / "reckoning-test-8-logistics.miz"
    test.save(
        path,
        "logistics.lua",
        before="\n".join(
            [
                lua_table(bases, "dcsRetribution.Reckoning.bases"),
                lua_table(sites, "dcsRetribution.Reckoning.sites"),
                lua_table(supply, "dcsRetribution.Reckoning.supply"),
                "dcsRetribution.Reckoning.flights = {}",
            ]
        ),
    )
    return path


def make_airfields_mission(folder: Path) -> Path:
    test = TestMission()
    mission = test.mission
    airport = mission.terrain.airports["Kutaisi"]
    kutaisi = test.airport("Kutaisi")
    # From the west, so that the carrier has the open sea in front of it.
    mission.weather.wind_at_ground = Wind(90, 5)

    # An AI flight that the tower must leave alone.
    circuit = mission.flight_group_from_airport(
        test.usa, "Circuit", F_15C, airport, CAP
    )
    circuit.add_waypoint(kutaisi.point_from_heading(90, 25000), 2500, 650)
    circuit.add_waypoint(kutaisi.point_from_heading(130, 25000), 2500, 650)
    circuit.land_at(airport)
    test.rename_units(circuit)

    start = test.point(-330000, 600000)
    finish = start.point_from_heading(270, 70000)
    speed = 25 / 1.94384
    carrier = mission.ship_group(test.usa, "Carrier", CVN_71, start)
    escort = mission.ship("Escort", PERRY)
    escort.position = start.point_from_heading(200, 2500)
    carrier.add_unit(escort)
    test.rename_units(carrier)
    carrier.add_waypoint(finish, speed * 3.6)
    carrier.points[0].speed = speed
    carrier.points[0].tasks.append(
        ActivateBeaconCommand(74, "X", "TRO", True, carrier.units[0].id, aa=False)
    )

    # It comes back to the carrier after half an hour.
    hornet = mission.flight_group_inflight(
        test.usa,
        "Hornet",
        FA_18C_hornet,
        start.point_from_heading(0, 60000),
        3000,
        700,
        CAP,
    )
    hornet.late_activation = True
    hornet.add_waypoint(start.point_from_heading(0, 40000), 3000, 650)
    landing = hornet.add_waypoint(start, 0, 300)
    landing.type, landing.action = "Land", PointAction.Landing
    setattr(landing, "helipad_id", carrier.units[0].id)
    setattr(landing, "link_unit", carrier.units[0].id)
    test.rename_units(hornet)

    for name, kind in (("Player Eagle", F_15C), ("Player Hawg", A_10A)):
        mission.flight_group_from_airport(test.usa, name, kind, airport).set_client()
    mission.flight_group_from_unit(
        test.usa, "Player Hornet", FA_18C_hornet, carrier
    ).set_client()

    fields = [
        {
            "base": "Kutaisi",
            "name": "Kutaisi",
            "airbase": "Kutaisi",
            "side": 2,
            "x": kutaisi.x,
            "y": kutaisi.y,
            "atis": {"frequency": 119.5, "modulation": 0},
            "tower": {"frequency": 263.0, "modulation": 0},
            "tacan": 44,
            "ils": [{"frequency": 109.75, "runway": "08"}],
        }
    ]
    carriers = [
        {
            "name": "CVN-71",
            "base": "CVN-71",
            "side": 2,
            "group": "Carrier",
            "unit": "Carrier-1",
            "frequency": 305.0,
            "modulation": 0,
            "tacan": "74X TRO",
            "start": {"x": start.x, "y": start.y},
            "finish": {"x": finish.x, "y": finish.y},
            "course": 270,
            "speed": speed,
            "windows": [],
        }
    ]
    path = folder / "reckoning-test-9-airfields.miz"
    test.save(
        path,
        "airfields.lua",
        before="\n".join(
            [
                lua_table(fields, "dcsRetribution.Reckoning.airfields"),
                lua_table(carriers, "dcsRetribution.Reckoning.carriers"),
            ]
        ),
        options={"airfieldControl": "Tower (taxi, take-off and landing clearance)"},
    )
    return path


def make_missions_mission(folder: Path) -> Path:
    test = TestMission()
    mission = test.mission
    kutaisi, senaki = test.airport("Kutaisi"), test.airport("Senaki-Kolkhi")
    sukhumi, gudauta = test.airport("Sukhumi-Babushara"), test.airport("Gudauta")
    kobuleti = test.airport("Kobuleti")
    flights: dict[str, Any] = {}

    def add_flight(
        name: str, task: str, place: Point, radius: float, helicopter: bool = False
    ) -> None:
        flights[name] = {
            "side": 2,
            "task": task,
            "players": name.startswith("Player"),
            "helicopter": helicopter,
            "mission": {
                "id": name,
                "name": "the target",
                "x": place.x,
                "y": place.y,
                "radius": radius,
            },
        }

    # The same places in open fields as in the recon mission.
    fields = {
        "Medevac": test.point(senaki.x + 9000, senaki.y),
        "Teams": test.point(senaki.x - 9000, senaki.y + 4000),
    }
    for name, place in fields.items():
        helicopter = mission.flight_group_inflight(
            test.usa,
            name,
            UH_1H,
            place.point_from_heading(100, 8000),
            200,
            180,
            Transport,
        )
        landing = helicopter.add_waypoint(place, 100, 180)
        landing.tasks.append(Land(place, duration=90, combat_landing=False))
        helicopter.add_waypoint(place.point_from_heading(100, 5000), 200, 180)
        for item in [*helicopter.units, *helicopter.points]:
            item.alt_type = "RADIO"
        helicopter.land_at(mission.terrain.airports["Kutaisi"])
        test.rename_units(helicopter)
        task = "Medevac" if name == "Medevac" else "Special Forces"
        add_flight(name, task, place, 1000, helicopter=True)

    engineers = mission.flight_group_inflight(
        test.usa,
        "Engineers",
        C_130,
        senaki.point_from_heading(90, 30000),
        1500,
        450,
        Transport,
    )
    drop = engineers.add_waypoint(senaki, 300, 400)
    drop.alt_type = "RADIO"
    engineers.add_waypoint(senaki.point_from_heading(270, 20000), 1500, 450)
    test.rename_units(engineers)
    add_flight("Engineers", "Runway Repair", senaki, 4000)

    # Targets for a forward air controller, and a radar for an aircraft that listens.
    sites: dict[str, dict[str, Any]] = {}
    for name, kind, place in (
        ("trucks", Unarmed.Ural_375, sukhumi),
        ("radar", AirDefence.x_1L13_EWR, gudauta),
        ("shore", Unarmed.Ural_375, kobuleti.point_from_heading(45, 2500)),
    ):
        group = mission.vehicle_group(
            test.russia,
            name.capitalize(),
            kind,
            place,
            group_size=1 if name == "radar" else 4,
        )
        test.rename_units(group)
        sites[name] = {
            "name": name.capitalize(),
            "side": 1,
            "kind": "ground forces",
            "groups": [group.name],
            "statics": [],
            "x": place.x,
            "y": place.y,
        }
    for name, task, aircraft, place, distance, altitude in (
        ("Controller", "FAC(A)", A_10A, sukhumi, 5000, 2000),
        ("Listener", "ELINT", MQ_9_Reaper, gudauta, 60000, 6000),
    ):
        jet = mission.flight_group_inflight(
            test.usa,
            name,
            aircraft,
            place.point_from_heading(150, distance),
            altitude,
            300 if aircraft is MQ_9_Reaper else 450,
            Reconnaissance if aircraft is MQ_9_Reaper else AFAC,
        )
        jet.points[0].tasks.clear()
        jet.points[0].tasks.append(SetImmortalCommand(True))
        jet.points[0].tasks.append(OptROE(OptROE.Values.WeaponHold))
        jet.points[0].tasks.append(OrbitAction(altitude, 400))
        jet.add_waypoint(place.point_from_heading(150, distance + 20000), altitude)
        test.rename_units(jet)
        add_flight(name, task, place, 1000)
        flights[name]["package_frequency"] = 251.0

    destroyer = mission.ship_group(
        test.usa,
        "Destroyer",
        USS_Arleigh_Burke_IIa,
        kobuleti.point_from_heading(270, 14000),
    )
    test.rename_units(destroyer)
    shore = sites["shore"]
    add_flight("Gunnery", "Gunnery", test.point(shore["x"], shore["y"]), 100)

    # For players.
    raid = _add_raid(
        test,
        test.russia,
        "Raid",
        MiG_29A,
        sukhumi.point_from_heading(300, 90000),
        kutaisi.point_from_heading(300, 60000),
    )
    assert raid == "Raid"
    for name, task, player, place, radius in (
        ("Player Huey", "Medevac", UH_1H, fields["Medevac"], 1000),
        ("Player Eagle", "Intercept", F_15C, kutaisi, 1000),
        ("Player Hawg", "FAC(A)", A_10A, sukhumi, 1000),
        ("Player Hercules", "Runway Repair", C_130J_30, senaki, 4000),
        ("Player Hornet", "Killbox", FA_18C_hornet, sukhumi, 9000),
    ):
        mission.flight_group_from_airport(
            test.usa, name, player, mission.terrain.airports["Kutaisi"]
        ).set_client()
        add_flight(name, task, place, radius, helicopter=player is UH_1H)

    bases = {
        name: {
            "name": name,
            "airbase": name,
            "kind": "airfield",
            "side": 2,
            "x": test.airport(name).x,
            "y": test.airport(name).y,
        }
        for name in ("Kutaisi", "Senaki-Kolkhi", "Kobuleti")
    }
    path = folder / "reckoning-test-10-missions.miz"
    test.save(
        path,
        "missions.lua",
        before="\n".join(
            [
                lua_table(flights, "dcsRetribution.Reckoning.flights"),
                lua_table(sites, "dcsRetribution.Reckoning.sites"),
                lua_table(bases, "dcsRetribution.Reckoning.bases"),
                "dcsRetribution.Reckoning.intel = { [1] = {}, [2] = {} }",
            ]
        ),
    )
    return path


def make_performance_mission(folder: Path) -> Path:
    test = TestMission()
    mission = test.mission
    sleepers: list[dict[str, Any]] = []

    def put(
        name: str, kind: Any, position: Point, size: int, guns: bool = False
    ) -> VehicleGroup:
        group = mission.vehicle_group(
            test.russia, name, kind, position, group_size=size
        )
        test.rename_units(group)
        sleepers.append({"group": name, "guns": guns})
        return group

    def immortal(group: MovingGroup[Any], roe: int | None) -> None:
        group.points[0].tasks.append(SetImmortalCommand(True))
        if roe is not None:
            group.points[0].tasks.append(OptROE(roe))

    # Everything is more than 25 NM from everything else. First a lot of tanks that
    # nobody comes near.
    plain = test.airport("Maykop-Khanskaya").point_from_heading(0, 4000)
    for number in range(60):
        place = test.point(
            plain.x + 600 * (number // 10), plain.y + 600 * (number % 10 - 5)
        )
        put(f"Tanks {number + 1}", Armor.T_90, place, 6)

    guns = test.airport("Krasnodar-Center").point_from_heading(0, 10000)
    put("Guns", AirDefence.ZU_23_Emplacement, guns, 4, guns=True)
    visitor = mission.flight_group_inflight(
        test.usa,
        "Visitor",
        A_10A,
        guns.point_from_heading(0, 90000),
        1200,
        550,
        GroundAttack,
        group_size=1,
    )
    immortal(visitor, OptROE.Values.WeaponHold)
    visitor.add_waypoint(guns, 1000, 550)
    visitor.add_waypoint(guns.point_from_heading(0, 90000), 1200, 550)

    fields = test.airport("Mineralnye Vody").point_from_heading(0, 15000)
    put("Ambushed", Armor.T_90, fields, 3)
    raiders = mission.vehicle_group(
        test.usa,
        "Raiders",
        Armor.M_1_Abrams,
        fields.point_from_heading(20, 18500),
        group_size=3,
    )
    test.rename_units(raiders)
    immortal(raiders, OptROE.Values.WeaponHold)
    raiders.add_waypoint(
        fields.point_from_heading(20, 1200), PointAction.OffRoad, speed=50
    )

    put("Bombed", Armor.T_90, test.airport("Nalchik").point_from_heading(20, 5000), 3)

    shelled = test.airport("Beslan").point_from_heading(20, 5000)
    put("Shelled", Armor.T_90, shelled, 6)
    rockets = mission.vehicle_group(
        test.usa,
        "Rockets",
        Artillery.MLRS,
        shelled.point_from_heading(0, 24000),
        group_size=3,
    )
    test.rename_units(rockets)
    rockets.points[0].tasks.append(FireAtPoint(shelled, 36))

    def bombers(name: str, target: Point, heading: int, task: Task) -> None:
        group = mission.flight_group_inflight(
            test.usa,
            name,
            A_10A,
            target.point_from_heading(heading, 80000),
            2500,
            550,
            GroundAttack,
            group_size=2,
        )
        for unit in group.units:
            for pylon in (3, 4, 8, 9):
                stations = getattr(A_10A, f"Pylon{pylon}")
                unit.load_pylon(stations.Mk_82___500lb_GP_Bomb_LD)
        ingress = group.add_waypoint(
            target.point_from_heading(heading, 60000), 2500, 550
        )
        ingress.tasks.append(OptROE(OptROE.Values.OpenFire))
        ingress.tasks.append(task)
        group.add_waypoint(target, 2500, 550)
        group.add_waypoint(target.point_from_heading(heading, 90000), 3000, 550)

    # All three get their orders 60 km away, before anybody would wake up. The campaign
    # only orders attacks on groups that never sleep.
    place = test.airport("Mozdok").point_from_heading(0, 12000)
    trucks = put("Target trucks", Unarmed.Ural_375, place, 4)
    bombers("Attackers", place, 0, AttackGroup(trucks.id))

    place = test.airport("Senaki-Kolkhi").point_from_heading(270, 4000)
    awake = mission.vehicle_group(
        test.russia, "Planned target", Unarmed.Ural_375, place, group_size=4
    )
    test.rename_units(awake)
    bombers("Attackers of planned target", place, 270, AttackGroup(awake.id))

    # Like armed reconnaissance in the campaign, which may find groups that slept.
    place = test.airport("Gudauta").point_from_heading(0, 3000)
    put("Found trucks", Unarmed.Ural_375, place, 4)
    search = EngageTargetsInZone(place, 18000, [Targets.All.GroundUnits])
    bombers("Searchers", place, 225, ControlledTask(search))

    coast = test.airport("Anapa-Vityazevo").point_from_heading(0, 3000)
    site = mission.vehicle_group(
        test.russia, "Radar site", AirDefence.Kub_1S91_str, coast
    )
    launcher = mission.vehicle("Launcher", AirDefence.Kub_2P25_ln)
    launcher.position = coast.point_from_heading(90, 60)
    site.add_unit(launcher)
    test.rename_units(site)
    weasels = mission.flight_group_inflight(
        test.usa,
        "Weasels",
        FA_18C_hornet,
        coast.point_from_heading(225, 150000),
        9000,
        850,
        SEAD,
        group_size=2,
    )
    for unit in weasels.units:
        for number in (2, 3, 7, 8):
            stations = getattr(FA_18C_hornet, f"Pylon{number}")
            unit.load_pylon(stations.AGM_88C_HARM___High_Speed_Anti_Radiation_Missile_)
    immortal(weasels, None)
    fire = weasels.add_waypoint(coast.point_from_heading(225, 130000), 9000, 850)
    fire.tasks.append(OptROE(OptROE.Values.OpenFire))
    fire.tasks.append(AttackGroup(site.id))
    weasels.add_waypoint(coast.point_from_heading(225, 150000), 9000, 850)

    path = folder / "reckoning-test-11-performance.miz"
    test.save(
        path,
        "performance.lua",
        before="\n".join(
            [
                lua_table(sleepers, "dcsRetribution.Reckoning.sleepers"),
                f"SLEEPERS = {len(sleepers)}",
            ]
        ),
        options={
            "sleepers": "Wake up 25 NM from aircraft and 10 NM from helicopters",
            "profiler": True,
        },
    )
    return path


def main(folder: Path = OUTPUT) -> None:
    for make in (
        make_scripted_groups_mission,
        make_cohorts_mission,
        make_placement_mission,
        make_pickups_mission,
        make_movement_mission,
        make_recon_mission,
        make_air_defence_mission,
        make_logistics_mission,
        make_airfields_mission,
        make_missions_mission,
        make_performance_mission,
    ):
        print(make(folder))


if __name__ == "__main__":
    main(*(Path(a) for a in sys.argv[1:2]))
