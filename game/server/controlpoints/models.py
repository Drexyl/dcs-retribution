from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from pydantic import BaseModel

from game.commands.revisions import REVISIONS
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

    class Config:
        title = "ControlPoint"

    @staticmethod
    def for_control_point(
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
        )

    @staticmethod
    def all_in_game(game: Game, viewer: Viewer) -> list[ControlPointJs]:
        return [
            ControlPointJs.for_control_point(cp, viewer)
            for cp in game.theater.controlpoints
        ]
