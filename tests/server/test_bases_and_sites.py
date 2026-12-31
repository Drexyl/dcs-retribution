"""The base and site windows through the API, against a real campaign."""

from __future__ import annotations

import copy
from collections.abc import Iterator
from typing import Any

import pytest

from game import Game
from game.commands.groundobjects import force_groups_for
from game.config import RUNWAY_REPAIR_COST
from game.intel.knowledge import sees_everything
from game.server.auth import AccountId
from game.server.bases.models import transfer_destinations
from game.theater import CombatStance, ControlPoint, Player, TheaterGroundObject
from .conftest import Browsers


@pytest.fixture(autouse=True)
def restored_economy(campaign: Game) -> Iterator[None]:
    """Undoes purchases, because the tests share a campaign."""
    turn = campaign.turn
    budgets = {c: c.budget for c in (campaign.blue, campaign.red)}
    armor = {
        cp: (
            copy.copy(cp.base.armor),
            copy.copy(cp.ground_unit_orders.units),
            copy.copy(cp.stances),
        )
        for cp in campaign.theater.controlpoints
    }
    aircraft = {
        s: (s.pending_deliveries, s.untasked_aircraft)
        for c in budgets
        for s in c.air_wing.iter_squadrons()
    }
    transfers = {c: list(c.transfers.pending_transfers) for c in budgets}
    yield
    campaign.turn = turn
    for c in budgets:
        for transfer in list(c.transfers.pending_transfers):
            if transfer not in transfers[c]:
                c.transfers.cancel_transfer(transfer)
        c.budget = budgets[c]
    for cp, (units, orders, stances) in armor.items():
        cp.base.armor = units
        cp.ground_unit_orders.units = orders
        cp.stances = stances
    for s, (pending, untasked) in aircraft.items():
        s.pending_deliveries, s.untasked_aircraft = pending, untasked


@pytest.fixture
def blue(browsers: Browsers) -> Any:
    return browsers.signed_in(AccountId.BLUE_COMMANDER)


@pytest.fixture
def red(browsers: Browsers) -> Any:
    return browsers.signed_in(AccountId.RED_COMMANDER)


@pytest.fixture
def admin(browsers: Browsers) -> Any:
    return browsers.signed_in(AccountId.ADMIN)


def look(client: Any, thing: ControlPoint | TheaterGroundObject) -> Any:
    kind = "bases" if isinstance(thing, ControlPoint) else "sites"
    response = client.get(f"/api/{kind}/{thing.id}")
    assert response.status_code == 200, response.text
    return response.json()


def act(
    client: Any,
    thing: ControlPoint | TheaterGroundObject,
    method: str,
    path: str,
    **body: Any,
) -> Any:
    """Changes something with the current revision."""
    kind = "bases" if isinstance(thing, ControlPoint) else "sites"
    return client.request(
        method,
        f"/api/{kind}/{thing.id}{path}",
        json=body,
        headers={"If-Match": look(client, thing)["revision"]},
    )


def base_of(game: Game, side: Player) -> ControlPoint:
    """One that can buy ground units and has somewhere to send them."""
    return next(
        cp
        for cp in game.theater.controlpoints
        if cp.captured is side
        and cp.can_deploy_ground_units
        and cp.runway_is_destroyable
        and cp.has_ground_unit_source(game)
        and transfer_destinations(cp, game)
    )


@pytest.mark.parametrize("side", [Player.BLUE, Player.RED])
def test_commanders_buy_ground_units_for_their_own_side(
    side: Player, blue: Any, red: Any, campaign: Game
) -> None:
    client, other = (blue, red) if side is Player.BLUE else (red, blue)
    base, coalition = base_of(campaign, side), campaign.coalition_for(side)
    coalition.budget = 1000
    unit = look(client, base)["management"]["ground_units"][0]
    trade = {"unit_type": unit["id"], "quantity": 3}
    assert act(client, base, "POST", "/ground-units/trade", **trade).status_code == 204

    shown = look(client, base)["management"]
    row = next(u for u in shown["ground_units"] if u["id"] == unit["id"])
    assert row["ordered"] == unit["ordered"] + 3
    assert shown["budget"] == 1000 - 3 * unit["price"]

    trade["quantity"] = -3
    assert act(client, base, "POST", "/ground-units/trade", **trade).status_code == 204
    assert coalition.budget == 1000

    revision = look(client, base)["revision"]
    refused = other.post(
        f"/api/bases/{base.id}/ground-units/trade",
        json={"unit_type": unit["id"], "quantity": 1},
        headers={"If-Match": revision},
    )
    assert refused.status_code == 403
    assert coalition.budget == 1000


