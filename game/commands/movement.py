"""Moving carriers and ships between turns."""

from __future__ import annotations

from uuid import UUID

from dcs import Point

from game.viewer import Permission
from game.theater import ControlPoint, Player
from game.theater.theatergroundobject import ShipGroundObject, TheaterGroundObject
from .command import Command, CommandContext
from .errors import InvalidCommandError


class _ControlPointCommand(Command):
    permission = Permission.COMMAND_SIDE

    def __init__(self, control_point: ControlPoint) -> None:
        self.control_point = control_point

    @property
    def side(self) -> Player:
        return self.control_point.captured

    @property
    def target_id(self) -> UUID:
        return self.control_point.id

    def _require_moveable(self) -> None:
        if not self.control_point.moveable:
            raise InvalidCommandError(f"{self.control_point} is not mobile")


class SetControlPointDestination(_ControlPointCommand):
    def __init__(self, control_point: ControlPoint, destination: Point) -> None:
        super().__init__(control_point)
        self.destination = destination

    def describe(self) -> str:
        return f"move {self.control_point}"

    def _apply(self, context: CommandContext) -> None:
        self._require_moveable()
        cp = self.control_point
        if not cp.destination_in_range(self.destination):
            raise InvalidCommandError(
                f"Cannot move {cp} more than {cp.max_move_distance.nautical_miles}nm."
            )
        landmap = context.game.theater.landmap
        if (
            cp.is_fleet
            and landmap
            and landmap.land_inbetween(cp.position, self.destination)
        ):
            raise InvalidCommandError(f"Cannot move {cp} over land.")
        cp.target_position = self.destination
        context.events.update_control_point_orders(cp)


class ClearControlPointDestination(_ControlPointCommand):
    def describe(self) -> str:
        return f"cancel movement of {self.control_point}"

    def _apply(self, context: CommandContext) -> None:
        self._require_moveable()
        self.control_point.target_position = None
        context.events.update_control_point_orders(self.control_point)


class _ShipCommand(Command):
    permission = Permission.COMMAND_SIDE

    def __init__(self, tgo: TheaterGroundObject) -> None:
        self.tgo = tgo

    @property
    def side(self) -> Player:
        return self.tgo.control_point.captured

    @property
    def target_id(self) -> UUID:
        return self.tgo.id

    def _require_ship(self) -> ShipGroundObject:
        if not isinstance(self.tgo, ShipGroundObject):
            raise InvalidCommandError(f"{self.tgo} is not a movable ship")
        return self.tgo


class SetShipDestination(_ShipCommand):
    def __init__(self, tgo: TheaterGroundObject, destination: Point) -> None:
        super().__init__(tgo)
        self.destination = destination

    def describe(self) -> str:
        return f"move {self.tgo}"

    def _apply(self, context: CommandContext) -> None:
        ship = self._require_ship()
        if not ship.destination_in_range(self.destination):
            raise InvalidCommandError(
                f"Cannot move {ship} more than "
                f"{ship.max_move_distance.nautical_miles}nm."
            )
        # Only enforce the sea/land constraint when the theater has a landmap;
        # without one is_in_sea() returns False for every point, which would reject
        # all moves (carriers face the same gap and likewise skip the check).
        theater = context.game.theater
        if theater.landmap and (
            not theater.is_in_sea(self.destination)
            or theater.landmap.land_inbetween(ship.position, self.destination)
        ):
            raise InvalidCommandError(
                f"Cannot move {ship} over land or out of the sea."
            )
        ship.target_position = self.destination
        context.events.update_tgo_orders(ship)


class ClearShipDestination(_ShipCommand):
    def describe(self) -> str:
        return f"cancel movement of {self.tgo}"

    def _apply(self, context: CommandContext) -> None:
        ship = self._require_ship()
        ship.target_position = None
        context.events.update_tgo_orders(ship)
