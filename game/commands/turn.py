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

    The admin can only take off when both sides are ready. Passing the turn doesn't
    wait for them.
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


class SetAutomaticPlanning(Command):
    """Chooses whether the AI plans and buys for a side, from the next turn on."""

    permission = Permission.COMMAND_SIDE

    def __init__(self, coalition: Coalition, automatic: bool) -> None:
        self.coalition = coalition
        self.automatic = automatic

    @property
    def side(self) -> Player:
        return self.coalition.player

    def describe(self) -> str:
        state = "on" if self.automatic else "off"
        return f"turn automatic planning for {self.side.value} {state}"

    def _apply(self, context: CommandContext) -> None:
        self.coalition.plans_automatically = self.automatic
        context.events.update_status(self.side)
