from __future__ import annotations

from types import SimpleNamespace
import typing
from typing import Any, cast
from unittest.mock import MagicMock

import pytest
from dcs.mapping import Point

from game.dcs.groundunittype import GroundUnitType
from game.purchaseadapter import GroundUnitPurchaseAdapter, TransactionError
from game.sim import GameUpdateEvents
from game.theater.base import Base
from game.theater.player import Player
from game.transfers import (
    AirliftPlanner,
    MultiGroupTransport,
    PendingTransfers,
    TransferOrder,
)


def test_red_ground_sale_is_available_only_when_cheat_is_enabled() -> None:
    unit_type = cast(Any, MagicMock())
    unit_type.price = 5
    base = Base()
    base.commission_units({unit_type: 2})
    control_point = SimpleNamespace(base=base, captured=Player.RED)
    coalition = SimpleNamespace(player=Player.RED, budget=10)
    game = SimpleNamespace(settings=SimpleNamespace(enable_enemy_buy_sell=False))

    disabled = cast(
        Any,
        GroundUnitPurchaseAdapter(
            cast(Any, control_point), cast(Any, coalition), cast(Any, game)
        ),
    )
    assert disabled.can_sell(unit_type) is False

    game.settings.enable_enemy_buy_sell = True
    enabled = cast(
        Any,
        GroundUnitPurchaseAdapter(
            cast(Any, control_point), cast(Any, coalition), cast(Any, game)
        ),
    )

    assert enabled.can_sell(unit_type) is True


def _ground_purchase_fixture() -> tuple[Any, GroundUnitType, Any]:
    unit_type = cast(GroundUnitType, MagicMock(price=5, display_name="Tank"))
    orders = SimpleNamespace(_pending=0)
    orders.pending_orders = lambda _unit_type: orders._pending
    orders.order = lambda _units: setattr(orders, "_pending", orders._pending + 1)
    orders.sell = lambda _units: setattr(orders, "_pending", orders._pending - 1)
    cp = SimpleNamespace(
        captured=Player.BLUE,
        ground_unit_orders=orders,
        base=SimpleNamespace(total_units_of_type=lambda _unit_type: 0),
        has_ground_unit_source=lambda _game: True,
    )
    coalition: Any = SimpleNamespace(
        budget=100,
        adjust_budget=lambda amount: setattr(
            coalition, "budget", coalition.budget + amount
        ),
    )
    game = SimpleNamespace(
        settings=SimpleNamespace(enable_enemy_buy_sell=False),
        refresh_motorpools=lambda *cps, events: events.update_motorpools_at(*cps),
    )
    adapter = GroundUnitPurchaseAdapter(
        cast(Any, cp),
        cast(Any, coalition),
        cast(Any, game),
    )
    return cp, unit_type, adapter


def test_ground_purchase_authorization_is_live_and_owner_based() -> None:
    """Ground purchases follow the current owner and RED's live setting."""
    cp, unit_type, adapter = _ground_purchase_fixture()
    cp.captured = Player.RED

    assert not adapter.can_buy(unit_type)
    with pytest.raises(TransactionError):
        adapter.buy(unit_type, 1)
    assert cp.ground_unit_orders.pending_orders(unit_type) == 0

    adapter.game.settings.enable_enemy_buy_sell = True
    assert adapter.can_buy(unit_type)
    adapter.buy(unit_type, 1)
    assert cp.ground_unit_orders.pending_orders(unit_type) == 1

    adapter.game.settings.enable_enemy_buy_sell = False
    with pytest.raises(TransactionError):
        adapter.sell(unit_type, 1)
    assert cp.ground_unit_orders.pending_orders(unit_type) == 1


def test_ground_purchase_direct_neutral_calls_are_denied() -> None:
    """Neutral owners cannot buy or cancel ground-unit orders directly."""
    cp, unit_type, adapter = _ground_purchase_fixture()
    cp.captured = Player.NEUTRAL
    cp.ground_unit_orders.order({unit_type: 1})

    assert not adapter.can_buy(unit_type)
    assert not adapter.can_sell(unit_type)
    assert not adapter.can_sell_or_cancel(unit_type)
    with pytest.raises(TransactionError):
        adapter.buy(unit_type, 1)
    with pytest.raises(TransactionError):
        adapter.sell(unit_type, 1)
    assert cp.ground_unit_orders.pending_orders(unit_type) == 1


