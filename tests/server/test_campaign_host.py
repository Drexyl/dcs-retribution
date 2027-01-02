"""Files, settings, turns and missions, as the web interface runs them."""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient

from game import Game, persistency
from game.campaignhost import MissionPhase
from game.game import TurnState
from game.settings.settings import FastForwardStopCondition, FogOfWar
from game.server.auth import AccountId
from game.sim import GameUpdateEvents
from game.theater import Player
from .conftest import Browsers, FakeOwner

ALL_KINDS = {"boolean", "choice", "integer", "decimal", "minutes"}


@pytest.fixture
def host(campaign: Game, owner: FakeOwner, tmp_path: Path) -> Iterator[FakeOwner]:
    """Works on a copy of the campaign, because these tests end turns."""
    path = tmp_path / "copy.retribution"
    before = campaign.savepath
    campaign.savepath = str(path)
    assert persistency.save_game(campaign)
    campaign.savepath = before
    owner.executor.submit(owner.open_file, path).result()
    persistency.mission_path_for("x").parent.mkdir(exist_ok=True)
    yield owner
    campaign.on_load()


@pytest.fixture
def admin(host: FakeOwner, browsers: Browsers) -> TestClient:
    return browsers.signed_in(AccountId.ADMIN)


def turn_header(host: FakeOwner) -> dict[str, str]:
    assert host.game is not None
    return {"If-Match": str(host.game.turn)}


def ok(response: Any) -> Any:
    assert response.status_code in (200, 204), response.text
    return response.json() if response.content else None


def finish_mission(admin: TestClient, state: dict[str, Any] | None = None) -> None:
    ok(admin.post("/api/host/results", json={"state": state or empty_results()}))


def empty_results() -> dict[str, Any]:
    return {"unit_lost_events": [], "mission_ended": False}


def phase_of(host: FakeOwner) -> MissionPhase:
    """A call, so that mypy doesn't expect it to stay the same."""
    return host.mission.phase


def test_saves(admin: TestClient, host: FakeOwner) -> None:
    game = host.game
    assert game is not None
    ok(admin.post("/api/host/save", json={"name": "My save"}))
    assert Path(game.savepath).name == "My save.retribution"
    assert [s["name"] for s in ok(admin.get("/api/host/saves"))] == [
        "My save.retribution"
    ]
    again = admin.post("/api/host/save", json={"name": "My save"})
    assert again.status_code == 400
    ok(admin.post("/api/host/save", json={"name": "My save", "overwrite": True}))
    ok(admin.post("/api/host/save", json={}))
    for name in ("../escape", "a/b", "C:\\x", ""):
        assert admin.post("/api/host/save", json={"name": name}).status_code == 400

    ok(admin.post("/api/host/open", json={"name": "My save.retribution"}))
    assert host.game is not None and host.game is not game
    assert ok(admin.get("/api/host/state"))["file_name"] == "My save.retribution"
    elsewhere = admin.post("/api/host/open", json={"name": "../copy.retribution"})
    assert elsewhere.status_code == 404

    broken = persistency.save_dir() / "broken.retribution"
    broken.write_bytes(b"nonsense")
    kept = host.game
    refused = admin.post("/api/host/open", json={"name": broken.name})
    assert refused.status_code == 400
    assert host.game is kept
    for file in persistency.save_dir().glob("*.retribution"):
        file.unlink()


def test_every_setting_can_be_shown_and_set_to_itself(
    admin: TestClient, host: FakeOwner
) -> None:
    game = host.game
    assert game is not None
    before = dict(game.settings.__dict__)
    data = ok(admin.get("/api/settings"))
    shown = [
        s for page in data["pages"] for sec in page["sections"] for s in sec["settings"]
    ]
    assert len(shown) > 80
    assert {s["kind"] for s in shown} == ALL_KINDS
    from game.settings.editing import change_plugin, change_setting

    for setting in shown + data["cheats"]:
        change_setting(game.settings, setting["id"], setting["value"])
    assert game.settings.__dict__ == before
    assert data["plugins"]
    for plugin in data["plugins"]:
        change_plugin(game.settings, plugin["id"], plugin["enabled"])
        for option in plugin["options"]:
            change_plugin(game.settings, option["id"], option["value"])
    after = {k: v for k, v in game.settings.__dict__.items() if k != "plugins"}
    assert after == {k: v for k, v in before.items() if k != "plugins"}