def test_purchases_stop_when_the_money_runs_out(blue: Any, campaign: Game) -> None:
    base = base_of(campaign, Player.BLUE)
    campaign.blue.budget = 1000
    unit = look(blue, base)["management"]["ground_units"][0]
    campaign.blue.budget = unit["price"] * 2
    trade = {"unit_type": unit["id"], "quantity": 5}
    assert act(blue, base, "POST", "/ground-units/trade", **trade).status_code == 204
    assert campaign.blue.budget == 0
    response = act(blue, base, "POST", "/ground-units/trade", **trade)
    assert response.status_code == 400, response.text
    for quantity in (0, 1000):
        trade["quantity"] = quantity
        response = act(blue, base, "POST", "/ground-units/trade", **trade)
        assert response.status_code == 400


def test_selling_aircraft_and_changing_your_mind(blue: Any, campaign: Game) -> None:
    campaign.blue.budget = 0
    base, row = next(
        (cp, row)
        for cp in campaign.theater.controlpoints
        if cp.captured is Player.BLUE
        for row in look(blue, cp)["management"]["aircraft"]
        if row["can_sell"]
    )
    path = f"/squadrons/{row['id']}/trade"
    assert act(blue, base, "POST", path, quantity=-1).status_code == 204
    after = next(
        r for r in look(blue, base)["management"]["aircraft"] if r["id"] == row["id"]
    )
    assert after["ordered"] == row["ordered"] - 1
    assert after["can_buy"]
    assert campaign.blue.budget == row["price"]
    assert act(blue, base, "POST", path, quantity=1).status_code == 204
    assert campaign.blue.budget == 0
    assert act(blue, base, "POST", path, quantity=1).status_code == 400


def test_repairing_the_runway(blue: Any, campaign: Game) -> None:
    base = base_of(campaign, Player.BLUE)
    assert act(blue, base, "POST", "/repair-runway").status_code == 400
    base.runway_status.damage()
    try:
        campaign.blue.budget = RUNWAY_REPAIR_COST - 1
        assert act(blue, base, "POST", "/repair-runway").status_code == 400
        campaign.blue.budget = RUNWAY_REPAIR_COST
        assert (
            look(blue, base)["management"]["runway_repair_cost"] == RUNWAY_REPAIR_COST
        )
        assert act(blue, base, "POST", "/repair-runway").status_code == 204
        assert campaign.blue.budget == 0
        assert "4 turns" in look(blue, base)["details"]["runway"]
        assert look(blue, base)["management"]["runway_repair_cost"] is None
    finally:
        base.runway_status.repair()


def test_transferring_units(blue: Any, campaign: Game) -> None:
    base = base_of(campaign, Player.BLUE)
    unit = next(iter(campaign.blue.faction.ground_units))
    base.base.armor = {unit: 4}
    [destination, *_] = look(blue, base)["management"]["transfer_destinations"]
    order = {"destination_id": destination["id"], "units": {unit.variant_id: 5}}
    assert act(blue, base, "POST", "/transfers", **order).status_code == 400
    order["units"] = {unit.variant_id: 3}
    before = len(campaign.blue.transfers.pending_transfers)
    response = act(blue, base, "POST", "/transfers", **order)
    assert response.status_code == 204, response.text
    assert len(campaign.blue.transfers.pending_transfers) == before + 1
    assert base.base.total_units_of_type(unit) == 1

    enemy = base_of(campaign, Player.RED)
    order = {"destination_id": str(enemy.id), "units": {unit.variant_id: 1}}
    assert act(blue, base, "POST", "/transfers", **order).status_code == 400


