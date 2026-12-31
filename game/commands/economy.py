"""Buying, selling and repairing at a side's bases, and its front line orders."""

from __future__ import annotations

from abc import abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, TYPE_CHECKING
from uuid import UUID

from game.config import RUNWAY_REPAIR_COST
from game.dcs.groundunittype import GroundUnitType
from game.purchaseadapter import (
    AircraftPurchaseAdapter,
    GroundUnitPurchaseAdapter,
    PurchaseAdapter,
)
from game.radio.ICLSContainer import ICLSContainer
from game.radio.Link4Container import Link4Container
from game.radio.RadioFrequencyContainer import RadioFrequencyContainer
from game.radio.TacanContainer import TacanContainer
from game.theater import ControlPoint, Player
from game.viewer import Permission, Viewer
from .command import Command, CommandContext
from .comms import (
    ANY_RADIO,
    LINK4_RANGE,
    check_beacon_name,
    check_frequency,
    check_tacan,
)
from .errors import InvalidCommandError
from .flightediting import UNCHANGED, Unchanged

if TYPE_CHECKING:
    from game import Game
    from game.squadrons import Squadron

#: The most that one request can order.
MAX_ORDER = 100


def can_manage(game: Game, viewer: Viewer, side: Player) -> bool:
    """True if the viewer may spend a side's money and give it orders.

    The admin is usually Blue's player, so managing Red is a cheat for them. Red's own
    commander doesn't need it.
    """
    if side.is_neutral or not viewer.may(Permission.COMMAND_SIDE, side):
        return False
    return side.is_blue or not viewer.is_admin or game.settings.enable_enemy_buy_sell


class ManagementCommand(Command):
    """Something decided by whoever runs a side."""

    permission = Permission.COMMAND_SIDE

    def _apply(self, context: CommandContext) -> None:
        side = self.side
        if side is None or side.is_neutral:
            raise InvalidCommandError("Nobody runs that place.")
        if not can_manage(context.game, context.viewer, side):
            raise InvalidCommandError(
                "Turn on managing OPFOR in the campaign's cheats first."
            )
        self._manage(context)
        # The budget is shown everywhere.
        context.events.update_status(side)

    @abstractmethod
    def _manage(self, context: CommandContext) -> None: ...


class BaseCommand(ManagementCommand):
    def __init__(self, control_point: ControlPoint) -> None:
        self.control_point = control_point

    @property
    def side(self) -> Player:
        return self.control_point.captured

    @property
    def target_id(self) -> UUID:
        return self.control_point.id


def trade(adapter: PurchaseAdapter[Any], item: Any, quantity: int) -> int:
    """Buys, or sells if the quantity is negative, as many as possible.

    Returns how many were.
    """
    if not 1 <= abs(quantity) <= MAX_ORDER:
        raise InvalidCommandError(f"Order between 1 and {MAX_ORDER} at a time.")
    done = 0
    while done < abs(quantity):
        if quantity > 0:
            if not adapter.has_pending_sales(item) and not adapter.can_buy(item):
                break
            adapter.buy(item, 1)
        else:
            if not adapter.can_sell_or_cancel(item):
                break
            adapter.sell(item, 1)
        done += 1
    return done


class TradeAircraft(BaseCommand):
    """Orders aircraft for a squadron, or sells some of what it has."""

    def __init__(self, squadron: Squadron, quantity: int) -> None:
        super().__init__(squadron.location)
        self.squadron = squadron
        self.quantity = quantity

    @property
    def side(self) -> Player:
        return self.squadron.player

    def describe(self) -> str:
        verb = "buy" if self.quantity > 0 else "sell"
        return f"{verb} {abs(self.quantity)} aircraft for {self.squadron}"

    def _manage(self, context: CommandContext) -> None:
        adapter = AircraftPurchaseAdapter(self.squadron.location)
        if not trade(adapter, self.squadron, self.quantity):
            raise InvalidCommandError(
                "There isn't enough money, parking or room in the squadron for more."
                if self.quantity > 0
                else "All of these aircraft are gone or have a mission."
            )
        context.events.update_control_point_orders(self.control_point)
        context.events.update_squadron(self.squadron)


