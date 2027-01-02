from __future__ import annotations

from math import atan2, cos, degrees, radians
from uuid import UUID

from dcs import Point
from dcs.terrain import Terrain
from pydantic import BaseModel

from game import Game
from game.intel.knowledge import can_target
from game.livemission import LiveLoss, LiveTracker, LiveUnit, LiveUnitKind
from game.livemission.picture import EnemyKnowledge
from game.server.leaflet import LeafletPoint
from game.theater import Player, TheaterGroundObject
from game.utils import meters, mps
from game.viewer import Viewer

#: How far ahead to look to find out where a unit's heading points on the real globe.
AHEAD_METERS = 1000.0


def sees_unit(unit: LiveUnit, viewer: Viewer) -> bool:
    return (
        viewer.on_side(unit.side)
        or not unit.side.is_neutral
        and unit.enemy_knowledge is not EnemyKnowledge.NOTHING
    )


def sees_loss(loss: LiveLoss, viewer: Viewer) -> bool:
    return (
        viewer.on_side(loss.side)
        or loss.killer_side is not None
        and viewer.on_side(loss.killer_side)
        or not loss.side.is_neutral
        and loss.enemy_knowledge is not EnemyKnowledge.NOTHING
    )


def is_recognized(unit: LiveUnit | LiveLoss, viewer: Viewer) -> bool:
    return (
        viewer.on_side(unit.side) or unit.enemy_knowledge is EnemyKnowledge.RECOGNIZED
    )


def true_heading(here: Point, ahead: Point) -> float:
    a, b = here.latlng(), ahead.latlng()
    east = (b.lng - a.lng) * cos(radians(a.lat))
    return degrees(atan2(east, b.lat - a.lat)) % 360


def position_of(x: float, y: float, terrain: Terrain) -> LeafletPoint:
    return LeafletPoint.from_latlng(Point(x, y, terrain).latlng())


class LiveUnitJs(BaseModel):
    #: The same for as long as the mission runs.
    id: UUID
    side: Player
    kind: LiveUnitKind
    position: LeafletPoint
    #: Degrees from true north.
    heading: float
    altitude_ft: int
    speed_kts: int
    in_air: bool
    #: Null if the viewer's side doesn't know.
    type: str | None
    #: What the campaign calls it. Null for units of the other side.
    label: str | None
    flight_id: UUID | None
    is_player: bool

    class Config:
        title = "LiveUnit"

    @staticmethod
    def for_viewer(
        unit: LiveUnit, tracker: LiveTracker, terrain: Terrain, viewer: Viewer
    ) -> LiveUnitJs:
        identity = tracker.identify(unit.name, unit.type_id)
        is_own = viewer.on_side(unit.side)
        here = Point(unit.x, unit.y, terrain)
        ahead = here.point_from_heading(unit.heading, AHEAD_METERS)
        return LiveUnitJs(
            id=tracker.id_of(unit.name),
            side=unit.side,
            kind=unit.kind,
            position=LeafletPoint.from_latlng(here.latlng()),
            heading=true_heading(here, ahead),
            altitude_ft=round(meters(unit.altitude_m).feet),
            speed_kts=round(mps(unit.speed_mps).knots),
            in_air=unit.in_air,
            type=identity.type_name if is_recognized(unit, viewer) else None,
            label=identity.label if is_own else None,
            flight_id=identity.flight_id if is_own else None,
            is_player=unit.is_player and is_own,
        )


class LiveLossJs(BaseModel):
    id: UUID
    #: Seconds since the mission started.
    time: int
    side: Player
    kind: LiveUnitKind
    position: LeafletPoint
    type: str | None
    label: str | None
    #: What destroyed it. Null if nobody did, or the viewer's side doesn't know.
    killer: str | None

    class Config:
        title = "LiveLoss"

    @staticmethod
    def for_viewer(
        loss: LiveLoss, tracker: LiveTracker, terrain: Terrain, viewer: Viewer
    ) -> LiveLossJs:
        identity = tracker.identify(loss.name, loss.type_id)
        killer = None
        if loss.killer is not None and viewer.on_side(loss.killer_side):
            killer = tracker.identify(loss.killer, "").label or None
        return LiveLossJs(
            id=tracker.id_of_loss(loss),
            time=round(loss.time),
            side=loss.side,
            kind=loss.kind,
            position=position_of(loss.x, loss.y, terrain),
            type=identity.type_name if is_recognized(loss, viewer) else None,
            label=identity.label if viewer.on_side(loss.side) else None,
            killer=killer,
        )


class LiveMissionJs(BaseModel):
    """The latest that is known about the mission being flown."""

    #: Seconds since the mission started.
    time: int
    #: Seconds since midnight, in the mission.
    clock: int
    ended: bool
    #: DCS hasn't sent anything for a while. It may be paused or closed.
    silent: bool
    units: list[LiveUnitJs]
    losses: list[LiveLossJs]

    class Config:
        title = "LiveMission"

    @staticmethod
    def for_viewer(
        tracker: LiveTracker, game: Game, viewer: Viewer
    ) -> LiveMissionJs | None:
        picture = tracker.picture
        if picture is None:
            return None
        terrain = game.theater.terrain

        def is_on_map(site: TheaterGroundObject) -> bool:
            """Not if the map only has a rough area, or nothing."""
            side = viewer.intel_side
            return side is None or can_target(game.coalition_for(side), site)

        return LiveMissionJs(
            time=round(picture.time),
            clock=round(picture.clock),
            ended=picture.ended,
            silent=tracker.silent,
            units=[
                LiveUnitJs.for_viewer(u, tracker, terrain, viewer)
                for u in tracker.units(picture, is_on_map)
                if sees_unit(u, viewer)
            ],
            losses=[
                LiveLossJs.for_viewer(l, tracker, terrain, viewer)
                for l in picture.losses
                if sees_loss(l, viewer)
            ],
        )