def test_changing_settings(admin: TestClient, host: FakeOwner) -> None:
    game = host.game
    assert game is not None
    headers = turn_header(host)

    def change(value: Any, setting: str, plugin: bool = False) -> int:
        body = {"id": setting, "value": value, "plugin": plugin}
        return admin.patch("/api/settings", json=body, headers=headers).status_code

    assert change(True, "enable_transfer_cheat") == 204
    assert game.settings.enable_transfer_cheat
    assert change(1, "enable_transfer_cheat") == 400
    assert change("yes", "enable_transfer_cheat") == 400
    assert change(True, "__class__") == 400
    assert change(True, "plugins") == 400
    assert change(1e9, "player_income_multiplier") == 400
    assert change(1.5, "player_income_multiplier") == 204
    assert game.settings.player_income_multiplier == 1.5
    assert change("Full", "fog_of_war") in (204, 400)
    assert change(True, "no such plugin", plugin=True) == 400
    stale = admin.patch(
        "/api/settings",
        json={"id": "supercarrier", "value": True},
        headers={"If-Match": "99"},
    )
    assert stale.status_code == 409


def test_settings_files(admin: TestClient, host: FakeOwner) -> None:
    game = host.game
    assert game is not None
    headers = turn_header(host)
    # Other tests use the same folder.
    for left_over in persistency.settings_dir().iterdir():
        left_over.unlink()
    game.settings.fog_of_war = FogOfWar.FULL
    game.settings.desired_player_mission_duration = timedelta(minutes=95)
    game.settings.enable_transfer_cheat = True
    ok(admin.post("/api/settings/save", json={"name": "mine"}))
    game.settings.fog_of_war = FogOfWar.OFF
    game.settings.enable_transfer_cheat = False
    game.settings.desired_player_mission_duration = timedelta(minutes=60)
    assert ok(admin.get("/api/settings/files")) == ["mine"]
    ok(admin.post("/api/settings/load", json={"name": "mine"}, headers=headers))
    assert game.settings.fog_of_war is FogOfWar.FULL
    assert game.settings.enable_transfer_cheat
    assert game.settings.desired_player_mission_duration == timedelta(minutes=95)

    missing = admin.post("/api/settings/load", json={"name": "x"}, headers=headers)
    assert missing.status_code == 400

    # The first use makes the current settings the defaults.
    ok(admin.post("/api/settings/load-defaults", headers=headers))
    game.settings.enable_transfer_cheat = False
    ok(admin.post("/api/settings/load-defaults", headers=headers))
    assert game.settings.enable_transfer_cheat


def test_settings_files_cannot_run_code(tmp_path: Path) -> None:
    import zipfile

    from game.settings import Settings
    from game.settings.editing import load_from

    marker = tmp_path / "ran"
    path = tmp_path / "evil.zip"
    code = f"open({str(marker)!r}, 'w')"
    state = {"fog_of_war": {"Enum": code}, "supercarrier": {"Enum": code}}
    state["x"] = {"enum": code}
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("evil.json", json.dumps(state))
    load_from(path, Settings())
    assert not marker.exists()


def test_money_notes_and_automatic_planning(
    admin: TestClient, host: FakeOwner, browsers: Browsers
) -> None:
    game = host.game
    assert game is not None
    headers = turn_header(host)
    budget = game.blue.budget
    ok(admin.post("/api/settings/money", json={"amount": -50}, headers=headers))
    assert game.blue.budget == budget - 50
    odd = admin.post("/api/settings/money", json={"amount": 7}, headers=headers)
    assert odd.status_code == 400

    first = {"notes": "Fly safe", "before": game.notes}
    ok(admin.put("/api/host/notes", json=first, headers=headers))
    assert ok(admin.get("/api/host/notes")) == {"notes": "Fly safe"}
    late = {"notes": "Fly fast", "before": "Something older"}
    stale = admin.put("/api/host/notes", json=late, headers=headers)
    assert stale.status_code == 409
    assert game.notes == "Fly safe"

    red = browsers.signed_in(AccountId.RED_COMMANDER)
    url = "/api/host/automatic-planning/Red"
    ok(red.put(url, json={"automatic": False}, headers=headers))
    assert not game.red.plans_automatically
    blue = "/api/host/automatic-planning/Blue"
    assert red.put(blue, json={"automatic": False}, headers=headers).status_code == 403

    game.initialize_turn(GameUpdateEvents())
    assert not game.red.ato.packages
    assert game.blue.ato.packages