def test_transfer_owner_survives_origin_capture_and_split() -> None:
    origin = SimpleNamespace(
        name="Alpha", captured=Player.BLUE, base=Base(), position=object()
    )
    destination = SimpleNamespace(
        name="Bravo", captured=Player.BLUE, base=Base(), position=object()
    )
    unit_type = cast(Any, object())
    pending = PendingTransfers(cast(Any, SimpleNamespace()), Player.BLUE)
    transfer = TransferOrder(
        cast(Any, origin), cast(Any, destination), {unit_type: 2}, player=Player.BLUE
    )
    transport = MultiGroupTransport("Convoy", cast(Any, origin), cast(Any, destination))
    transport.add_units(transfer)

    origin.captured = Player.RED

    assert transfer.player is Player.BLUE
    assert transport.player_owned is Player.BLUE
    pending.pending_transfers.append(transfer)
    assert pending.split_transfer(transfer, 1).player is Player.BLUE


def test_transport_rejects_mixed_owner_transfer_without_mutating() -> None:
    origin = cast(Any, SimpleNamespace(position=object()))
    destination = cast(Any, SimpleNamespace(position=object()))
    blue_transfer = TransferOrder(origin, destination, {}, player=Player.BLUE)
    red_transfer = TransferOrder(origin, destination, {}, player=Player.RED)
    transport = MultiGroupTransport("Convoy", origin, destination)
    transport.add_units(blue_transfer)

    with pytest.raises(ValueError, match="ownership"):
        transport.add_units(red_transfer)

    assert transport.transfers == [blue_transfer]
    assert blue_transfer.transport is transport
    assert red_transfer.transport is None


@typing.no_type_check
def test_transfer_routing_uses_owner_after_origin_is_captured() -> None:
    origin = cast(
        Any,
        SimpleNamespace(name="Origin", captured=Player.RED, position=object()),
    )
    destination = cast(
        Any,
        SimpleNamespace(name="Destination", captured=Player.BLUE, position=object()),
    )
    blue_network = object()
    red_network = object()
    game = SimpleNamespace(
        transit_network_for=lambda player: (
            blue_network if player is Player.BLUE else red_network
        )
    )
    pending = PendingTransfers(cast(Any, game), Player.BLUE)
    transfer = TransferOrder(origin, destination, {}, player=Player.BLUE)

    assert pending.network is blue_network


@typing.no_type_check
def test_transport_identity_uses_contained_transfer_owner_after_capture() -> None:
    blue_coalition = object()
    game = SimpleNamespace(
        coalition_for=lambda player: (
            blue_coalition if player is Player.BLUE else object()
        )
    )
    origin = cast(
        Any,
        SimpleNamespace(
            captured=Player.BLUE,
            position=object(),
            coalition=SimpleNamespace(game=game),
        ),
    )
    destination = cast(Any, SimpleNamespace(position=object()))
    transfer = TransferOrder(origin, destination, {}, player=Player.BLUE)
    convoy = MultiGroupTransport("Convoy", origin, destination)
    convoy.add_units(transfer)

    origin.captured = Player.RED

    assert convoy.is_friendly(Player.BLUE)
    assert convoy.coalition is blue_coalition


def test_airlift_rejects_helicopter_when_pickup_to_drop_off_exceeds_range() -> None:
    max_range = AirliftPlanner.HELO_MAX_RANGE.meters
    home = Point(0, 0, None)  # type: ignore[arg-type]
    pickup = Point(-0.6 * max_range, 0, None)  # type: ignore[arg-type]
    drop_off = Point(0.6 * max_range, 0, None)  # type: ignore[arg-type]
    transfer = cast(
        Any,
        SimpleNamespace(
            origin=SimpleNamespace(can_operate=lambda _unit_type: True),
            player=Player.BLUE,
            position=SimpleNamespace(position=pickup),
        ),
    )
    next_stop = cast(
        Any,
        SimpleNamespace(
            can_operate=lambda _unit_type: True,
            position=drop_off,
        ),
    )
    planner = object.__new__(AirliftPlanner)
    planner.transfer = transfer
    planner.next_stop = next_stop
    helicopter = cast(
        Any,
        SimpleNamespace(
            capable_of=lambda _task: True,
            dcs_unit_type=SimpleNamespace(helicopter=True),
        ),
    )
    airfield = cast(Any, SimpleNamespace(position=home))

    assert not planner.compatible_with_mission(helicopter, airfield)


def _cancel_test_point(name: str, captured: Player) -> Any:
    point = SimpleNamespace(
        name=name, captured=captured, base=Base(), position=object()
    )
    point.is_friendly = lambda player: point.captured == player
    return point


