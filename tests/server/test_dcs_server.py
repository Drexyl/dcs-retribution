"""Running missions on a DCS server, with the real hook in a pretended DCS."""

from __future__ import annotations

import json
import os
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from starlette.testclient import TestClient

from game import persistency, polldebriefingfilethread
from game.campaignhost import MissionPhase
from game.dcsserver import Action, DcsServer, HookState, ServerState, control
from game.server.auth import AccountId
from .conftest import Browsers, FakeOwner
from .test_campaign_host import admin, empty_results, fly, host, ok

lua51 = pytest.importorskip("lupa.lua51")

__all__ = ["admin", "host"]

MISSION = "retribution_nextturn.miz"

DCS_WORLD = r"""
local folder = ...
local function real(path)
    return (string.gsub(path, "\\", "/"))
end
local open, remove, rename, load_file = io.open, os.remove, os.rename, loadfile
io.open = function(path, mode) return open(real(path), mode) end
os.remove = function(path) return remove(real(path)) end
os.rename = function(a, b) return rename(real(a), real(b)) end
loadfile = function(path) return load_file(real(path)) end
now = 1000
os.time = function() return now end

dcs = { loaded = nil, paused = false, calls = {}, refuse = false, players = { 1 } }
local function called(name, ...)
    table.insert(dcs.calls, { name, ... })
end
log = { INFO = 1, write = function() end }
lfs = {
    writedir = function() return folder .. "\\" end,
    mkdir = function(path) make_folder(real(path)) end,
    attributes = function(path)
        local file = io.open(path, "r")
        if file then file:close() end
        return file and { modification = modified_at(real(path)) } or nil
    end,
}
net = {
    get_server_id = function() return 1 end,
    get_player_list = function() return dcs.players end,
    get_default_server_settings = function()
        return { port = 10308, advanced = { maxPing = 0, event_Kill = true } }
    end,
    lua2json = function(value) return to_json(value) end,
    json2lua = function(text) return from_json(text) end,
    start_server = function(settings)
        called("start_server", settings)
        if dcs.refuse then return false end
        dcs.settings = settings
        dcs.load(settings.missionList[1])
    end,
    load_mission = function(path)
        called("load_mission", path)
        if dcs.refuse then return false end
        callbacks.onSimulationStop()
        dcs.load(path)
        return true
    end,
    stop_game = function()
        called("stop_game")
        dcs.loaded = nil
        callbacks.onSimulationStop()
    end,
}
DCS = {
    setUserCallbacks = function(handler) callbacks = handler end,
    setPause = function(on) dcs.paused = on end,
    getPause = function() return dcs.paused end,
    getMissionFilename = function() return dcs.loaded end,
    getModelTime = function() return 61.5 end,
}
function dcs.load(path)
    dcs.loaded = path
    callbacks.onMissionLoadBegin()
    dcs.paused = false
    if not dcs.slow then dcs.finish() end
end
function dcs.finish()
    callbacks.onSimulationStart()
end
"""


class Dcs:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.lua = lua51.LuaRuntime(unpack_returned_tuples=True)
        names = self.lua.globals()
        names.make_folder = lambda path: os.makedirs(path, exist_ok=True)
        names.modified_at = lambda path: int(os.path.getmtime(path))
        names.to_json = lambda value: json.dumps(self.to_python(value))
        names.from_json = lambda text: self.lua.table_from(json.loads(text))
        self.lua.execute(DCS_WORLD, str(folder))
        self.lua.execute(control.HOOK_SOURCE.read_text(encoding="utf-8"))

    def to_python(self, value: Any) -> Any:
        if lua51.lua_type(value) != "table":
            return value
        return {k: self.to_python(v) for k, v in value.items()}

    def second(self) -> None:
        self.lua.execute("now = now + 1; callbacks.onSimulationFrame()")
        # The app may have kept the file from being written for a moment.
        self.lua.execute("now = now + 1; callbacks.onSimulationFrame()")

    def eval(self, code: str) -> Any:
        return self.lua.eval(code)

    def calls(self) -> list[str]:
        return [call[1] for call in self.eval("dcs.calls").values()]