def test_conditions(admin: TestClient, host: FakeOwner) -> None:
    game = host.game
    assert game is not None
    conditions = ok(admin.get("/api/host/conditions"))
    weather = conditions["weather"]
    preset = conditions["presets"][3]
    body: dict[str, Any] = {
        "turn": game.turn,
        "start": "2010-03-04T05:06:00",
        "weather": {
            **weather,
            "kind": "Rain",
            "preset": preset["id"],
            "base": int(preset["base"]["min"]) + 1,
        },
    }
    ok(admin.put("/api/host/conditions", json=body))
    assert game.conditions.start_time == datetime(2010, 3, 4, 5, 6)
    assert host.current_time() == game.conditions.start_time
    clouds = game.conditions.weather.clouds
    assert clouds is not None and clouds.preset is not None
    assert clouds.preset.name == preset["id"]
    assert ok(admin.get("/api/host/conditions"))["weather"] == body["weather"] | {
        "density": 0,
        # The least that custom clouds can have, for changing to those.
        "thickness": 200,
        "precipitation": "None",
    }

    body["weather"] = {
        "kind": "Clear",
        "preset": None,
        "base": 1000,
        "thickness": 300,
        "density": 3,
        "precipitation": "None",
    }
    ok(admin.put("/api/host/conditions", json=body))
    assert ok(admin.get("/api/host/conditions"))["weather"] == body["weather"]
    for change in (
        {"base": 1},
        {"density": 11},
        {"precipitation": "Frogs"},
        {"preset": preset["id"]},
        {"kind": "Rain", "preset": "Marshmallow"},
    ):
        bad = {**body, "weather": {**body["weather"], **change}}
        assert admin.put("/api/host/conditions", json=bad).status_code == 400, change
    early = {**body, "start": "0001-01-01T00:00:00", "turn": game.turn}
    assert admin.put("/api/host/conditions", json=early).status_code in (204, 400)


def test_passing_a_turn(admin: TestClient, host: FakeOwner) -> None:
    game = host.game
    assert game is not None
    turn = game.turn
    ok(admin.post("/api/host/pass-turn", json={"turn": turn}))
    assert game.turn == turn + 1
    # A double click.
    twice = admin.post("/api/host/pass-turn", json={"turn": turn})
    assert twice.status_code == 409
    assert len(ok(admin.get("/api/host/statistics"))) >= 1


def mark_ready(admin: TestClient, game: Game, side: str) -> None:
    headers = {"If-Match": str(game.turn)}
    ok(admin.put(f"/api/sides/{side}/ready", json={"ready": True}, headers=headers))


def fly(admin: TestClient, host: FakeOwner) -> None:
    game = host.game
    assert game is not None
    if game.turn == 0:
        ok(admin.post("/api/host/pass-turn", json={"turn": 0}))
    game.settings.fast_forward_stop_condition = FastForwardStopCondition.DISABLED
    for side in game.coalitions:
        refused = admin.post("/api/host/take-off", json={"turn": game.turn})
        assert refused.status_code == 400 and "both sides" in refused.text
        mark_ready(admin, game, side.player.value)
    first = ok(admin.post("/api/host/take-off", json={"turn": game.turn}))
    assert first["no_players"]
    assert phase_of(host) is MissionPhase.PLANNING
    body = {"turn": game.turn, "without_players": True, "late_starts": "fix"}
    problems = ok(admin.post("/api/host/take-off", json=body))
    assert problems == {
        "no_players": False,
        "missing_pilots": [],
        "late_packages": [],
    }
    assert phase_of(host) is MissionPhase.FLYING


def test_flying_a_mission(
    admin: TestClient, host: FakeOwner, browsers: Browsers
) -> None:
    fly(admin, host)
    game = host.game
    assert game is not None
    turn = game.turn
    assert persistency.mission_path_for("retribution_nextturn.miz").exists()
    general = browsers.signed_in(AccountId.BLUE_GENERAL)
    state = ok(general.get("/api/host/state"))
    assert state["phase"] == "flying"
    assert state["results"] is None

    # Nothing else may change meanwhile.
    for response in (
        admin.post("/api/host/pass-turn", json={"turn": turn}),
        admin.post("/api/host/take-off", json={"turn": turn}),
        admin.post("/api/host/save", json={"name": "x"}),
        admin.post("/api/new-game"),
        admin.put(
            "/api/host/notes",
            json={"notes": "", "before": host.game.notes},  # type: ignore[union-attr]
            headers=turn_header(host),
        ),
    ):
        assert response.status_code == 503, response.text
    early = admin.post("/api/host/accept-results", json={"turn": turn})
    assert early.status_code == 400

    bad = admin.post("/api/host/results", json={"state": {"unit_lost_events": 1}})
    assert bad.status_code == 400
    assert phase_of(host) is MissionPhase.FLYING

    results = empty_results()
    unit_map = host.game_loop.sim.unit_map  # type: ignore[union-attr]
    assert unit_map is not None
    victims = {
        side: next(
            name
            for name, unit in unit_map.aircraft.items()
            if unit.flight.squadron.player is side
        )
        for side in (Player.BLUE, Player.RED)
    }
    results["unit_lost_events"] = list(victims.values())
    finish_mission(admin, results)
    state = ok(admin.get("/api/host/state"))
    assert state["phase"] == "over"
    totals = {t["name"]: t["count"] for t in state["results"]["sides"][0]["totals"]}
    assert totals["Aircraft lost"] == 1

    game.settings.fog_of_war = FogOfWar.FULL
    ok(admin.post("/api/host/accept-results", json={"turn": turn}))
    assert game.turn == turn + 1
    assert phase_of(host) is MissionPhase.PLANNING

    report = ok(general.get("/api/host/debriefing"))
    assert report["turn"] == turn
    own, enemy = report["sides"]
    assert own["side"] == "Blue" and own["complete"]
    assert sum(loss["count"] for loss in own["losses"]) == 1
    assert not enemy["complete"]
    assert {t["name"] for t in enemy["totals"]} == {
        "Aircraft lost",
        "Front line units lost",
        "Bases captured",
        "Bases lost",
    }


