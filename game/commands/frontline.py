"""Front line orders."""

from __future__ import annotations

from uuid import UUID

from game.viewer import Permission
from game.theater import CombatStance, ControlPoint, Player
from .command import Command, CommandContext
from .errors import InvalidCommandError


class SetFrontLineStance(Command):
    permission = Permission.COMMAND_SIDE

    def __init__(
        self, control_point: ControlPoint, enemy: ControlPoint, stance: CombatStance
    ) -> None:
        self.control_point = control_point
        self.enemy = enemy
        self.stance = stance

    @property
    def side(self) -> Player:
        return self.control_point.captured

    @property
    def target_id(self) -> UUID:
        return self.control_point.id

    def describe(self) -> str:
        return f"{self.control_point} {self.stance.name} against {self.enemy}"

    def _apply(self, context: CommandContext) -> None:
        if self.enemy not in self.control_point.connected_points:
            raise InvalidCommandError(
                f"{self.control_point} has no front line with {self.enemy}."
            )
        self.control_point.stances[self.enemy.id] = self.stance
        context.events.update_control_point_orders(self.control_point)