@pytest.fixture
def saved_games(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "Saved Games"
    (folder / "Missions").mkdir(parents=True)
    (folder / "Missions" / MISSION).write_text("a mission")
    (folder / "Config").mkdir()
    (folder / "Config" / "serverSettings.lua").write_text(
        'cfg = { ["name"] = "Ours", ["password"] = "s3cret", '
        '["missionList"] = { "one.miz", "two.miz" }, '
        '["advanced"] = { ["maxPing"] = 300 } }'
    )
    monkeypatch.setattr(persistency, "_dcs_saved_game_folder", str(folder))
    return folder


@pytest.fixture
def server(saved_games: Path) -> DcsServer:
    return DcsServer()


@pytest.fixture
def dcs(server: DcsServer, saved_games: Path) -> Dcs:
    return Dcs(saved_games)


def test_installing_the_hook(server: DcsServer) -> None:
    def state() -> HookState:
        return server.hook_state()

    assert state() is HookState.MISSING
    server.install_hook()
    assert state() is HookState.INSTALLED
    server.hook_path.write_text("something older")
    assert state() is HookState.OUTDATED
    server.install_hook()
    assert state() is HookState.INSTALLED


def test_start_restart_and_stop(server: DcsServer, dcs: Dcs) -> None:
    def state() -> ServerState:
        dcs.second()
        return server.status().state

    assert state() is ServerState.STOPPED
    server.give(Action.START)
    assert server.status().waiting_for is Action.START
    assert state() is ServerState.RUNNING
    status = server.status()
    assert status.waiting_for is None and status.problem is None
    assert status.mission == MISSION and status.has_our_mission
    assert status.seconds == 61
    assert status.players == 0
    # The server keeps its own settings, except for what it loads.
    settings = dcs.to_python(dcs.eval("dcs.settings"))
    assert settings["name"] == "Ours" and settings["port"] == 10308
    assert settings["advanced"] == {"maxPing": 300, "event_Kill": True}
    assert [p.rsplit("\\", 1)[1] for p in settings["missionList"].values()] == [MISSION]

    dcs.lua.execute("dcs.players = { 1, 2, 3 }")
    for action in (Action.RESTART, Action.START):
        server.give(action)
        assert state() is ServerState.RUNNING
    assert server.status().players == 2
    server.give(Action.STOP)
    assert state() is ServerState.STOPPED
    assert dcs.calls() == ["start_server", "load_mission", "load_mission", "stop_game"]
    server.give(Action.RESTART)
    assert state() is ServerState.STOPPED
    assert "No mission" in (server.status().problem or "")


def resume_mode(saved_games: Path, mode: int) -> None:
    (saved_games / "Config" / "serverSettings.lua").write_text(
        f'cfg = {{ ["advanced"] = {{ ["resume_mode"] = {mode} }} }}'
    )


def test_a_server_that_waits_for_players_can_be_resumed(
    server: DcsServer, dcs: Dcs, saved_games: Path
) -> None:
    resume_mode(saved_games, 2)
    dcs.second()
    server.give(Action.START)
    dcs.second()
    dcs.lua.execute("dcs.paused = true")
    dcs.second()
    assert server.status().state is ServerState.PAUSED
    server.give(Action.RESUME)
    assert server.status().waiting_for is Action.RESUME
    dcs.second()
    assert server.status().state is ServerState.RUNNING
    assert not dcs.eval("dcs.paused")
    # The last player has left.
    dcs.lua.execute("dcs.paused = true")
    dcs.second()
    assert server.status().state is ServerState.PAUSED
    assert not server.status().replaced
    # The next Take Off.
    os.utime(saved_games / "Missions" / MISSION, (time.time() + 60,) * 2)
    dcs.second()
    assert server.status().replaced
    server.give(Action.START)
    dcs.second()
    assert not server.status().replaced
    server.give(Action.STOP)
    dcs.second()
    server.give(Action.RESUME)
    dcs.second()
    assert "No mission" in (server.status().problem or "")


def test_a_server_that_is_started_by_hand_runs_at_once(
    server: DcsServer, dcs: Dcs, saved_games: Path
) -> None:
    resume_mode(saved_games, 0)
    dcs.second()
    # Loading takes a minute.
    dcs.lua.execute(
        "local finish = dcs.finish; dcs.finish = function() now = now + 60; finish() end"
    )
    for action in (Action.START, Action.RESTART):
        server.give(action)
        dcs.second()
        # DCS stood still for a while, and pauses it a moment after it has loaded.
        dcs.lua.execute("dcs.paused = true; now = now + 1")
        dcs.lua.execute("callbacks.onSimulationFrame()")
        assert server.status().state is not ServerState.PAUSED
        dcs.second()
        assert server.status().state is ServerState.RUNNING
        # Later, somebody pauses it on purpose.
        dcs.lua.execute("now = now + 60; dcs.paused = true")
        dcs.second()
        assert server.status().state is ServerState.PAUSED

    # Nobody asked for a mission that DCS loads by itself.
    dcs.lua.execute(r"dcs.load('C:\\Missions\\other.miz'); dcs.paused = true")
    dcs.second()
    status = server.status()
    assert status.state is ServerState.PAUSED and not status.has_our_mission


def test_the_password_stays_in_dcs(
    server: DcsServer, dcs: Dcs, saved_games: Path
) -> None:
    dcs.second()
    server.give(Action.START)
    dcs.second()
    for file in (saved_games / "Retribution" / "Server").iterdir():
        assert "s3cret" not in file.read_text()


def test_orders_that_make_no_sense(
    server: DcsServer, dcs: Dcs, saved_games: Path
) -> None:
    dcs.second()
    command = saved_games / "Retribution" / "Server" / "command.json"
    for order in (
        {"id": "3", "action": "dostring"},
        {"id": "4"},
    ):
        command.write_text(json.dumps(order))
        dcs.second()
        assert not command.exists()
    command.write_text("[")
    dcs.second()
    assert dcs.calls() == []
    dcs.second()
    assert server.status().state is ServerState.STOPPED


def test_problems_are_reported(server: DcsServer, dcs: Dcs, saved_games: Path) -> None:
    dcs.second()
    (saved_games / "Missions" / MISSION).unlink()
    server.give(Action.START)
    dcs.second()
    assert MISSION in (server.status().problem or "")
    (saved_games / "Missions" / MISSION).write_text("a mission")
    server.give(Action.START)
    dcs.second()
    assert server.status().problem is None
    dcs.lua.execute("dcs.refuse = true")
    server.give(Action.RESTART)
    dcs.second()
    assert "refused" in (server.status().problem or "")


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Callable[[float], None]:
    passed = [0.0]
    monkeypatch.setattr(
        control,
        "time",
        SimpleNamespace(monotonic=lambda: time.monotonic() + passed[0], time=time.time),
    )

    def advance(seconds: float) -> None:
        passed[0] += seconds

    return advance


def test_a_server_that_goes_silent(
    server: DcsServer, dcs: Dcs, clock: Callable[[float], None], saved_games: Path
) -> None:
    dcs.second()
    assert server.status().state is ServerState.STOPPED
    server.give(Action.START)
    clock(control.ORDER_SECONDS + 1)
    status = server.status()
    assert status.state is ServerState.OFFLINE
    assert status.waiting_for is None
    assert "respond" in (status.problem or "")
    # It must not start minutes later, when nobody expects it anymore.
    assert not (saved_games / "Retribution" / "Server" / "command.json").exists()
    with pytest.raises(control.InvalidCommandError):
        server.give(Action.START)
    # Loading takes long, and nothing is heard meanwhile.
    dcs.lua.execute("dcs.slow = true")
    dcs.second()
    server.give(Action.START)
    dcs.second()
    clock(120)
    assert server.status().state is ServerState.LOADING
    # If that fails, DCS may not say that anything stopped.
    dcs.lua.execute("net.stop_game = function() end")
    server.give(Action.STOP)
    dcs.second()
    assert server.status().state is ServerState.STOPPED


def test_the_first_version_of_the_hook(
    server: DcsServer, admin: TestClient, saved_games: Path
) -> None:
    folder = saved_games / "Retribution" / "Server"
    folder.mkdir(parents=True)
    status = {"version": 1, "beat": "1", "state": "paused"}
    (folder / "status.json").write_text(json.dumps(status))
    ok(admin.post("/api/host/dcs-server-hook"))
    state = ok(admin.get("/api/host/dcs-server"))
    assert state["state"] == "paused" and state["restart_needed"]


def test_an_old_status_is_not_a_server(
    server: DcsServer, dcs: Dcs, saved_games: Path
) -> None:
    dcs.second()
    status = saved_games / "Retribution" / "Server" / "status.json"
    os.utime(status, (time.time() - 3600, time.time() - 3600))
    assert server.status().state is ServerState.OFFLINE


def test_the_app_may_be_reading(server: DcsServer, dcs: Dcs, saved_games: Path) -> None:
    dcs.second()
    path = saved_games / "Retribution" / "Server" / "status.json"
    before = json.loads(path.read_text())["beat"]
    with path.open():
        dcs.second()
    assert json.loads(path.read_text())["beat"] != before
    assert server.status().state is ServerState.STOPPED
    path.write_text('{"beat": "5", "sta')
    assert server.status().state is ServerState.STOPPED


# In a campaign


@pytest.fixture
def results_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Callable[[bool], None]]:
    path = tmp_path / "state.json"
    monkeypatch.setattr(polldebriefingfilethread, "POLL_INTERVAL_SECONDS", 0.02)
    # Only for that module. It looks in the folder that the app was started from.
    paths = SimpleNamespace(
        isfile=lambda _: path.is_file(), getmtime=lambda _: path.stat().st_mtime
    )
    monkeypatch.setattr(polldebriefingfilethread, "os", SimpleNamespace(path=paths))
    monkeypatch.setattr(polldebriefingfilethread, "Path", lambda _: path)
    written = [0]

    def write(ended: bool) -> None:
        path.write_text(json.dumps({**empty_results(), "mission_ended": ended}))
        # Later than the mission, and than what was written before.
        written[0] += 10
        os.utime(path, (time.time() + written[0],) * 2)

    yield write


