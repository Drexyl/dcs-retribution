"""Squadrons, transfers, factions and reports through the API."""

from __future__ import annotations

import copy
from collections.abc import Iterator
from typing import Any

import pytest

from game import Game, persistency
from game.server.auth import AccountId
from game.server.bases.models import transfer_destinations
from game.settings.settings import FogOfWar
from game.squadrons import Squadron
from game.squadrons.relocation import destinations_for
from game.theater import Player
from game.transfers import TransferOrder
from .conftest import Browsers
from .test_bases_and_sites import act as act_on_base
from .test_bases_and_sites import base_of, restored_economy  # noqa: F401


@pytest.fixture
def blue(browsers: Browsers) -> Any:
    return browsers.signed_in(AccountId.BLUE_COMMANDER)


@pytest.fixture
def red(browsers: Browsers) -> Any:
    return browsers.signed_in(AccountId.RED_COMMANDER)


@pytest.fixture
def admin(browsers: Browsers) -> Any:
    return browsers.signed_in(AccountId.ADMIN)


@pytest.fixture
def adjustable(campaign: Game) -> Iterator[Game]:
    """Puts squadrons and the plan back, because the tests share a campaign."""
    settings, coalition = campaign.settings, campaign.blue
    squadrons = copy.copy(coalition.air_wing.squadrons)
    packages = list(coalition.ato.packages)
    defs = [d for ds in coalition.air_wing.squadron_defs.values() for d in ds]
    claimed = [d.claimed for d in defs]
    fields = {s: dict(s.__dict__) for s in coalition.air_wing.iter_squadrons()}
    before = settings.enable_air_wing_adjustments
    settings.enable_air_wing_adjustments = True
    yield campaign
    settings.enable_air_wing_adjustments = before
    coalition.air_wing.squadrons = squadrons
    coalition.ato.packages[:] = packages
    for squadron_def, was in zip(defs, claimed):
        squadron_def.claimed = was
    for squadron, values in fields.items():
        squadron.__dict__.clear()
        squadron.__dict__.update(values)


def look(client: Any, squadron: Squadron) -> Any:
    response = client.get(f"/api/air-wing/squadrons/{squadron.id}")
    assert response.status_code == 200, response.text
    return response.json()


def act(client: Any, squadron: Squadron, method: str, path: str, **body: Any) -> Any:
    return client.request(
        method,
        f"/api/air-wing/squadrons/{squadron.id}{path}",
        json=body,
        headers={"If-Match": look(client, squadron)["revision"]},
    )


def with_turn(game: Game) -> dict[str, str]:
    return {"If-Match": str(game.turn)}


def some_squadron(game: Game, side: Player) -> Squadron:
    squadrons = game.coalition_for(side).air_wing.iter_squadrons()
    return next(s for s in squadrons if s.aircraft.flyable and s.current_roster)


@pytest.mark.parametrize("side", [Player.BLUE, Player.RED])
def test_sides_only_see_their_own_air_wing(
    side: Player, blue: Any, red: Any, campaign: Game
) -> None:
    client, other = (blue, red) if side is Player.BLUE else (red, blue)
    wing = client.get("/api/air-wing/", params={"side": side.value}).json()
    squadrons = list(campaign.coalition_for(side).air_wing.iter_squadrons())
    assert {s["id"] for s in wing["squadrons"]} == {str(s.id) for s in squadrons}
    assert not wing["can_configure"]
    for squadron in squadrons:
        look(client, squadron)
    params = {"side": side.value}
    for path in ("air-wing/", "transfers/", "factions/current"):
        assert other.get(f"/api/{path}", params=params).status_code == 403
    path = f"/api/air-wing/squadrons/{squadrons[0].id}"
    assert other.get(path).status_code == 404


def test_neutral_is_not_a_side(admin: Any) -> None:
    for path in ("air-wing/", "transfers/", "factions/current", "reports/side"):
        response = admin.get(f"/api/{path}", params={"side": "Neutral"})
        assert response.status_code == 403


def test_changing_a_squadron(blue: Any, adjustable: Game) -> None:
    squadron = some_squadron(adjustable, Player.BLUE)
    tasks = [t["task"] for t in look(blue, squadron)["tasks"]]
    changed = act(
        blue, squadron, "PATCH", "", primary_task=tasks[-1], auto_tasks=[tasks[0]]
    )
    assert changed.status_code == 204, changed.text
    assert squadron.primary_task.value == tasks[-1]
    assert [t.value for t in squadron.auto_assignable_mission_types] == [tasks[0]]

    wrong = act(
        blue,
        squadron,
        "PATCH",
        "",
        auto_tasks=[],
        livery={"livery": "no such livery"},
    )
    assert wrong.status_code == 400
    assert len(squadron.auto_assignable_mission_types) == 1


