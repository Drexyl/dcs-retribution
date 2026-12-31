"""Setting up a campaign while another one is open."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import fields
from pathlib import Path
from typing import Any

import pytest
from dcs.cloud_presets import CLOUD_PRESETS
from starlette.testclient import TestClient

from game import Game, naming, persistency
from game.ato.closestairfields import ObjectiveDistanceCache
from game.campaignhost import newgame
from game.campaignhost.newgame import MODS
from game.campaignloader.campaign import Campaign
from game.commands.errors import InvalidCommandError
from game.factions import FACTIONS
from game.plugins import LuaPluginManager
from game.server.auth import AccountId
from game.theater import Player
from game.theater.start_generator import ModSettings
from pydcs_extensions import BanditClouds
from .conftest import Browsers, FakeOwner

URL = "/api/new-game"
CAMPAIGNS = ("black_sea", "caen_to_evreux")


def ok(response: Any) -> Any:
    assert response.status_code in (200, 204), response.text
    return response.json() if response.content else None


@pytest.fixture
def admin(
    campaign: Game,
    owner: FakeOwner,
    browsers: Browsers,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[TestClient]:
    # Reading all of them takes several seconds.
    chosen = {
        newgame.campaign_id(c): c
        for c in (
            Campaign.from_file(Path(f"resources/campaigns/{name}.yaml"))
            for name in CAMPAIGNS
        )
    }
    monkeypatch.setattr("game.campaignhost.host.load_campaigns", lambda: dict(chosen))
    client = browsers.signed_in(AccountId.ADMIN)
    ok(client.post(URL))
    yield client
    campaign.on_load()


def test_every_mod_can_be_chosen() -> None:
    assert set(MODS) == {f.name for f in fields(ModSettings)}


def test_every_campaign_can_be_listed(campaign: Game) -> None:
    from game.server.newgame.models import CampaignJs

    campaigns = newgame.load_campaigns()
    assert len(campaigns) > 60
    for identifier, found in campaigns.items():
        shown = CampaignJs.of(identifier, found)
        assert "<p>" not in shown.description
        assert found.fallback_icon_path.is_file(), found.name


def test_choices(admin: TestClient, owner: FakeOwner) -> None:
    listed = ok(admin.get(f"{URL}/campaigns"))
    assert {c["id"] for c in listed} == {f"app-{n}.yaml" for n in CAMPAIGNS}
    ok(admin.patch(URL, json={"campaign_id": "app-black_sea.yaml"}))
    draft = owner.draft
    assert draft is not None
    recommended = draft.campaign
    before = ok(admin.get(URL))
    assert not before["generated"]
    assert before["options"]["player_money"] == recommended.recommended_player_money
    names = {f["side"]: f["faction"]["name"] for f in before["factions"]}

    ok(admin.patch(URL, json={"options": {"inverted": True, "player_money": 1234}}))
    after = ok(admin.get(URL))
    assert {f["side"]: f["faction"]["name"] for f in after["factions"]} == {
        "Blue": names["Red"],
        "Red": names["Blue"],
    }
    assert after["options"]["player_money"] == 1234
    assert after["options"]["no_lha"] == before["options"]["no_lha"]

    ok(admin.patch(URL, json={"mod": "high_digit_sams", "use_mod": True}))
    ok(admin.patch(URL, json={"mod": "high_digit_sams_ultimate", "use_mod": True}))
    used = {m["id"] for m in ok(admin.get(URL))["mods"] if m["used"]}
    assert "high_digit_sams_ultimate" in used
    assert "high_digit_sams" not in used

    ok(admin.patch(URL, json={"start_date": "1985-06-01"}))
    assert ok(admin.get(URL))["start_date"] == "1985-06-01"

    for bad in (
        {"campaign_id": "../x"},
        {"mod": "__class__"},
        {"options": {"player_money": 5001}},
        {"options": {"enemy_money": -1}},
    ):
        assert admin.patch(URL, json=bad).status_code == 400, bad

    picture = admin.get(f"{URL}/campaigns/app-black_sea.yaml/picture")
    assert picture.headers["content-type"].startswith("image/")
    assert admin.get(f"{URL}/campaigns/nope/picture").status_code == 404

    ok(admin.delete(URL))
    assert owner.draft is None
    assert admin.get(URL).status_code == 404


def test_factions_are_copies(admin: TestClient, owner: FakeOwner) -> None:
    ok(admin.put(f"{URL}/factions/Blue", json={"name": "USA 2005"}))
    draft = owner.draft
    assert draft is not None
    faction = draft.factions[Player.BLUE]
    [aircraft, *_] = ok(admin.get(URL))["factions"][0]["faction"]["categories"]
    item = aircraft["items"][0]
    body = {"remove": {"category": aircraft["category"], "id": item["id"]}}
    ok(admin.patch(f"{URL}/factions/Blue", json=body))
    [aircraft, *_] = ok(admin.get(URL))["factions"][0]["faction"]["categories"]
    assert item not in aircraft["items"]
    assert len(faction.aircraft) == len(FACTIONS["USA 2005"].aircraft) - 1

    save = {"name": "Test side", "description": "Mine", "authors": "Me"}
    ok(admin.post(f"{URL}/factions/Blue/save", json=save))
    path = persistency.factions_dir() / "Test side.json"
    try:
        assert path.exists()
        assert "Test side" in ok(admin.get(URL))["faction_names"]
        ok(admin.put(f"{URL}/factions/Red", json={"name": "Test side"}))
        assert draft.factions[Player.RED].aircraft == faction.aircraft
    finally:
        path.unlink()
        del FACTIONS.factions["Test side"]
    assert (
        admin.put(f"{URL}/factions/Red", json={"name": "Atlantis"}).status_code == 400
    )
    assert (
        admin.put(f"{URL}/factions/Neutral", json={"name": "USA 2005"}).status_code
        == 400
    )


def test_settings_leave_the_open_campaign_alone(
    admin: TestClient, owner: FakeOwner, campaign: Game
) -> None:
    LuaPluginManager.load_settings(campaign.settings)
    draft = owner.draft
    assert draft is not None
    before = dict(campaign.settings.plugins)
    settings = ok(admin.get(f"{URL}/settings"))
    plugin = settings["plugins"][0]
    body = {"id": plugin["id"], "value": not plugin["enabled"], "plugin": True}
    ok(admin.patch(f"{URL}/settings", json=body))
    assert draft.settings.plugins[plugin["id"]] is not plugin["enabled"]
    assert campaign.settings.plugins == before
    assert all(
        p.settings is campaign.settings
        for p in LuaPluginManager.plugins()
        if hasattr(p, "settings")
    )

    ok(admin.post(f"{URL}/settings/save", json={"name": "new"}))
    ok(admin.post(f"{URL}/settings/defaults"))
    assert draft.settings.plugins[plugin["id"]] is plugin["enabled"]
    ok(admin.post(f"{URL}/settings/load", json={"name": "new"}))
    assert draft.settings.plugins[plugin["id"]] is not plugin["enabled"]
    (persistency.settings_dir() / "new.zip").unlink()


def test_generating(admin: TestClient, owner: FakeOwner, campaign: Game) -> None:
    ok(admin.patch(URL, json={"campaign_id": "app-black_sea.yaml"}))
    naming.namegen.convoy_number = 5
    names = naming.namegen.state()
    assert admin.get(f"{URL}/air-wing?side=Blue").status_code == 400
    ok(admin.post(f"{URL}/generate"))
    draft = owner.draft
    assert draft is not None
    generated = draft.game
    assert generated is not None
    assert ObjectiveDistanceCache.theater is generated.theater
    # The open campaign waits, but can still be looked at.
    assert owner.game is campaign
    overview = ok(admin.get("/api/overview"))
    assert overview["locked"] and not overview["in_mission"]
    turn = {"turn": campaign.turn}
    assert admin.post("/api/host/pass-turn", json=turn).status_code == 503
    late = admin.patch(URL, json={"mod": "hercules", "use_mod": True})
    assert late.status_code == 400

    # Going back frees it.
    ok(admin.post(f"{URL}/back"))
    assert owner.locked() is None
    # A convoy that is under way keeps its name to itself.
    assert naming.namegen.state() == names
    assert ObjectiveDistanceCache.theater is campaign.theater
    ok(admin.post(f"{URL}/generate"))
    generated = draft.game
    assert generated is not None

    setup = ok(admin.get(f"{URL}/air-wing?side=Blue"))
    assert not setup["in_campaign"]
    plans = setup["squadrons"][1:]
    plans[0]["nickname"] = "Changed"
    wing = {"side": "Blue", "squadrons": plans}
    ok(admin.post(f"{URL}/air-wing/save", json={**wing, "name": "mine"}))
    loaded = ok(
        admin.post(f"{URL}/air-wing/load", json={"side": "Blue", "name": "mine"})
    )
    assert len(loaded) == len(plans)
    (persistency.airwing_dir() / "mine.yaml").unlink()

    broken = [{**plans[0], "aircraft": "Broomstick"}, *plans[1:]]
    refused = admin.post(
        f"{URL}/begin", json={"air_wings": [{"side": "Blue", "squadrons": broken}]}
    )
    assert refused.status_code == 400
    assert owner.game is campaign

    ok(admin.post(f"{URL}/begin", json={"air_wings": [wing]}))
    assert owner.game is generated
    assert owner.draft is None and owner.locked() is None
    squadrons = list(generated.blue.air_wing.iter_squadrons())
    assert len(squadrons) == len(plans)
    assert "Changed" in {s.nickname for s in squadrons}
    state = ok(admin.get("/api/host/state"))
    assert state["turn"] == 0 and state["file_name"] is None
    # There is no file to save to yet.
    assert admin.post("/api/host/save", json={}).status_code == 400


def test_opening_a_save_while_a_new_campaign_waits(
    admin: TestClient, owner: FakeOwner, campaign: Game, campaign_file: Path
) -> None:
    ok(admin.patch(URL, json={"campaign_id": "app-black_sea.yaml"}))
    ok(admin.post(f"{URL}/generate"))
    broken = campaign_file.with_name("broken.retribution")
    broken.write_bytes(b"Not a save")
    with pytest.raises(InvalidCommandError):
        owner.open_file(broken)
    # The new campaign has to be generated again, because the open one came back.
    assert admin.get(f"{URL}/air-wing?side=Blue").status_code == 400
    assert owner.locked() is None
    assert ObjectiveDistanceCache.theater is campaign.theater

    ok(admin.post(f"{URL}/generate"))
    owner.open_file(campaign_file)
    assert owner.draft is None
    assert owner.game is not None and owner.game is not campaign
    assert ObjectiveDistanceCache.theater is owner.game.theater


def test_a_new_campaign_does_not_borrow_cloud_presets(
    admin: TestClient, owner: FakeOwner, monkeypatch: pytest.MonkeyPatch
) -> None:
    ok(admin.patch(URL, json={"campaign_id": "app-black_sea.yaml"}))
    seen: list[bool] = []
    generate = Game.generate_conditions

    def spy(game: Game, forced_time: Any = None) -> Any:
        seen.append("Preset35" in CLOUD_PRESETS)
        return generate(game, forced_time)

    monkeypatch.setattr(Game, "generate_conditions", spy)
    BanditClouds.activate()
    try:
        ok(admin.post(f"{URL}/generate"))
    finally:
        BanditClouds.deactivate()
    assert seen and not any(seen)


def test_unreadable_default_settings_are_explained(admin: TestClient) -> None:
    path = persistency.settings_dir() / "Default.zip"
    good = path.read_bytes()
    path.write_bytes(b"Not a zip file")
    try:
        response = admin.post(URL)
    finally:
        path.write_bytes(good)
    assert response.status_code == 400
    assert "Default.zip" in response.json()["detail"]
