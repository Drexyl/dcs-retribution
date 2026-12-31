"""Finds ways for ships and vehicles on the theater's land and sea map.

This is the first of two steps. The mission script checks the result against the real
terrain, which knows the depth of the water and what stands in the way, and plans again
if something has changed. See reckoning_movement.lua.
"""

from __future__ import annotations

import heapq
import itertools
import math
import weakref
from collections.abc import Sequence
from typing import Any, Optional, TYPE_CHECKING

import shapely as shp
from dcs.mapping import Point
from shapely.geometry import LineString
from shapely.geometry.base import BaseGeometry

if TYPE_CHECKING:
    from game.theater import ConflictTheater
    from game.theater.landmap import Landmap

_XY = tuple[float, float]

#: Cells along the way from start to end. More find narrower passages and take longer.
_CELLS = 40


class Pathfinder:
    """Finds ways that stay inside an area."""

    def __init__(self, area: BaseGeometry) -> None:
        self.area = area
        shp.prepare(self.area)
        self._found: dict[tuple[_XY, _XY, float], Optional[list[_XY]]] = {}

    def is_open(self, a: Point, b: Point, margin: float = 0) -> bool:
        """Whether the straight way from a to b stays inside, with room on both sides."""
        return self._is_open((a.x, a.y), (b.x, b.y), margin)

    def is_open_from_coast(self, coast: Point, end: Point) -> bool:
        """The same for a way that starts at the edge, or just outside.

        The map is coarser than the coast, so a port can be some way inside the land.
        From there, the way may cross the coast once.
        """
        return self._leaves_coast((coast.x, coast.y), (end.x, end.y))

    def is_harbour_approach(self, port: Point, other: Point) -> bool:
        """Whether a way leaves a port that is inland on the map, about directly.

        The map is wrong about such a port, so the author of the campaign knows better
        how to get there.
        """
        inland = float(shp.distance(self.area, shp.Point(port.x, port.y)))
        return (
            inland > 0
            and self.is_open_from_coast(port, other)
            and self.outside([port, other]) < 1.5 * inland + 1000
        )

    def outside(self, route: Sequence[Point]) -> float:
        """How many metres of a route are not inside."""
        return sum(
            float(
                shp.length(
                    shp.difference(LineString([(a.x, a.y), (b.x, b.y)]), self.area)
                )
            )
            for a, b in itertools.pairwise(route)
        )

    def _is_open(self, a: _XY, b: _XY, margin: float) -> bool:
        way: Any = LineString([a, b]) if a != b else shp.Point(a)
        if margin:
            way = way.buffer(margin, quad_segs=2)
        return bool(shp.contains(self.area, way))

    def find(
        self, start: Point, end: Point, margin: float = 0, max_detour: float = 3
    ) -> Optional[list[Point]]:
        """The points of a way from start to end, both included.

        The margin isn't kept close to either end, because ports are on the coast.

        Returns None if there is no way, or only one that is longer than max_detour
        times the straight line.
        """
        if self.is_open(start, end, margin):
            return [start, end]
        distance = start.distance_to_point(end)
        if self.area.is_empty or distance < 1:
            return None
        key = (start.x, start.y), (end.x, end.y), margin
        if key not in self._found:
            # Most ways around something are short, and a small grid is faster.
            self._found[key] = self._search(*key, 0.4) or self._search(*key, 1.0)
        found = self._found[key]
        if found is None:
            return None
        if sum(math.dist(a, b) for a, b in itertools.pairwise(found)) > (
            distance * max_detour
        ):
            return None
        points = [start.new_in_same_map(x, y) for x, y in found[1:-1]]
        return [start, *points, end]

    def _search(
        self, start: _XY, end: _XY, margin: float, room: float
    ) -> Optional[list[_XY]]:
        distance = math.dist(start, end)
        cell = max(distance / _CELLS, 100.0)
        extra = distance * room + 2 * margin
        left, right = min(start[0], end[0]) - extra, max(start[0], end[0]) + extra
        bottom, top = min(start[1], end[1]) - extra, max(start[1], end[1]) + extra
        columns = int((right - left) / cell) + 1
        rows = int((top - bottom) / cell) + 1

        xs = [left + i * cell for i in range(columns)]
        ys = [bottom + j * cell for j in range(rows)]
        inside = shp.contains_xy(
            self.area,
            [x for x in xs for _ in ys],
            [y for _ in xs for y in ys],
        )

        def place(node: int) -> _XY:
            return xs[node // rows], ys[node % rows]

        def ways_out_of(point: _XY) -> dict[int, float]:
            """The nodes around a point that isn't on the grid."""
            column = round((point[0] - left) / cell)
            row = round((point[1] - bottom) / cell)
            found: dict[int, float] = {}
            for reach in (2, 5):
                for i in range(
                    max(0, column - reach), min(columns, column + reach + 1)
                ):
                    for j in range(max(0, row - reach), min(rows, row + reach + 1)):
                        node = i * rows + j
                        if inside[node] and self._leaves_coast(point, place(node)):
                            found[node] = math.dist(point, place(node))
                if found:
                    break
            return found

        first = ways_out_of(start)
        last = ways_out_of(end)
        if not first or not last:
            return None

        cost = dict(first)
        came_from: dict[int, Optional[int]] = {node: None for node in first}
        queue = [(c + math.dist(place(n), end), n) for n, c in first.items()]
        heapq.heapify(queue)
        closed = set()
        goal, best = None, math.inf
        while queue:
            estimate, node = heapq.heappop(queue)
            if estimate >= best:
                break
            if node in closed:
                continue
            closed.add(node)
            here = place(node)
            if node in last and cost[node] + last[node] < best:
                goal, best = node, cost[node] + last[node]
            i, j = divmod(node, rows)
            for di, dj in itertools.product((-1, 0, 1), repeat=2):
                if not (0 <= i + di < columns and 0 <= j + dj < rows):
                    continue
                other = (i + di) * rows + j + dj
                if other in closed or not inside[other]:
                    continue
                there = place(other)
                total = cost[node] + math.dist(here, there)
                if total >= cost.get(other, math.inf):
                    continue
                # Near the ends there may be less room than the margin.
                near_end = other in first or other in last
                if not self._is_open(here, there, 0 if near_end else margin):
                    continue
                cost[other] = total
                came_from[other] = node
                heapq.heappush(queue, (total + math.dist(there, end), other))
        if goal is None:
            return None

        nodes: list[int] = []
        step: Optional[int] = goal
        while step is not None:
            nodes.append(step)
            step = came_from[step]
        return self._straighten(
            [start, *(place(n) for n in reversed(nodes)), end], margin
        )

    def _leaves_coast(self, coast: _XY, node: _XY) -> bool:
        way = LineString([coast, node])
        if shp.contains(self.area, way):
            return True
        if shp.contains_xy(self.area, *coast):
            return False
        inside = shp.intersection(self.area, way)
        return bool(inside.geom_type == "LineString" and not inside.is_empty)

    def _straighten(self, points: Sequence[_XY], margin: float) -> list[_XY]:
        """Leaves out the points that aren't needed to get around something."""
        kept = [points[0]]
        current = 0
        while current < len(points) - 1:
            following = current + 1
            for candidate in range(len(points) - 1, current + 1, -1):
                if self._is_open(points[current], points[candidate], margin):
                    following = candidate
                    break
            kept.append(points[following])
            current = following
        return kept


class _Pathfinders:
    def __init__(self, landmap: Landmap) -> None:
        # Exclusion zones are places on land where nothing should be set up, such as
        # mountains. Vehicles can drive through many of them.
        self.sea = Pathfinder(
            landmap.sea_zones.difference(landmap.inclusion_zones).difference(
                landmap.exclusion_zones
            )
        )
        self.land = Pathfinder(landmap.inclusion_zones.difference(landmap.sea_zones))


# Not kept in the landmap, which is part of every save.
_known: dict[int, tuple[weakref.ref[Landmap], _Pathfinders]] = {}


def _pathfinders(theater: ConflictTheater) -> Optional[_Pathfinders]:
    landmap = theater.landmap
    if landmap is None:
        return None
    known = _known.get(id(landmap))
    if known is None or known[0]() is not landmap:
        for key in [k for k, (reference, _) in _known.items() if reference() is None]:
            del _known[key]
        known = weakref.ref(landmap), _Pathfinders(landmap)
        _known[id(landmap)] = known
    return known[1]


def sea_paths(theater: ConflictTheater) -> Optional[Pathfinder]:
    """Finds ways for ships. None if the theater has no map of land and sea."""
    pathfinders = _pathfinders(theater)
    if pathfinders is None or pathfinders.sea.area.is_empty:
        return None
    return pathfinders.sea


def land_paths(theater: ConflictTheater) -> Optional[Pathfinder]:
    """Finds ways for vehicles. None if the theater has no map of land and sea."""
    pathfinders = _pathfinders(theater)
    if pathfinders is None or pathfinders.land.area.is_empty:
        return None
    return pathfinders.land


def around_land(
    theater: ConflictTheater, points: Sequence[Point], margin: float = 1000
) -> list[Point]:
    """A route by sea that keeps clear of land where the given one doesn't.

    Legs without a better way stay as they are.
    """
    paths = sea_paths(theater)
    if paths is None:
        return list(points)
    route = [points[0]]
    # The first and last points are ports. Others that are on land are mistakes, and are
    # left out if there is a way without them.
    stops = [
        i
        for i, point in enumerate(points)
        if i in (0, len(points) - 1) or paths.is_open(point, point)
    ]
    for first, last in itertools.pairwise(stops):
        original = points[first : last + 1]
        # If it is open, the campaign may have a reason to go close to a coast.
        a, b = points[first], points[last]
        is_fine = last - first == 1 and (
            paths.is_open(a, b)
            or (first == 0 and paths.is_harbour_approach(a, b))
            or (last == len(points) - 1 and paths.is_harbour_approach(b, a))
        )
        if not is_fine:
            better = paths.find(a, b, margin) or paths.find(a, b)
            if better and paths.outside(better) < paths.outside(original):
                original = better
        route.extend(original[1:])
    return route


def patrol_box(
    theater: ConflictTheater, position: Point, heading: float, margin: float = 1500
) -> Optional[list[Point]]:
    """The corners of a box in open water for a fleet to sail around.

    The fleet starts in the middle of one of the long sides, heading along it if there
    is room. Returns the four corners in order, or None if there is no room anywhere.
    """
    paths = sea_paths(theater)
    if paths is None:
        return None
    for length, width in ((12000, 4000), (8000, 3000), (5000, 2000)):
        for turn in range(0, 360, 30):
            for side in (90, -90):
                ahead = heading + turn
                front = position.point_from_heading(ahead, length / 2)
                back = position.point_from_heading(ahead, -length / 2)
                corners = [
                    front,
                    front.point_from_heading(ahead + side, width),
                    back.point_from_heading(ahead + side, width),
                    back,
                ]
                box = shp.Polygon([(p.x, p.y) for p in corners])
                if shp.contains(paths.area, box.buffer(margin, quad_segs=2)):
                    return corners
    return None
