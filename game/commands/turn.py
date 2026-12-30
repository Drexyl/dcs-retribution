"""Moving the campaign along."""

from __future__ import annotations

from typing import TYPE_CHECKING

from game.viewer import Permission
from game.theater.player import Player
from .command import Command, CommandContext
from .errors import StaleRevisionError

if TYPE_CHECKING:
    from game.coalition import Coalition


class SetSideReady(Command):
    """Declares that a side has finished planning, or that it hasn't after all.

    It only informs the admin, who still decides when the turn ends.
    """

    permission = Permission.MARK_READY

    def __init__(self, coalition: Coalition, turn: str, ready: bool) -> None:
        """`turn` is the turn the user was looking at."""
        self.coalition = coalition
        self.turn = turn
        self.ready = ready

    @property
    def side(self) -> Player:
        return self.coalition.player

    def describe(self) -> str:
        return f"mark {self.side.value} {'ready' if self.ready else 'not ready'}"

    def _apply(self, context: CommandContext) -> None:
        if self.turn != str(context.game.turn):
            raise StaleRevisionError("A new turn has started since you last looked.")
        self.coalition.ready_turn = context.game.turn if self.ready else None
        context.events.update_status(self.side)