class TradeGroundUnits(BaseCommand):
    def __init__(
        self, control_point: ControlPoint, unit_type: GroundUnitType, quantity: int
    ) -> None:
        super().__init__(control_point)
        self.unit_type = unit_type
        self.quantity = quantity

    def describe(self) -> str:
        verb = "buy" if self.quantity > 0 else "sell"
        return f"{verb} {abs(self.quantity)} x {self.unit_type} at {self.control_point}"

    def _manage(self, context: CommandContext) -> None:
        cp = self.control_point
        if not cp.can_deploy_ground_units:
            raise InvalidCommandError(f"{cp} has no ground forces.")
        if (
            self.quantity > 0
            and self.unit_type not in cp.coalition.faction.ground_units
        ):
            raise InvalidCommandError("Your faction doesn't have that.")
        adapter = GroundUnitPurchaseAdapter(
            cp, cp.coalition, context.game, authorized=True, events=context.events
        )
        if not trade(adapter, self.unit_type, self.quantity):
            raise InvalidCommandError(
                "There isn't enough money, or nothing can deliver them here."
                if self.quantity > 0
                else "None of these are on order."
            )
        context.events.update_control_point_orders(cp)


class RepairRunway(BaseCommand):
    def describe(self) -> str:
        return f"repair the runway at {self.control_point}"

    def _manage(self, context: CommandContext) -> None:
        cp = self.control_point
        if not cp.runway_can_be_repaired:
            raise InvalidCommandError("This runway doesn't need to be repaired.")
        if cp.coalition.budget < RUNWAY_REPAIR_COST:
            raise InvalidCommandError(
                f"Repairing the runway costs ${RUNWAY_REPAIR_COST}M."
            )
        cp.begin_runway_repair()
        cp.coalition.adjust_budget(-RUNWAY_REPAIR_COST)
        context.events.update_control_point_orders(cp)


@dataclass(frozen=True)
class BaseCommsChanges:
    #: Megahertz and modulation. None is always for automatic.
    frequency: tuple[float, str] | None | Unchanged = UNCHANGED
    link4: tuple[float, str] | None | Unchanged = UNCHANGED
    #: Channel, band and beacon name.
    tacan: tuple[int, str, str | None] | None | Unchanged = UNCHANGED
    #: Channel and name.
    icls: tuple[int, str | None] | None | Unchanged = UNCHANGED


class EditBaseComms(Command):
    """Chooses radio channels, which costs nothing."""

    permission = Permission.COMMAND_SIDE

    def __init__(self, control_point: ControlPoint, changes: BaseCommsChanges) -> None:
        self.control_point = control_point
        self.changes = changes

    @property
    def side(self) -> Player:
        return self.control_point.captured

    @property
    def target_id(self) -> UUID:
        return self.control_point.id

    def describe(self) -> str:
        return f"change the radio channels of {self.control_point}"

    def _apply(self, context: CommandContext) -> None:
        cp = self.control_point
        updates: dict[str, Any] = {}
        frequency, link4 = self.changes.frequency, self.changes.link4
        tacan, icls = self.changes.tacan, self.changes.icls
        if not isinstance(frequency, Unchanged):
            self._require(isinstance(cp, RadioFrequencyContainer))
            updates["frequency"] = frequency and check_frequency(*frequency, ANY_RADIO)
        if not isinstance(link4, Unchanged):
            self._require(isinstance(cp, Link4Container))
            updates["link4"] = link4 and check_frequency(*link4, LINK4_RANGE)
        if not isinstance(tacan, Unchanged):
            self._require(isinstance(cp, TacanContainer))
            updates["tacan"] = updates["tcn_name"] = None
            if tacan is not None:
                number, band, name = tacan
                updates["tacan"] = check_tacan(number, band)
                updates["tcn_name"] = check_beacon_name(name)
        if not isinstance(icls, Unchanged):
            self._require(isinstance(cp, ICLSContainer))
            updates["icls_channel"] = updates["icls_name"] = None
            if icls is not None:
                channel, name = icls
                if not 1 <= channel <= 20:
                    raise InvalidCommandError("ICLS channels run from 1 to 20.")
                updates["icls_channel"] = channel
                updates["icls_name"] = check_beacon_name(name)
        for attribute, value in updates.items():
            setattr(cp, attribute, value)
        context.events.update_control_point_orders(cp)

    def _require(self, supported: bool) -> None:
        if not supported:
            raise InvalidCommandError(f"{self.control_point} doesn't have that.")


def selected_units(
    control_point: ControlPoint, quantities: Mapping[str, int]
) -> dict[GroundUnitType, int]:
    """Looks up the units to be moved by their variant's name."""
    here = {unit.variant_id: unit for unit in control_point.base.armor}
    chosen = {}
    for name, quantity in quantities.items():
        if quantity == 0:
            continue
        unit = here.get(name)
        if unit is None or not (
            0 < quantity <= control_point.base.total_units_of_type(unit)
        ):
            raise InvalidCommandError(f"There aren't that many {name} here.")
        chosen[unit] = quantity
    if not chosen:
        raise InvalidCommandError("Choose what to move.")
    return chosen
