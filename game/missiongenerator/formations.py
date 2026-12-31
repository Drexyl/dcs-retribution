"""How the vehicles of a front line group stand and move."""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import TYPE_CHECKING

from dcs.point import PointAction

from game.ground_forces.ai_ground_planner import CombatGroupRole
from game.utils import Heading

if TYPE_CHECKING:
    from dcs.mapping import Point
    from dcs.unitgroup import VehicleGroup
    from game.theater import ConflictTheater


@dataclass(frozen=True)
class Formation:
    """Where the vehicles stand, as (behind, to the right) of the first one.

    In units of the spacing, for the second vehicle and so on.
    """

    places: tuple[tuple[float, float], ...]
    #: What DCS calls it, so that the group keeps it when it moves.
    movement: PointAction


_MAX_SIZE = 8

WEDGE = Formation(
    ((1, 1), (1, -1), (2, 2), (2, -2), (3, 3), (3, -3), (4, 4)), PointAction.Cone
)
VEE = Formation(
    ((0, 2), (1, 0.5), (1, 1.5), (-1, -0.5), (-1, 2.5), (-2, -1), (-2, 3)),
    PointAction.Vee,
)
LINE = Formation(
    ((0, 1), (0, -1), (0, 2), (0, -2), (0, 3), (0, -3), (0, 4)),
    PointAction.LineAbreast,
)
ECHELON_LEFT = Formation(
    tuple((i, -i) for i in range(1, _MAX_SIZE)), PointAction.EchelonLeft
)
ECHELON_RIGHT = Formation(
    tuple((i, i) for i in range(1, _MAX_SIZE)), PointAction.EchelonRight
)
STAGGERED_COLUMN = Formation(
    tuple((i, 0.6 * (i % 2)) for i in range(1, _MAX_SIZE)), PointAction.OffRoad
)
#: Two rows with the gaps covered, for guns and launchers that don't move much.
BATTERY = Formation(
    ((0.7, 0.5), (0, 1), (0.7, 1.5), (0, 2), (0.7, 2.5), (0, 3), (0.7, 3.5)),
    PointAction.OffRoad,
)

#: Metres between vehicles, and the formations to choose from.
_BY_ROLE = {
    CombatGroupRole.TANK: (
        50,
        (WEDGE, WEDGE, WEDGE, VEE, VEE, LINE, ECHELON_LEFT, ECHELON_RIGHT),
    ),
    CombatGroupRole.IFV: (45, (WEDGE, WEDGE, VEE, LINE, STAGGERED_COLUMN)),
    CombatGroupRole.APC: (45, (WEDGE, WEDGE, LINE, STAGGERED_COLUMN)),
    CombatGroupRole.RECON: (60, (ECHELON_LEFT, ECHELON_RIGHT, STAGGERED_COLUMN)),
    CombatGroupRole.ATGM: (70, (LINE, BATTERY)),
    CombatGroupRole.ARTILLERY: (60, (BATTERY,)),
    CombatGroupRole.SHORAD: (120, (WEDGE, BATTERY)),
    CombatGroupRole.LOGI: (35, (STAGGERED_COLUMN,)),
    CombatGroupRole.INFANTRY: (10, (WEDGE, LINE, STAGGERED_COLUMN)),
}


def arrange(
    group: VehicleGroup,
    role: CombatGroupRole,
    heading: Heading,
    theater: ConflictTheater,
) -> Formation:
    """Puts the vehicles of a group into a formation that fits their job.

    The first vehicle stays where it is, because the group's route starts there.
    """
    spacing, formations = _BY_ROLE[role]
    formation = random.choice(formations)
    origin = group.units[0].position
    for index, unit in enumerate(group.units[1:]):
        # Groups this large don't exist yet. If one does, it goes in depth.
        row, slot = divmod(index, len(formation.places))
        behind, right = formation.places[slot]
        behind += 5 * row
        # Nobody parks with a ruler.
        behind += random.uniform(-0.15, 0.15)
        right += random.uniform(-0.15, 0.15)
        unit.position = _on_land(
            origin,
            origin.point_from_heading(heading.degrees, -behind * spacing),
            heading.degrees + 90,
            right * spacing,
            theater,
        )
        unit.heading = (heading + Heading.random(-8, 8)).degrees
    return formation


def _on_land(
    origin: Point, row: Point, heading: float, right: float, theater: ConflictTheater
) -> Point:
    place = row.point_from_heading(heading, right)
    if theater.landmap is None or theater.is_on_land(place):
        return place
    # At a shore, or the edge of a mountain. Closer to the first vehicle is better than
    # on the wrong side.
    for share in (0.7, 0.4):
        nearer = origin.lerp(place, share)
        if theater.is_on_land(nearer):
            return nearer
    return theater.nearest_land_pos(origin.lerp(place, 0.4))
