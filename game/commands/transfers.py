"""Moving ground units and supplies between bases."""

from __future__ import annotations

import math
from collections.abc import Mapping

from game.logistics.depot import Depot, supplies_enabled
from game.logistics.stock import NEGLIGIBLE, Stock
from game.logistics.supplychain import SupplyChain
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


class SendSupplies(BaseCommand):
    """Sends fuel, munitions and weapons to another base."""

    def __init__(
        self,
        origin: ControlPoint,
        destination: ControlPoint,
        cargo: Stock,
        airlift: bool,
    ) -> None:
        super().__init__(origin)
        self.destination = destination
        self.cargo = cargo
        self.airlift = airlift

    def describe(self) -> str:
        return f"send supplies from {self.control_point} to {self.destination}"

    def _manage(self, context: CommandContext) -> None:
        origin, destination = self.control_point, self.destination
        if not supplies_enabled(context.game) or origin.base.stock is None:
            raise InvalidCommandError("Logistics is switched off in the settings.")
        if destination not in supply_destinations(origin):
            raise InvalidCommandError("Nothing can be sent there.")
        amounts = (self.cargo.fuel, self.cargo.munitions, *self.cargo.weapons.values())
        if not all(math.isfinite(amount) and amount >= 0 for amount in amounts):
            raise InvalidCommandError("Choose what to send.")
        # What planned flights need stays.
        missing = self.cargo - Depot(origin).free
        # The screen shows whole tonnes.
        if (
            missing.fuel > 1
            or missing.munitions > 1
            or any(count > 0 for count in missing.weapons.values())
        ):
            raise InvalidCommandError(
                f"{origin} can't spare that much. Planned flights need " "the rest."
            )
        if self.cargo.weight < NEGLIGIBLE:
            raise InvalidCommandError("Choose what to send.")
        with announced_packages(origin.coalition, context.events):
            SupplyChain(origin.coalition).send(
                origin,
                destination,
                self.cargo,
                context.now,
                context.events,
                self.airlift,
            )
        context.events.update_control_point_orders(origin)
        context.events.update_control_point_orders(destination)


def supply_destinations(origin: ControlPoint) -> list[ControlPoint]:
    if origin.captured.is_neutral:
        return []
    game = origin.coalition.game
    network = game.transit_network_for(origin.captured)
    if origin not in network.nodes:
        return []
    return [
        cp
        for cp in game.theater.control_points_for(origin.captured)
        if cp is not origin
        and not cp.is_offmap
        and cp in network.nodes
        and network.has_path_between(origin, cp)
    ]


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