def test_giving_up_a_mission(admin: TestClient, host: FakeOwner) -> None:
    fly(admin, host)
    game = host.game
    assert game is not None
    turn = game.turn
    ok(admin.post("/api/host/abort-mission"))
    assert phase_of(host) is MissionPhase.PLANNING
    assert game.turn == turn
    assert admin.post("/api/host/abort-mission").status_code == 400
    # It can be flown again.
    body = {"turn": turn, "without_players": True, "late_starts": "keep"}
    ok(admin.post("/api/host/take-off", json=body))
    assert phase_of(host) is MissionPhase.FLYING
    ok(admin.post("/api/host/abort-mission"))


def test_results_from_dcs_arrive_by_themselves(
    admin: TestClient,
    host: FakeOwner,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import time

    from game import polldebriefingfilethread

    monkeypatch.setattr(polldebriefingfilethread, "POLL_INTERVAL_SECONDS", 0.05)
    fly(admin, host)
    poller = host._poller
    assert poller is not None
    loop = host.game_loop
    assert loop is not None
    for ended, phase in ((False, MissionPhase.FLYING), (True, MissionPhase.OVER)):
        poller.callback(loop.sim.debrief({**empty_results(), "mission_ended": ended}))
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and (
            host.mission.results is None or phase_of(host) is not phase
        ):
            time.sleep(0.01)
        assert phase_of(host) is phase
        assert host.mission.results is not None
    late = loop.sim.debrief({**empty_results(), "mission_ended": True})
    ok(admin.post("/api/host/abort-mission"))
    poller.callback(late)
    host.executor.submit(lambda: None).result()
    assert phase_of(host) is MissionPhase.PLANNING


@pytest.mark.parametrize(
    "outcome, told", [(TurnState.WIN, "win"), (TurnState.LOSS, "loss")]
)
def test_the_end_of_a_campaign(
    admin: TestClient,
    host: FakeOwner,
    monkeypatch: pytest.MonkeyPatch,
    outcome: TurnState,
    told: str,
) -> None:
    game = host.game
    assert game is not None
    monkeypatch.setattr(game, "check_win_loss", lambda: outcome)
    ok(admin.post("/api/host/pass-turn", json={"turn": game.turn}))
    assert host.game is None
    state = ok(admin.get("/api/host/state"))
    assert state["ending"] == told
    assert state["turn"] is None


def test_about_logs_and_preferences(
    admin: TestClient, host: FakeOwner, browsers: Browsers, tmp_path: Path
) -> None:
    about = ok(browsers.signed_in(AccountId.RED_OFFICER).get("/api/host/about"))
    assert "Khopa" in about["contributors"]
    assert isinstance(ok(admin.get("/api/host/logs")), str)

    window = browsers.signed_in(AccountId.ADMIN, desktop=True)
    preferences = ok(window.get("/api/host/preferences"))
    changed = {
        **preferences,
        "saved_game_dir": str(tmp_path),
        "install_dir": str(tmp_path),
        "server_port": 17000,
    }
    assert window.put("/api/host/preferences", json=changed).status_code == 400
    missing = {**changed, "saved_game_dir": str(tmp_path / "x"), "without_dcs": True}
    assert window.put("/api/host/preferences", json=missing).status_code == 400
    ok(window.put("/api/host/preferences", json={**changed, "without_dcs": True}))
    assert ok(window.get("/api/host/preferences"))["server_port"] == 17000
    changed["server_port"] = 0
    assert window.put("/api/host/preferences", json=changed).status_code == 422
