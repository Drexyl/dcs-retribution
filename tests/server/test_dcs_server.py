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
        return file and {} or nil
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


def test_start_restart_pause_and_stop(server: DcsServer, dcs: Dcs) -> None:
    def state() -> ServerState:
        dcs.second()
        return server.status().state

    assert state() is ServerState.STOPPED
    server.give(Action.START, MISSION)
    assert server.status().waiting_for is Action.START
    assert state() is ServerState.RUNNING
    status = server.status()
    assert status.waiting_for is None and status.problem is None
    assert status.mission == MISSION
    assert status.seconds == 61
    assert status.players == 0
    # The server keeps its own settings, except for what it loads.
    settings = dcs.to_python(dcs.eval("dcs.settings"))
    assert settings["name"] == "Ours" and settings["port"] == 10308
    assert settings["advanced"] == {"maxPing": 300, "event_Kill": True}
    assert [p.rsplit("\\", 1)[1] for p in settings["missionList"].values()] == [MISSION]

    dcs.lua.execute("dcs.players = { 1, 2, 3 }")
    for action, expected in (
        (Action.PAUSE, ServerState.PAUSED),
        (Action.RESUME, ServerState.RUNNING),
        (Action.RESTART, ServerState.RUNNING),
        (Action.START, ServerState.RUNNING),
    ):
        mission = MISSION if action is Action.START else None
        server.give(action, mission)
        assert state() is expected
    assert server.status().players == 2
    assert server.status().run > status.run
    server.give(Action.STOP)
    assert state() is ServerState.STOPPED
    assert dcs.calls() == ["start_server", "load_mission", "load_mission", "stop_game"]
    with pytest.raises(control.InvalidCommandError):
        server.give(Action.RESTART)


def test_the_password_stays_in_dcs(
    server: DcsServer, dcs: Dcs, saved_games: Path
) -> None:
    dcs.second()
    server.give(Action.START, MISSION)
    dcs.second()
    for file in (saved_games / "Retribution" / "Server").iterdir():
        assert "s3cret" not in file.read_text()