def test_an_outdated_change_is_refused(blue: Any, adjustable: Game) -> None:
    squadron = some_squadron(adjustable, Player.BLUE)
    old = look(blue, squadron)["revision"]
    assert act(blue, squadron, "PATCH", "", auto_tasks=[]).status_code == 204
    response = blue.patch(
        f"/api/air-wing/squadrons/{squadron.id}",
        json={"auto_tasks": []},
        headers={"If-Match": old},
    )
    assert response.status_code == 409


def test_pilots(blue: Any, adjustable: Game) -> None:
    squadron = some_squadron(adjustable, Player.BLUE)
    pilot = squadron.current_roster[0]
    before = dict(pilot.__dict__)
    try:
        changes: dict[str, Any] = {"name": " Ace ", "player": True, "on_leave": True}
        response = act(blue, squadron, "PATCH", "/pilots/0", **changes)
        assert response.status_code == 204, response.text
        assert (pilot.name, pilot.player, pilot.on_leave) == ("Ace", True, True)
        shown = look(blue, squadron)["pilots"][0]
        assert (shown["name"], shown["on_leave"]) == ("Ace", True)
        assert act(blue, squadron, "PATCH", "/pilots/0", name=" ").status_code == 400
        assert act(blue, squadron, "PATCH", "/pilots/999").status_code == 404
        assert act(blue, squadron, "PATCH", "/pilots/-1").status_code == 404
        back = act(blue, squadron, "PATCH", "/pilots/0", on_leave=False)
        assert back.status_code == 204, back.text
    finally:
        pilot.__dict__.update(before)


def test_moving_a_squadron(blue: Any, adjustable: Game) -> None:
    squadron, choice = next(
        (s, d)
        for s in adjustable.blue.air_wing.iter_squadrons()
        for d in destinations_for(s)
        if d.is_possible
    )
    response = act(
        blue, squadron, "PUT", "/destination", destination_id=str(choice.base.id)
    )
    assert response.status_code == 204, response.text
    assert squadron.destination is choice.base
    assert look(blue, squadron)["destination_id"] == str(choice.base.id)
    response = act(blue, squadron, "PUT", "/destination", destination_id=None)
    assert response.status_code == 204, response.text
    assert squadron.destination is None


def test_cancelling_a_transfer(blue: Any, red: Any, campaign: Game) -> None:
    base = base_of(campaign, Player.BLUE)
    unit = next(iter(campaign.blue.faction.frontline_units))
    base.base.armor[unit] = base.base.armor.get(unit, 0) + 3
    before = base.base.armor[unit]
    response = act_on_base(
        blue,
        base,
        "POST",
        "/transfers",
        destination_id=str(transfer_destinations(base, campaign)[0].id),
        airlift=False,
        units={unit.variant_id: 2},
    )
    assert response.status_code == 204, response.text
    shown = blue.get("/api/transfers/", params={"side": "Blue"}).json()
    transfer = next(t for t in shown if t["size"] == 2)
    path = f"/api/transfers/{transfer['id']}/cancel"
    assert red.post(path, headers=with_turn(campaign)).status_code == 404
    assert blue.post(path, headers=with_turn(campaign)).status_code == 204
    assert base.base.armor[unit] == before
    assert blue.post(path, headers=with_turn(campaign)).status_code == 404


def test_transfers_in_old_saves_get_an_id() -> None:
    transfer = TransferOrder.__new__(TransferOrder)
    transfer.__setstate__({"units": {}})
    assert transfer.id is not None


def test_reports_follow_the_fog_of_war(blue: Any, admin: Any, campaign: Game) -> None:
    settings = campaign.settings
    before = settings.fog_of_war, settings.enemy_strength_visible
    try:
        settings.fog_of_war = FogOfWar.FULL
        settings.enemy_strength_visible = False
        own = blue.get("/api/reports/side", params={"side": "Blue"})
        assert own.status_code == 200
        assert own.json()["aircraft"]
        enemy = {"side": "Red"}
        assert blue.get("/api/reports/side", params=enemy).status_code == 403
        assert admin.get("/api/reports/side", params=enemy).status_code == 200
        looking = {**enemy, "as_enemy": True}
        assert admin.get("/api/reports/side", params=looking).status_code == 403
        settings.enemy_strength_visible = True
        assert blue.get("/api/reports/side", params=enemy).status_code == 200
    finally:
        settings.fog_of_war, settings.enemy_strength_visible = before


