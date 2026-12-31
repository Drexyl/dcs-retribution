from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING
from uuid import UUID

from pydantic import BaseModel

from game.commands.revisions import REVISIONS
from game.intel.knowledge import fleet_knowledge, sees_everything
from game.sidc import Status
from game.viewer import Permission, Viewer
from game.server.leaflet import LeafletPoint

if TYPE_CHECKING:
    from game import Game
    from game.theater import ControlPoint


class ControlPointJs(BaseModel):
    id: UUID
    name: str
    blue: bool
    position: LeafletPoint
    mobile: bool
    destination: LeafletPoint | None
    sidc: str
    revision: str
    #: A fleet is somewhere this close to the position, in meters. 0 if it is exact.
    area_radius: float

    class Config:
        title = "ControlPoint"

    @staticmethod
    def for_viewer(
        control_point: ControlPoint, viewer: Viewer
    ) -> ControlPointJs | None:
        """Describes a control point, or returns None for an undetected fleet."""
        game = control_point.coalition.game
        side = viewer.intel_side
        if side is None or sees_everything(game, side, control_point.captured):
            return ControlPointJs._for_control_point(control_point, viewer)

        coalition = game.coalition_for(side)
        name, position = control_point.name, control_point.position
        # Runway damage and the like isn't known.
        sidc = replace(control_point.sidc(), status=Status.PRESENT)
        area_radius = 0.0
        if control_point.is_fleet:
            fleet = fleet_knowledge(coalition, control_point)
            if fleet is None:
                return None
            position, sidc = fleet.position, fleet.sidc
            area_radius = fleet.area_radius
            if not fleet.is_identified:
                name = fleet.name if area_radius else "Unidentified ships"
        return ControlPointJs(
            id=control_point.id,
            name=name,
            blue=control_point.captured.is_blue,
            position=position.latlng(),
            mobile=False,
            destination=None,
            sidc=str(sidc),
            revision="",
            area_radius=area_radius,
        )

    @staticmethod
    def _for_control_point(
        control_point: ControlPoint, viewer: Viewer
    ) -> ControlPointJs:
        # Must be read before anything else. See RevisionTracker.of.
        owned = viewer.on_side(control_point.captured)
        # Even the fact that something changed is the owner's business.
        revision = REVISIONS.of(control_point.id) if owned else ""
        destination = None
        if owned and control_point.target_position is not None:
            destination = control_point.target_position.latlng()
        if control_point.captured.is_blue:
            blue = True
        else:
            blue = False
        return ControlPointJs(
            id=control_point.id,
            name=control_point.name,
            blue=blue,
            position=control_point.position.latlng(),
            mobile=control_point.moveable
            and viewer.may(Permission.COMMAND_SIDE, control_point.captured),
            destination=destination,
            sidc=str(control_point.sidc()),
            revision=revision,
            area_radius=0,
        )

    @staticmethod
    def all_in_game(game: Game, viewer: Viewer) -> list[ControlPointJs]:
        return [
            seen
            for cp in game.theater.controlpoints
            if (seen := ControlPointJs.for_viewer(cp, viewer)) is not None
        ]