@typing.no_type_check
def test_cancel_refunds_multi_hop_transfer_at_origin() -> None:
    unit_type = cast(Any, object())
    origin = _cancel_test_point("Origin", Player.BLUE)
    stop = _cancel_test_point("Stop", Player.BLUE)
    destination = _cancel_test_point("Destination", Player.BLUE)
    pending = PendingTransfers(cast(Any, SimpleNamespace()), Player.BLUE)
    transfer = TransferOrder(origin, destination, {unit_type: 2}, player=Player.BLUE)
    pending.pending_transfers.append(transfer)
    transfer.position = stop

    pending.cancel_transfer(transfer, GameUpdateEvents())

    assert origin.base.total_units_of_type(unit_type) == 2
    assert stop.base.total_units_of_type(unit_type) == 0
    assert pending.pending_transfers == []


@typing.no_type_check
def test_cancel_after_origin_capture_halts_units_instead_of_refunding_enemy() -> None:
    unit_type = cast(Any, object())
    origin = _cancel_test_point("Origin", Player.RED)
    stop = _cancel_test_point("Stop", Player.RED)
    destination = _cancel_test_point("Destination", Player.RED)
    pending = PendingTransfers(cast(Any, SimpleNamespace()), Player.RED)
    transfer = TransferOrder(origin, destination, {unit_type: 1}, player=Player.RED)
    pending.pending_transfers.append(transfer)
    transfer.position = stop
    origin.captured = Player.BLUE

    pending.cancel_transfer(transfer, GameUpdateEvents())

    assert origin.base.total_units_of_type(unit_type) == 0
    assert stop.base.total_units_of_type(unit_type) == 1


@typing.no_type_check
def test_cancel_at_captured_origin_does_not_hand_units_to_enemy() -> None:
    unit_type = cast(Any, object())
    origin = _cancel_test_point("Origin", Player.RED)
    destination = _cancel_test_point("Destination", Player.RED)
    pending = PendingTransfers(cast(Any, SimpleNamespace()), Player.RED)
    transfer = TransferOrder(origin, destination, {unit_type: 1}, player=Player.RED)
    pending.pending_transfers.append(transfer)
    origin.captured = Player.BLUE

    pending.cancel_transfer(transfer, GameUpdateEvents())

    assert origin.base.total_units_of_type(unit_type) == 0
    assert transfer.units == {}


def _transport_test_points() -> tuple[Any, Any]:
    origin = cast(
        Any, SimpleNamespace(name="Origin", captured=Player.RED, position=object())
    )
    destination = cast(Any, SimpleNamespace(name="Destination", position=object()))
    return origin, destination


def test_emptied_transport_keeps_owner_of_its_last_transfer() -> None:
    origin, destination = _transport_test_points()
    transfer = TransferOrder(origin, destination, {}, player=Player.RED)
    convoy = MultiGroupTransport("Convoy", origin, destination)
    convoy.add_units(transfer)
    convoy.remove_units(transfer)
    origin.captured = Player.BLUE

    assert convoy.player_owned is Player.RED
    assert convoy.is_friendly(Player.RED)


def test_emptied_transport_from_old_save_falls_back_to_origin_owner() -> None:
    origin, destination = _transport_test_points()
    convoy = MultiGroupTransport("Convoy", origin, destination)
    del convoy.owner

    assert convoy.player_owned is Player.RED


def test_split_transfer_stays_at_current_position() -> None:
    unit_type = cast(Any, object())
    origin, destination = _transport_test_points()
    stop = cast(Any, SimpleNamespace(name="Stop", position=object()))
    pending = PendingTransfers(cast(Any, SimpleNamespace()), Player.RED)
    transfer = TransferOrder(origin, destination, {unit_type: 4}, player=Player.RED)
    transfer.position = stop

    split = pending.split_transfer(transfer, 2)

    assert split.position is stop


@pytest.mark.parametrize(
    "player, cheat, automate_blue, automate_opfor, expected",
    [
        (Player.BLUE, True, True, False, True),
        (Player.BLUE, True, False, True, False),
        (Player.RED, False, True, False, True),
        (Player.RED, True, True, True, True),
        (Player.RED, True, True, False, False),
    ],
)
def test_front_line_stance_automation_respects_opfor_setting(
    player: Player,
    cheat: bool,
    automate_blue: bool,
    automate_opfor: bool,
    expected: bool,
) -> None:
    from game.commander.tasks.frontlinestancetask import FrontLineStanceTask

    state = SimpleNamespace(
        context=SimpleNamespace(
            coalition=SimpleNamespace(player=player),
            settings=SimpleNamespace(
                enable_enemy_buy_sell=cheat,
                automate_front_line_stance=automate_blue,
                automate_opfor_front_line_stance=automate_opfor,
            ),
        )
    )

    assert FrontLineStanceTask.management_allowed(cast(Any, state)) is expected
