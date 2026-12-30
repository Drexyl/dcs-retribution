"""Moving ground units between bases."""

from __future__ import annotations

from game.viewer import Permission
from game.theater import Player
from game.transfers import TransferOrder
from .command import Command, CommandContext


class _TransferCommand(Command):
    permission = Permission.COMMAND_SIDE

    def __init__(self, transfer: TransferOrder) -> None:
        self.transfer = transfer
        #: True if the opposing AI rebuilt its ATO, so views of it must be reset.
        self.opponent_replanned = False

    @property
    def side(self) -> Player:
        return self.transfer.player

    def _refresh_motorpools(self, context: CommandContext) -> None:
        # Both ends refresh: the destination's inbound units change even though its
        # reserve does not. The replan only rebuilds the opposing ATO when it actually
        # targets one of these motorpools.
        self.opponent_replanned = context.game.refresh_motorpools(
            self.transfer.origin,
            self.transfer.destination,
            events=context.events,
            replan_opposing_coalition=True,
        )


class CreateTransfer(_TransferCommand):
    def describe(self) -> str:
        return f"transfer from {self.transfer.origin} to {self.transfer.destination}"

    def _apply(self, context: CommandContext) -> None:
        transfers = context.game.coalition_for(self.transfer.player).transfers
        transfers.new_transfer(self.transfer, context.now, context.events)
        self._refresh_motorpools(context)


class CancelTransfer(_TransferCommand):
    def describe(self) -> str:
        return f"cancel transfer from {self.transfer.origin}"

    def _apply(self, context: CommandContext) -> None:
        transfers = context.game.coalition_for(self.transfer.player).transfers
        transfers.cancel_transfer(self.transfer, context.events)
        self._refresh_motorpools(context)