def test_stances_and_radio_channels(blue: Any, campaign: Game) -> None:
    front = next(iter(campaign.theater.conflicts()))
    base, enemy = front.blue_cp, front.red_cp
    response = act(
        blue,
        base,
        "PUT",
        "/stance",
        enemy_id=str(enemy.id),
        stance=CombatStance.AGGRESSIVE.value,
    )
    assert response.status_code == 204, response.text
    [shown] = [
        f
        for f in look(blue, base)["details"]["fronts"]
        if f["enemy_id"] == str(enemy.id)
    ]
    assert shown["stance"] == CombatStance.AGGRESSIVE.value

    tacan = {"channel": 44, "band": "X", "name": "TST"}
    if look(blue, base)["comms"]["has_tacan"]:
        assert act(blue, base, "PATCH", "/comms", tacan=tacan).status_code == 204
        assert look(blue, base)["comms"]["tacan"]["channel"] == 44
        assert act(blue, base, "PATCH", "/comms", tacan=None).status_code == 204
        assert look(blue, base)["comms"]["tacan"] is None
    assert act(blue, base, "PATCH", "/comms", icls={"channel": 99}).status_code == 400


def test_enemy_bases_show_only_what_is_known(
    blue: Any, campaign: Game, browsers: Browsers
) -> None:
    hidden = 0
    for cp in campaign.theater.controlpoints:
        if cp.captured is not Player.RED:
            continue
        shown = look(blue, cp)
        assert shown["management"] is None
        assert shown["cheats"] is None
        assert shown["comms"] is None
        assert shown["flights"] == []
        assert shown["revision"] == ""
        visible = sees_everything(campaign, Player.BLUE, Player.RED)
        assert (shown["details"] is not None) == visible
        assert (shown["report"] is not None) != visible
        if visible:
            assert all(f["stance"] is None for f in shown["details"]["fronts"])
        hidden += 1
    assert hidden
    general = browsers.signed_in(AccountId.BLUE_GENERAL)
    own = look(general, base_of(campaign, Player.BLUE))
    assert own["details"] is not None
    assert own["management"] is None
    assert not own["can_edit_comms"]


def test_planned_flights_are_listed_in_order(blue: Any, campaign: Game) -> None:
    flights = [f for p in campaign.blue.ato.packages for f in p.flights]
    base = flights[0].departure
    shown = look(blue, base)["flights"]
    assert {f["id"] for f in shown} == {
        str(f.id) for f in flights if f.departure is base
    }
    times = [f["startup_time"] for f in shown]
    assert times == sorted(times)