def test_editing_a_faction(admin: Any, blue: Any, campaign: Game) -> None:
    faction = campaign.blue.faction
    before = {
        k: copy.copy(v) for k, v in faction.__dict__.items() if k != "all_aircrafts"
    }
    armed_forces = campaign.blue.armed_forces
    headers = with_turn(campaign)

    def edit(client: Any, **change: Any) -> Any:
        body = {"side": "Blue", **change}
        return client.patch("/api/factions/current", json=body, headers=headers)

    try:
        shown = admin.get("/api/factions/current", params={"side": "Blue"}).json()
        for category in shown["categories"]:
            if not category["addable"]:
                assert category["title"] == "Missiles"
                continue
            unit = {
                "category": category["category"],
                "id": category["addable"][0]["id"],
            }
            assert edit(blue, add=unit).status_code == 403
            response = edit(admin, add=unit)
            assert response.status_code == 204, response.text
            response = edit(admin, remove=unit)
            assert response.status_code == 204, response.text
        flown = next(iter(campaign.blue.air_wing.squadrons))
        used = {"category": "aircraft", "id": flown.variant_id}
        refused = edit(admin, remove=used)
        assert refused.status_code == 400
        assert "in use" in refused.json()["detail"]
        assert edit(admin, doctrine="nonsense").status_code == 400
        assert not blue.get("/api/factions/current", params={"side": "Blue"}).json()[
            "categories"
        ][0]["addable"]
    finally:
        faction.__dict__.clear()
        faction.__dict__.update(before)
        campaign.blue.armed_forces = armed_forces


def setup_of(admin: Any) -> Any:
    response = admin.get("/api/air-wing/setup", params={"side": "Blue"})
    assert response.status_code == 200, response.text
    return response.json()


def test_configuring_the_air_wing(admin: Any, adjustable: Game) -> None:
    setup = setup_of(admin)
    before = setup["squadrons"]
    plans = copy.deepcopy(before)
    removed = plans.pop()
    plans[0]["name"] = "Renamed"
    aircraft = next(a for a in setup["aircraft"] if a["can_be_added"] and a["bases"])
    plans.append(
        {
            **plans[0],
            "id": None,
            "aircraft": aircraft["id"],
            "name": "Added",
            "livery": None,
            "use_livery_set": False,
            "primary_task": aircraft["tasks"][0],
            "auto_tasks": aircraft["tasks"],
            "base_id": aircraft["bases"][0]["id"],
            "players": [],
        }
    )
    body = {"side": "Blue", "squadrons": plans, "before": before}
    response = admin.put(
        "/api/air-wing/setup", json=body, headers=with_turn(adjustable)
    )
    assert response.status_code == 204, response.text
    squadrons = {s.name: s for s in adjustable.blue.air_wing.iter_squadrons()}
    assert {"Renamed", "Added"} <= squadrons.keys()
    assert str(squadrons["Renamed"].id) == plans[0]["id"]
    assert removed["id"] not in {str(s.id) for s in squadrons.values()}

    # Somebody who still sees the old air wing can't undo that by accident.
    late = {"side": "Blue", "squadrons": before, "before": before}
    response = admin.put(
        "/api/air-wing/setup", json=late, headers=with_turn(adjustable)
    )
    assert response.status_code == 409
    assert "Added" in {s.name for s in adjustable.blue.air_wing.iter_squadrons()}


def test_a_bad_air_wing_changes_nothing(admin: Any, adjustable: Game) -> None:
    before = [s.id for s in adjustable.blue.air_wing.iter_squadrons()]
    current = setup_of(admin)["squadrons"]
    plans = copy.deepcopy(current)
    plans.pop()
    plans[-1]["max_size"] = -5
    response = admin.put(
        "/api/air-wing/setup",
        json={"side": "Blue", "squadrons": plans, "before": current},
        headers=with_turn(adjustable),
    )
    assert response.status_code == 400
    assert [s.id for s in adjustable.blue.air_wing.iter_squadrons()] == before


def test_saving_and_loading_an_air_wing(admin: Any, adjustable: Game) -> None:
    before = [s.id for s in adjustable.blue.air_wing.iter_squadrons()]
    plans = setup_of(admin)["squadrons"]
    body = {"side": "Blue", "squadrons": plans, "name": "My wing"}
    headers = with_turn(adjustable)
    response = admin.post("/api/air-wing/files", json=body, headers=headers)
    assert response.status_code == 204, response.text
    assert admin.get("/api/air-wing/files").json() == ["My wing"]

    loaded = admin.post(
        "/api/air-wing/files/My wing/load", params={"side": "Blue"}, headers=headers
    )
    assert loaded.status_code == 200, loaded.text
    kind = lambda p: (p["aircraft"], p["base_id"], p["max_size"], p["primary_task"])
    assert sorted(map(kind, loaded.json())) == sorted(map(kind, plans))
    assert [s.id for s in adjustable.blue.air_wing.iter_squadrons()] == before

    for name in ("..", "../saves", "a/b", "C:x", "nul\x00"):
        body["name"] = name
        response = admin.post("/api/air-wing/files", json=body, headers=headers)
        assert response.status_code == 400
    assert [p.name for p in persistency.airwing_dir().iterdir()] == ["My wing.yaml"]