def wait_for(
    condition: Callable[[], bool], meanwhile: Callable[[], None] = lambda: None
) -> None:
    """Like DCS, does something again and again while it waits."""
    deadline = time.monotonic() + 15
    while not condition():
        assert time.monotonic() < deadline
        meanwhile()
        time.sleep(0.1)


def order(admin: TestClient, action: str) -> Any:
    return admin.post("/api/host/dcs-server", json={"action": action})


def test_a_mission_can_be_flown_once_more(
    admin: TestClient,
    host: FakeOwner,
    results_file: Callable[[bool], None],
    dcs: Dcs,
) -> None:
    fly(admin, host)
    dcs.second()
    ok(order(admin, "start"))
    dcs.second()
    ok(order(admin, "restart"))
    # The first one reports its end, and the second one goes on.
    for ended, phase in (
        (True, MissionPhase.OVER),
        (False, MissionPhase.FLYING),
        (True, MissionPhase.OVER),
    ):
        wait_for(
            lambda: host.mission.results is not None and host.mission.phase is phase,
            lambda: results_file(ended),
        )
    poller = host._poller
    assert poller is not None
    ok(admin.post("/api/host/accept-results", json={"turn": host.game.turn}))  # type: ignore[union-attr]
    poller.join(5)
    assert not poller.is_alive()


def test_only_the_admin_runs_the_server(
    host: FakeOwner, browsers: Browsers, admin: TestClient, dcs: Dcs
) -> None:
    dcs.second()
    for account in AccountId:
        if account is AccountId.ADMIN:
            continue
        browser = browsers.signed_in(account)
        assert browser.get("/api/host/dcs-server").status_code == 403
        assert order(browser, "stop").status_code == 403
        assert browser.post("/api/host/dcs-server-hook").status_code == 403
    state = ok(admin.get("/api/host/dcs-server"))
    assert state["state"] == "stopped" and state["hook"] == "missing"
    assert not state["restart_needed"]
    ok(admin.post("/api/host/dcs-server-hook"))
    assert ok(admin.get("/api/host/dcs-server"))["hook"] == "installed"
