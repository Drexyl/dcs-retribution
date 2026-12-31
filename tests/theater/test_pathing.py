"""Ways around land and water, on made-up maps and on every real one."""

from __future__ import annotations

import itertools
import random
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import shapely as shp
from dcs.mapping import Point
from dcs.terrain.caucasus import Caucasus
from shapely.geometry import LineString, MultiPolygon, Polygon, box

from game.theater.landmap import Landmap, load_landmap
from game.theater.pathing import Pathfinder, around_land, patrol_box, sea_paths

TERRAIN = Caucasus()
LANDMAPS = sorted(Path("resources/theaters").glob("*/landmap.p"))


def at(x: float, y: float) -> Point:
    return Point(x, y, TERRAIN)


def theater(landmap: Any) -> Any:
    return SimpleNamespace(landmap=landmap)


def sea_with(*islands: Polygon, size: float = 200_000) -> Any:
    return theater(
        Landmap(
            inclusion_zones=MultiPolygon(islands),
            exclusion_zones=MultiPolygon(),
            sea_zones=MultiPolygon([box(-size, -size, size, size)]),
        )
    )


def line(points: list[Point]) -> LineString:
    return LineString([(p.x, p.y) for p in points])


def test_open_water_needs_no_detour() -> None:
    start, end = at(0, 0), at(50_000, 0)
    assert around_land(sea_with(), [start, end]) == [start, end]


def test_goes_around_an_island_with_room() -> None:
    island = box(20_000, -10_000, 30_000, 10_000)
    route = around_land(sea_with(island), [at(0, 0), at(50_000, 0)])
    assert len(route) > 2
    assert (route[0], route[-1]) == (at(0, 0), at(50_000, 0))
    assert line(route).distance(island) >= 999


def test_the_way_into_a_harbour_is_left_alone() -> None:
    # On the map, the port is 5 km inland.
    coast = box(-50_000, -5000, 50_000, 60_000)
    points = [at(0, 0), at(4000, -9000), at(40_000, -9000)]
    assert around_land(sea_with(coast), points) == points
    assert around_land(sea_with(coast), points[::-1]) == points[::-1]


def test_no_way_leaves_the_route_alone() -> None:
    wall = box(20_000, -200_000, 30_000, 200_000)
    points = [at(0, 0), at(50_000, 0)]
    assert around_land(sea_with(wall), points) == points


def test_a_port_may_be_a_little_inside_the_land() -> None:
    coast = box(-50_000, -50_000, 500, 50_000)
    island = box(20_000, -10_000, 30_000, 10_000)
    route = around_land(sea_with(coast, island), [at(0, 0), at(50_000, 0)])
    assert len(route) > 2
    assert line(route).distance(island) >= 999


def test_a_waypoint_on_land_is_left_out() -> None:
    island = box(20_000, -10_000, 30_000, 10_000)
    start, inland, end = at(0, 0), at(25_000, 0), at(50_000, 0)
    route = around_land(sea_with(island), [start, inland, end])
    assert inland not in route
    assert line(route).distance(island) >= 999


def test_theater_without_a_map() -> None:
    points = [at(0, 0), at(50_000, 0)]
    assert around_land(theater(None), points) == points
    assert patrol_box(theater(None), at(0, 0), 0) is None


def test_very_long_detours_are_refused() -> None:
    wall = box(0, -150_000, 1000, 150_000)
    area = box(-200_000, -200_000, 200_000, 200_000).difference(wall)
    assert Pathfinder(area).find(at(-2000, 0), at(3000, 0)) is None


def test_no_patrol_in_a_harbour() -> None:
    coast = box(-50_000, -50_000, 50_000, 50_000).difference(
        box(-1000, -1000, 1000, 1000)
    )
    assert patrol_box(sea_with(coast), at(0, 0), 0) is None


@pytest.mark.parametrize("path", LANDMAPS, ids=lambda p: p.parent.name)
def test_nothing_crosses_land_on_real_maps(path: Path) -> None:
    landmap = load_landmap(path)
    assert landmap is not None
    world = theater(landmap)
    paths = sea_paths(world)
    if paths is None:
        pytest.skip("No sea")
    # Checked against the raw zones, not against what the pathfinder made of them.
    land = shp.union_all([landmap.inclusion_zones, landmap.exclusion_zones])
    shp.prepare(land)
    rng = random.Random(1)
    left, bottom, right, top = paths.area.bounds
    places: list[Point] = []
    for _ in range(200_000):
        x, y = rng.uniform(left, right), rng.uniform(bottom, top)
        if shp.contains_xy(paths.area, x, y):
            places.append(at(x, y))
            if len(places) == 40:
                break
    assert places
    patrols = 0
    for place in places:
        corners = patrol_box(world, place, rng.uniform(0, 360))
        if corners is not None:
            patrols += 1
            assert not shp.intersects(land, line([place, *corners, corners[0]]))
    assert patrols
    for a, b in itertools.pairwise(places[:15]):
        way = paths.find(a, b, 1000)
        if way is not None:
            assert not shp.intersects(land, line(way))