def test_the_admin_needs_a_cheat_to_manage_red(
    admin: Any, campaign: Game, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = base_of(campaign, Player.RED)
    campaign.red.budget = 1000
    assert look(admin, base)["management"] is None
    unit = next(iter(campaign.red.faction.ground_units))
    trade = {"unit_type": unit.variant_id, "quantity": 1}
    assert act(admin, base, "POST", "/ground-units/trade", **trade).status_code == 400
    monkeypatch.setattr(campaign.settings, "enable_enemy_buy_sell", True)
    assert look(admin, base)["management"] is not None
    assert act(admin, base, "POST", "/ground-units/trade", **trade).status_code == 204


def test_cheats_follow_the_settings(
    admin: Any, campaign: Game, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = base_of(campaign, Player.BLUE)
    assert act(admin, base, "POST", "/cheats/runway").status_code == 400
    assert act(admin, base, "POST", "/cheats/capture").status_code == 400
    monkeypatch.setattr(campaign.settings, "enable_runway_state_cheat", True)
    assert act(admin, base, "POST", "/cheats/runway").status_code == 204
    assert base.runway_status.damaged
    assert act(admin, base, "POST", "/cheats/runway").status_code == 204
    assert not base.runway_status.damaged


def purchasable(game: Game, side: Player) -> TheaterGroundObject:
    return next(
        tgo
        for tgo in game.theater.ground_objects
        if tgo.control_point.captured is side
        and tgo.purchasable
        and tgo.alive_unit_count
        and any(u.unit_type is not None and u.unit_type.price for u in tgo.units)
        and force_groups_for(tgo)
    )


@pytest.fixture
def site(campaign: Game) -> Iterator[TheaterGroundObject]:
    tgo = purchasable(campaign, Player.BLUE)
    groups, heading = tgo.groups, tgo.heading
    alive = [(u, u.alive, copy.copy(u.position)) for u in tgo.units]
    yield tgo
    tgo.groups, tgo.heading = groups, heading
    for unit, was_alive, position in alive:
        unit.alive, unit.position = was_alive, position


def test_repairing_and_selling_a_site(
    blue: Any, campaign: Game, site: TheaterGroundObject
) -> None:
    unit = next(u for u in site.units if u.unit_type is not None and u.unit_type.price)
    assert unit.unit_type is not None
    price = unit.unit_type.price
    path = f"/units/{unit.id}/repair"
    assert act(blue, site, "POST", path).status_code == 400
    unit.alive = False
    [shown] = [u for u in look(blue, site)["units"] if u["id"] == unit.id]
    assert (shown["alive"], shown["repair_cost"]) == (False, price)
    campaign.blue.budget = price - 1
    assert act(blue, site, "POST", path).status_code == 400
    campaign.blue.budget = price
    assert act(blue, site, "POST", path).status_code == 204
    assert unit.alive and campaign.blue.budget == 0

    value = look(blue, site)["management"]["value"]
    assert act(blue, site, "POST", "/disband").status_code == 204
    assert campaign.blue.budget == value
    assert look(blue, site)["units"] == []
    assert act(blue, site, "POST", "/disband").status_code == 400


def test_replacing_a_site(blue: Any, campaign: Game, site: TheaterGroundObject) -> None:
    campaign.turn = max(1, campaign.turn)
    campaign.blue.budget = 5000
    offers = blue.get(f"/api/sites/{site.id}/offers").json()
    assert not offers["free"]
    group = offers["groups"][0]
    layout = group["layouts"][0]
    places = [{"unit": 0, "amount": p["max_amount"]} for p in layout["places"]]
    cost = sum(p["choices"][0]["price"] * p["max_amount"] for p in layout["places"])
    order = {"group": group["name"], "layout": layout["name"], "places": places}

    too_many = copy.deepcopy(order)
    too_many["places"][0]["amount"] += 1
    assert act(blue, site, "POST", "/buy", **too_many).status_code == 400
    short = {**order, "places": places[1:]}
    assert act(blue, site, "POST", "/buy", **short).status_code == 400
    nothing = {**order, "places": [{"unit": 0, "amount": 0} for _ in places]}
    assert act(blue, site, "POST", "/buy", **nothing).status_code == 400
    assert campaign.blue.budget == 5000

    response = act(blue, site, "POST", "/buy", **order)
    assert response.status_code == 204, response.text
    assert campaign.blue.budget == 5000 - cost + offers["trade_in"]
    assert len(look(blue, site)["units"]) == sum(p["amount"] for p in places)


def test_turning_and_hiding_a_site(
    blue: Any, red: Any, browsers: Browsers, site: TheaterGroundObject
) -> None:
    assert act(blue, site, "PATCH", "", heading=90).status_code == 204
    assert act(blue, site, "PATCH", "", hide_on_mfd=True).status_code == 204
    shown = look(blue, site)["arrangement"]
    assert (shown["heading"], shown["hide_on_mfd"]) == (90, True)
    assert act(blue, site, "PATCH", "", hide_on_mfd=False).status_code == 204
    assert act(blue, site, "PATCH", "", heading=360).status_code == 400

    general = browsers.signed_in(AccountId.BLUE_GENERAL)
    assert general.get(f"/api/sites/{site.id}/offers").status_code == 403
    revision = look(blue, site)["revision"]
    for client in (general, red):
        response = client.patch(
            f"/api/sites/{site.id}",
            json={"heading": 10},
            headers={"If-Match": revision},
        )
        assert response.status_code in (403, 404)
    assert site.heading.degrees == 90


def test_unknown_units(blue: Any) -> None:
    for path in ("info", "banner"):
        response = blue.get(
            f"/api/units/{path}", params={"kind": "aircraft", "name": "../nothing"}
        )
        assert response.status_code == 404
