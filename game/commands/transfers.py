"""Moving ground units between bases."""

from __future__ import annotations

from collections.abc import Mapping

from game.viewer import Permission
from game.theater import ControlPoint, Player
from game.transfers import TransferOrder
from .command import Command, CommandContext
from .economy import BaseCommand, ManagementCommand, selected_units
from .errors import InvalidCommandError
from .planning import announced_packages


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


class OrderTransfer(BaseCommand):
    """Moves ground units, by whichever way is quickest or only by air."""

    def __init__(
        self,
        origin: ControlPoint,
        destination: ControlPoint,
        units: Mapping[str, int],
        airlift: bool,
    ) -> None:
        super().__init__(origin)
        self.destination = destination
        self.units = units
        self.airlift = airlift

    def describe(self) -> str:
        return f"transfer from {self.control_point} to {self.destination}"

    def _manage(self, context: CommandContext) -> None:
        origin, destination = self.control_point, self.destination
        network = context.game.transit_network_for(origin.captured)
        if (
            destination is origin
            or not destination.is_friendly(origin.captured)
            or not destination.can_deploy_ground_units
            or not network.has_path_between(origin, destination)
        ):
            raise InvalidCommandError("Nothing can be moved there.")
        transfer = TransferOrder(
            origin=origin,
            destination=destination,
            units=selected_units(origin, self.units),
            player=origin.captured,
            # request_airflift is the persisted (pickled) field name.
            request_airflift=self.airlift,
        )
        with announced_packages(origin.coalition, context.events):
            CreateTransfer(transfer).run(context)
        context.events.update_control_point_orders(origin)


class CancelTransferOrder(ManagementCommand):
    def __init__(self, transfer: TransferOrder) -> None:
        self.transfer = transfer

    @property
    def side(self) -> Player:
        return self.transfer.player

    def describe(self) -> str:
        return f"cancel transfer from {self.transfer.origin}"

    def _manage(self, context: CommandContext) -> None:
        with announced_packages(context.game.coalition_for(self.side), context.events):
            CancelTransfer(self.transfer).run(context)
        for base in (self.transfer.origin, self.transfer.destination):
            context.events.update_control_point_orders(base)
