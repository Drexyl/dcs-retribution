from types import SimpleNamespace
from typing import Any

from dcs import Mission
from dcs.mapping import Point
from dcs.ships import PERRY
from dcs.terrain import Caucasus
from shapely.geometry import MultiPolygon, box

from game.missiongenerator.tgogenerator import (
    GenericCarrierGenerator,
    GroundObjectGenerator,
)
from game.theater import ConflictTheater
from game.theater.landmap import Landmap


def _generator(ground_object: Any) -> GroundObjectGenerator:
    return GroundObjectGenerator(
        ground_object, None, None, None, None  # type: ignore[arg-type]
    )


def test_sail_to_destination_adds_waypoint_and_speed() -> None:
    rotated: list[Any] = []
    ground_object = SimpleNamespace(rotate=lambda h: rotated.append(h))
    gen = _generator(ground_object)

    waypoints: list[tuple[Point, float]] = []
    start = SimpleNamespace(position=Point(0, 0, None), speed=0.0)  # type: ignore[arg-type]
    group = SimpleNamespace(
        points=[start],
        add_waypoint=lambda p, kph: waypoints.append((p, kph)),
    )
    destination = Point(10000, 0, None)  # type: ignore[arg-type]

    heading = gen.sail_to_destination(destination, group)  # type: ignore[arg-type]

    assert len(waypoints) == 1
    wp_point, wp_kph = waypoints[0]
    assert wp_point.x == 10000 and wp_point.y == 0
    assert wp_kph > 0
    assert start.speed > 0
    assert rotated == [heading]


def _fleet_at(x: float, y: float, land: Any, **settings: Any) -> tuple[Any, Any]:
    mission = Mission(Caucasus())
    group = mission.ship_group(
        mission.country("USA"), "Fleet", PERRY, Point(x, y, mission.terrain)
    )
    theater = object.__new__(ConflictTheater)
    theater.landmap = Landmap(
        inclusion_zones=MultiPolygon([land]),
        exclusion_zones=MultiPolygon(),
        sea_zones=MultiPolygon([box(-300_000, -300_000, 300_000, 300_000)]),
    )
    game = SimpleNamespace(
        theater=theater,
        conditions=SimpleNamespace(
            weather=SimpleNamespace(
                wind=SimpleNamespace(at_0m=SimpleNamespace(**settings))
            )
        ),
    )
    ground_object = SimpleNamespace(rotate=lambda heading: None)
    generator = GroundObjectGenerator(
        ground_object, None, game, mission, None  # type: ignore[arg-type]
    )
    return generator, group


def test_patrol_is_a_long_closed_route_in_the_water() -> None:
    generator, group = _fleet_at(0, 0, box(4000, -9000, 9000, 9000))
    generator.patrol(group)
    corners = {(round(p.position.x), round(p.position.y)) for p in group.points[1:]}
    assert len(corners) == 4
    assert max(x for x, _ in corners) < 2500
    length = sum(
        a.position.distance_to_point(b.position)
        for a, b in zip(group.points, group.points[1:])
    )
    assert length / group.points[1].speed > 4 * 60 * 60


def test_no_patrol_without_room() -> None:
    generator, group = _fleet_at(0, 0, box(500, -100_000, 250_000, 100_000))
    group.points[0].position.x = 300
    generator.patrol(group)
    assert len(group.points) == 1 or all(p.position.x < 0 for p in group.points[1:])


def test_carrier_does_not_sail_across_an_island() -> None:
    # The end of the longest course is open water, but there is an island on the way.
    generator, group = _fleet_at(
        0, 0, box(50_000, -5000, 55_000, 5000), direction=180, speed=5
    )
    heading = GenericCarrierGenerator.steam_into_wind(generator, group)
    assert heading is not None and heading.degrees == 0
    assert group.points[-1].position.x < 50_000
    assert group.points[-1].speed > 0


def test_carrier_can_steer_in_a_storm() -> None:
    generator, group = _fleet_at(
        0, 0, box(200_000, -5000, 205_000, 5000), direction=180, speed=30
    )
    GenericCarrierGenerator.steam_into_wind(generator, group)
    assert group.points[-1].speed > 2