def test_only_known_missions_and_orders(
    server: DcsServer, dcs: Dcs, saved_games: Path
) -> None:
    dcs.second()
    command = saved_games / "Retribution" / "Server" / "command.json"
    for order in (
        {"id": "1", "action": "start", "mission": "..\\..\\evil.miz"},
        {"id": "2", "action": "start"},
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
    order = server.give(Action.START, MISSION)
    dcs.second()
    assert MISSION in (server.status().problem or "")
    assert server.has_started(order) is False
    (saved_games / "Missions" / MISSION).write_text("a mission")
    server.give(Action.START, MISSION)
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
    server.give(Action.START, MISSION)
    clock(control.ORDER_SECONDS + 1)
    status = server.status()
    assert status.state is ServerState.OFFLINE
    assert status.waiting_for is None
    assert "respond" in (status.problem or "")
    # It must not start minutes later, when nobody expects it anymore.
    assert not (saved_games / "Retribution" / "Server" / "command.json").exists()
    with pytest.raises(control.InvalidCommandError):
        server.give(Action.START, MISSION)
    # Loading takes long, and nothing is heard meanwhile.
    dcs.lua.execute("dcs.slow = true")
    dcs.second()
    server.give(Action.START, MISSION)
    dcs.second()
    clock(120)
    assert server.status().state is ServerState.LOADING
    with pytest.raises(control.BusyError):
        server.give(Action.STOP)


def test_an_old_status_is_not_a_server(
    server: DcsServer, dcs: Dcs, saved_games: Path
) -> None:
    dcs.second()
    status = saved_games / "Retribution" / "Server" / "status.json"
    os.utime(status, (time.time() - 3600, time.time() - 3600))
    assert server.status().state is ServerState.OFFLINE


def test_a_server_that_fails_to_start(
    server: DcsServer, dcs: Dcs, clock: Callable[[float], None]
) -> None:
    dcs.second()
    dcs.lua.execute("dcs.refuse = true")
    order = server.give(Action.START, MISSION)
    dcs.second()
    assert server.has_started(order) is False
    assert "refused" in (server.status().problem or "")
    # It says nothing at all.
    dcs.lua.execute("net.start_server = function() end")
    order = server.give(Action.START, MISSION)
    dcs.second()
    assert server.has_started(order) is None
    clock(control.START_SECONDS + 1)
    dcs.second()
    assert server.has_started(order) is False
    assert "didn't start" in (server.status().problem or "")


def test_one_order_says_nothing_about_another(server: DcsServer, dcs: Dcs) -> None:
    dcs.second()
    server.give(Action.START, MISSION)
    dcs.second()
    dcs.lua.execute("net.load_mission = function() return true end")
    restart = server.give(Action.RESTART)
    dcs.second()
    dcs.lua.execute('DCS.setPause = function() error("no") end')
    pause = server.give(Action.PAUSE)
    dcs.second()
    assert server.has_started(pause) is False
    assert server.has_started(restart) is None


def test_a_failed_load_can_be_stopped(
    server: DcsServer, dcs: Dcs, clock: Callable[[float], None]
) -> None:
    dcs.second()
    dcs.lua.execute("dcs.slow = true")
    server.give(Action.START, MISSION)
    dcs.second()
    assert server.status().state is ServerState.LOADING
    clock(control.STUCK_SECONDS + 1)
    dcs.second()
    assert not server.status().stuck  # It was just busy.
    for _ in range(control.STUCK_SECONDS):
        dcs.second()
    assert server.status().stuck
    with pytest.raises(control.BusyError):
        server.give(Action.START, MISSION)
    dcs.lua.execute("net.stop_game = function() end")
    server.give(Action.STOP)
    dcs.second()
    assert server.status().state is ServerState.STOPPED


def test_somebody_else_was_faster(server: DcsServer, dcs: Dcs) -> None:
    dcs.second()
    seen = server.status().run
    server.give(Action.START, MISSION, seen)
    dcs.second()
    with pytest.raises(control.StaleRevisionError):
        server.give(Action.START, MISSION, seen)


def test_another_folder_is_another_server(
    server: DcsServer, dcs: Dcs, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dcs.second()
    assert server.status().state is ServerState.STOPPED
    other = tmp_path / "Other"
    monkeypatch.setattr(persistency, "_dcs_saved_game_folder", str(other))
    assert server.status().state is ServerState.OFFLINE
    folder = other / "Retribution" / "Server"
    folder.mkdir(parents=True)
    status = folder / "status.json"
    status.write_text('{"beat": "1", "state": "loading"}')
    os.utime(status, (time.time() - 3600, time.time() - 3600))
    assert server.status().state is ServerState.OFFLINE


def test_the_folder_may_be_gone_for_a_moment(
    server: DcsServer, dcs: Dcs, monkeypatch: pytest.MonkeyPatch
) -> None:
    dcs.second()
    before = server.status()
    with monkeypatch.context() as gone:

        def fail() -> Path:
            raise FileNotFoundError("gone")

        gone.setattr(persistency, "base_path", fail)
        assert server.status() == before
        assert server.hook_state() is HookState.MISSING
        assert "can't be reached" in server.describe_hook_path()
        with pytest.raises(control.InvalidCommandError):
            server.give(Action.START, MISSION)
    assert server.status().state is ServerState.STOPPED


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


def test_whether_a_mission_started(
    server: DcsServer, dcs: Dcs, clock: Callable[[float], None]
) -> None:
    dcs.second()
    server.give(Action.START, MISSION)
    dcs.second()
    order = server.give(Action.RESTART)
    assert server.has_started(order) is None
    dcs.lua.execute("dcs.slow = true")
    dcs.second()
    assert server.has_started(order) is None
    dcs.lua.execute("dcs.finish()")
    assert server.has_started(order) is True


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

    def write(ended: bool, mission_id: str | None = None) -> None:
        results = {**empty_results(), "mission_ended": ended}
        if mission_id is not None:
            results["mission_id"] = mission_id
        path.write_text(json.dumps(results))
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


def test_restarting_does_not_end_the_mission(
    admin: TestClient,
    host: FakeOwner,
    results_file: Callable[[bool], None],
    dcs: Dcs,
) -> None:
    def phase() -> MissionPhase:
        return host.mission.phase

    dcs.second()
    assert order(admin, "start").status_code == 400
    fly(admin, host)
    dcs.second()
    ok(order(admin, "start"))
    dcs.second()
    wait_for(lambda: host.mission.results is not None, lambda: results_file(False))

    dcs.lua.execute("dcs.slow = true")
    ok(order(admin, "restart"))
    assert host.mission.results is None
    dcs.second()
    # Its last words.
    results_file(True)
    time.sleep(0.3)
    assert phase() is MissionPhase.FLYING and host.mission.results is None
    dcs.lua.execute("dcs.finish()")
    time.sleep(0.3)
    assert phase() is MissionPhase.FLYING and host.mission.results is None
    wait_for(lambda: host.mission.results is not None, lambda: results_file(False))
    assert phase() is MissionPhase.FLYING

    dcs.second()
    ok(order(admin, "stop"))
    dcs.second()
    wait_for(lambda: phase() is MissionPhase.OVER, lambda: results_file(True))
    # Once more, instead of accepting the results.
    dcs.lua.execute("dcs.slow = false")
    dcs.second()
    ok(order(admin, "start"))
    assert phase() is MissionPhase.FLYING
    dcs.second()
    time.sleep(0.1)
    assert phase() is MissionPhase.FLYING
    poller = host._poller
    assert poller is not None
    host.shut_down()
    poller.join(5)
    assert not poller.is_alive()


def test_results_still_count_if_the_server_refuses(
    admin: TestClient,
    host: FakeOwner,
    results_file: Callable[[bool], None],
    dcs: Dcs,
) -> None:
    fly(admin, host)
    dcs.second()
    ok(order(admin, "start"))
    dcs.second()
    dcs.lua.execute("dcs.refuse = true")
    ok(order(admin, "restart"))
    dcs.second()
    wait_for(lambda: host.mission.results is not None, lambda: results_file(False))


def test_a_mission_that_was_given_up_has_no_results(
    admin: TestClient,
    host: FakeOwner,
    results_file: Callable[..., None],
) -> None:
    def mission_id() -> str:
        assert host.game_loop is not None
        found = host.game_loop.sim.mission_id
        assert found is not None
        return found

    fly(admin, host)
    given_up = mission_id()
    ok(admin.post("/api/host/abort-mission"))
    fly(admin, host)
    assert mission_id() != given_up
    # It still runs on a server.
    for ended in (False, True):
        results_file(ended, given_up)
        time.sleep(0.3)
        assert host.mission.results is None
    wait_for(
        lambda: host.mission.phase is MissionPhase.OVER,
        lambda: results_file(True, mission_id()),
    )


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
    assert not state["restart_needed"] and not state["can_start"]
    ok(admin.post("/api/host/dcs-server-hook"))
    assert ok(admin.get("/api/host/dcs-server"))["hook"] == "installed"
