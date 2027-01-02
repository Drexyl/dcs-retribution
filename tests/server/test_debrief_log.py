"""Reading DCS's own log, and finding the campaign's pilots in it."""

from __future__ import annotations

import os
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any
from zipfile import ZipFile

import dcs.lua
import pytest
from starlette.testclient import TestClient

from game import Game, persistency
from game.campaignhost import MissionPhase
from game.debrieflog import (
    DebriefLog,
    DebriefLogError,
    DebriefLogThread,
    IncidentKind,
    MissionRecord,
    MissionRoster,
    RosterEntry,
    UnitClass,
    debrief_log_path,
)
from game.debrieflog.luatable import read_globals
from game.game import TurnState
from game.missiongenerator.scriptedgroups import ScriptedGroupsOption
from game.server.auth import AccountId
from game.theater import Player
from .conftest import Browsers, FakeOwner
from .test_campaign_host import (
    admin,
    empty_results,
    finish_mission,
    fly as take_off,
    host,
    ok,
)
from .test_reckoning_mission import Flown, fly

__all__ = ["admin", "host"]

START = datetime(2005, 6, 1, 14, 18, 35)
START_CLOCK = 51515
RED, BLUE = 1, 2
AIR, GROUND, SHIP, WEAPON, STRUCTURE = 1, 2, 3, 4, 5


def lua(value: Any, depth: int = 0) -> str:
    """Writes values like DCS does."""
    if isinstance(value, dict):
        indent = "\t" * (depth + 1)
        rows = [
            f"{indent}{f'[{k}]' if isinstance(k, int) else k} = {lua(v, depth + 1)},"
            f"{f' -- end of [{k}]' if isinstance(k, int) else ''}\n"
            for k, v in value.items()
        ]
        return "\n{\n" + "".join(rows) + "\t" * depth + "}"
    if isinstance(value, str):
        return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return str(value).lower() if isinstance(value, bool) else str(value)


def unit(
    role: str, object_id: int, unit_id: int, type_id: str, side: int, kind: int
) -> dict[str, Any]:
    return {
        f"{role}PilotName": type_id,
        f"{role}_unit_type": type_id,
        f"{role}_object_id": object_id,
        f"{role}_coalition": side,
        f"{role}_ws_type1": kind,
        f"{role}MissionID": str(unit_id),
    }


def log_text(events: list[dict[str, Any]], mark: float = 2e9) -> str:
    start = {"type": "mission start", "t": 0, "ta": START_CLOCK, "event_id": 1}
    rows = {i + 1: e for i, e in enumerate([start, *events])}
    return (
        'mission_file_path\t=\t"C:\\\\Missions\\\\retribution_nextturn.miz"\n'
        'callsign\t=\t"events = "\n'
        f"world_state = {lua({1: {'unitId': 1, 'events': {}}})} -- end of world_state\n"
        f"mission_file_mark\t=\t{int(mark)}\nmission_time\t=\t600\n"
        f"events = {lua(rows)} -- end of events\n"
    )


def read(events: list[dict[str, Any]]) -> MissionRecord:
    return MissionRecord(DebriefLog.from_text(log_text(events)), MissionRoster(0, {}))


JET = unit("initiator", 100, 7, "F-22A", BLUE, AIR)
AS_TARGET = {k.replace("initiator", "target"): v for k, v in JET.items()}
MIG = unit("target", 200, 8, "MiG-29S", RED, AIR)
TANK = unit("target", 300, 9, "T-90", RED, GROUND)


def deed(kind: str, event_id: int, time: float, cause: int = 0) -> dict[str, Any]:
    return {
        "type": kind,
        "event_id": event_id,
        "t": time,
        "linked_event_id": cause,
        "weapon": "AIM-120D3",
    }


def test_lua_values() -> None:
    text = (
        "skipped = \n{\n\tbroken = = ,\n}\n"
        'wanted = \n{ -- with } a brace\n\t[1] = {}, text = "a \\"b\\" \\\\ \\\nc \\065",'
        '\n\t["key"] = -1.5e-3; yes = true, no = false, none = nil,\n'
        "\todd = -nan(ind), huge = 1.#INF, whole = -7,\n"
        '\tlist = {"a", 2, true, {}},\n}'
    )
    assert read_globals(text, frozenset({"wanted", "missing"})) == {
        "wanted": {
            1: {},
            "text": 'a "b" \\ \nc A',
            "key": -0.0015,
            "yes": True,
            "no": False,
            "none": None,
            "odd": None,
            "huge": None,
            "whole": -7,
            "list": {1: "a", 2: 2, 3: True, 4: {}},
        }
    }


@pytest.mark.parametrize(
    "text",
    [
        "",
        "events = ",
        "events = 1",
        "events = {" + " " * 50_000,
        'events = {[1] = {type = "shot',
        "events = " + "{[1] = " * 5000,
        "events = {{} = 1}",
        "events = {[{}] = 1}",
        "events = {[1] 2}",
        log_text([deed("shot", 2, 1) | JET])[:-40],
    ],
)
def test_damaged_logs(text: str) -> None:
    with pytest.raises(DebriefLogError):
        DebriefLog.from_text(text)


def test_who_shot_what() -> None:
    record = read(
        [
            deed("shot", 2, 10) | JET | MIG,
            # At a place on the ground.
            deed("shot", 3, 11) | JET | unit("target", 0, 0, "point", 0, STRUCTURE),
            deed("hit", 4, 20, cause=2) | JET | MIG,
            deed("kill", 5, 20, cause=4) | JET | MIG,
            {"type": "score", "t": 20, "amount": 50, "comment": "air"} | JET,
            {"type": "crash", "t": 30} | unit("initiator", 200, 8, "MiG-29S", RED, AIR),
        ]
    )
    log = record.log
    assert log.mission_path.endswith("\\retribution_nextturn.miz")
    assert log.start_clock == START_CLOCK
    assert log.duration == 600
    first, second = record.results
    assert first.shot.weapon == "AIM-120D3"
    assert first.shot.actor is not None and first.shot.target is not None
    assert first.shot.actor.side is Player.BLUE
    assert first.shot.actor.unit_class is UnitClass.AIR
    assert first.shot.target.type_id == "MiG-29S"
    assert [h.time for h in first.hits] == [20]
    assert [k.event_id for k in first.kills] == [5]
    assert second.shot.target is None and not second.hits and not second.kills
    [loss] = record.losses
    assert loss.time == 20 and loss.is_confirmed


def test_losses_without_a_kill() -> None:
    def falls(kind: str, t: float, target: dict[str, Any]) -> dict[str, Any]:
        who = {k.replace("target", "initiator"): v for k, v in target.items()}
        return {"type": kind, "t": t} | who

    missile = unit("target", 400, 0, "AGM_88", BLUE, WEAPON)
    pilot = unit("target", 500, 0, "", RED, AIR)
    airfield = unit("target", 5000033, 0, "Hatay", RED, STRUCTURE)
    depot = unit("target", 600, 12, "Warehouse", RED, STRUCTURE)
    record = read(
        [
            deed("hit", 2, 10) | JET | MIG,
            falls("pilot dead", 15, MIG),
            falls("crash", 16, MIG),
            deed("hit", 3, 20) | JET | MIG,
            falls("dead", 30, TANK),
            deed("kill", 4, 40) | JET | missile,
            falls("dead", 41, missile),
            falls("dead", 50, pilot),
            falls("dead", 51, airfield),
            falls("dead", 52, depot),
        ]
    )
    probable, unexplained, building = record.losses
    assert building.victim.type_id == "Warehouse"
    assert probable.time == 15 and not probable.is_confirmed
    assert probable.cause is not None and probable.cause.event_id == 2
    assert unexplained.victim.type_id == "T-90" and unexplained.cause is None
    # It is still somebody's kill.
    assert len(record.log.kills) == 1


def test_players_guns_and_friendly_fire() -> None:
    viper = JET | {"initiatorPilotName": "Jane"}
    wingman = unit("target", 101, 0, "F-22A", BLUE, AIR)
    gun = {"weapon": "M-61"}
    record = read(
        [
            deed("start shooting", 2, 10) | viper | MIG | gun,
            deed("end shooting", 3, 12) | viper | gun | {"ammo_consumption": 27},
            deed("end shooting", 4, 13) | viper | gun,
            deed("start shooting", 5, 14) | viper | gun,
            deed("hit", 6, 15) | viper | wingman | gun,
            deed("hit", 7, 16) | viper | AS_TARGET | gun,
            deed("hit", 8, 17) | MIG,
        ]
    )
    bursts = record.log.bursts
    assert [(b.time, b.rounds) for b in bursts] == [(10, 27), (13, 0), (14, 0)]
    assert bursts[0].actor is not None and bursts[0].actor.player == "Jane"
    assert bursts[0].target is not None and bursts[0].target.player is None
    assert [h.is_friendly_fire for h in record.log.hits] == [True, False, False]
    assert record.log.hits[2].actor is None


def test_odd_entries_do_not_hide_the_others() -> None:
    carrier = {"place": "0845 | CVN-74", "comment": "WIRE# 2"}
    record = read(
        [
            {"type": "shot"},
            {"type": "shot", "t": "soon"},
            {"type": {}, "t": 1} | JET,
            {"type": "landing quality mark", "t": 5} | JET | carrier,
            {"type": "takeoff", "t": 2} | JET | {"initiator_ws_type1": 77},
            {"type": "takeoff", "t": 3} | JET | {"initiatorMissionID": "x"},
        ]
    )
    assert not record.log.shots
    odd, other, trap = record.log.incidents
    assert odd.who.unit_class is UnitClass.UNKNOWN and odd.who.unit_id == 7
    assert other.who.unit_id is None
    assert trap.kind is IncidentKind.TRAP
    assert (trap.place, trap.comment) == ("0845 | CVN-74", "WIRE# 2")


@pytest.fixture(scope="module")
def flown(campaign: Game, tmp_path_factory: pytest.TempPathFactory) -> Flown:
    folder = tmp_path_factory.mktemp("debrieflog")
    return fly(campaign, folder, ScriptedGroupsOption.NONE)


@pytest.fixture(scope="module")
def roster(flown: Flown) -> MissionRoster:
    assert flown.simulation.unit_map is not None
    return MissionRoster.of(flown.simulation.unit_map, START)


def by_name(roster: MissionRoster) -> dict[str, tuple[int, RosterEntry]]:
    return {entry.unit_name: (i, entry) for i, entry in roster.entries.items()}


def test_the_roster_has_the_ids_of_the_mission_file(
    flown: Flown, roster: MissionRoster
) -> None:
    with ZipFile(flown.folder / "mission.miz") as miz:
        text = miz.read("mission").decode("utf-8")
    written: dict[int, tuple[str, str]] = {}

    def look_in(value: Any) -> None:
        if isinstance(value, dict):
            if "unitId" in value and "type" in value and "heading" in value:
                written[value["unitId"]] = value["name"], value["type"]
            for inner in value.values():
                look_in(inner)

    look_in(dcs.lua.loads(text)["mission"]["coalition"])
    assert written
    assert written == {
        i: (entry.unit_name, entry.type_id) for i, entry in roster.entries.items()
    }


def test_events_are_tied_to_pilots_and_sites(
    flown: Flown, roster: MissionRoster
) -> None:
    unit_map = flown.simulation.unit_map
    assert unit_map is not None
    names = by_name(roster)
    name, flying = next(
        (n, a)
        for n, a in unit_map.aircraft.items()
        if a.pilot is not None
        and a.flight in a.flight.package.flights
        and a.flight.squadron.player.is_blue
    )
    site_name, site = next(
        (n, t)
        for n, t in unit_map.theater_objects.items()
        if n in names and t.theater_unit.ground_object.control_point.captured.is_red
    )
    unit_id, entry = names[name]
    site_id, site_entry = names[site_name]
    jet = unit("initiator", 1, unit_id, entry.type_id, BLUE, AIR)
    target = unit("target", 2, site_id, site_entry.type_id, RED, GROUND)
    stranger = unit("target", 3, 1_000_001, "Soldier M4", RED, GROUND)
    text = log_text(
        [deed("kill", 2, 10) | jet | target, deed("kill", 3, 11) | jet | stranger]
    )
    record = MissionRecord(DebriefLog.from_text(text), roster)
    first, second = record.log.kills
    who = record.who(first.actor)
    assert who is not None and flying.pilot is not None
    assert who.is_known and who.side is Player.BLUE
    assert who.pilot == flying.pilot.name
    assert who.squadron == str(flying.flight.squadron)
    assert who.flight_id == flying.flight.id
    assert who.task == str(flying.flight.flight_type)
    victim = record.who(first.target)
    assert victim is not None and victim.side is Player.RED
    assert victim.group == site.theater_unit.ground_object.name
    assert record.who(second.target) is None
    assert record.who(None) is None
    assert str(record).endswith(
        "2 of 2 shots, hits and kills are by units of the mission."
    )

    # Every kind of unit can be described, and the log is recognized.
    assert {e.side for e in roster.entries.values()} >= {Player.BLUE, Player.RED}
    assert roster.reason_against(record.log, 1e9) is None
    # Another unit can have the same id in another mission.
    other = text.replace(f'"{entry.type_id}"', '"Something else"')
    log = DebriefLog.from_text(other)
    assert MissionRecord(log, roster).who(log.kills[0].actor) is None
    assert roster.reason_against(log, 1e9) == "its units are others"


def test_logs_of_other_missions(roster: MissionRoster) -> None:
    unit_id, entry = next(iter(roster.entries.items()))
    shot = deed("shot", 2, 5) | unit("initiator", 1, unit_id, entry.type_id, BLUE, AIR)

    def reason(text: str, written_at: float = 1000) -> str | None:
        return roster.reason_against(DebriefLog.from_text(text), written_at)

    assert reason(log_text([shot], mark=1000)) is None
    assert reason(log_text([shot], mark=999)) is None
    assert reason(log_text([shot], mark=900)) == "its mission file is older"
    later = log_text([shot]).replace(f"ta = {START_CLOCK}", "ta = 60000")
    assert reason(later) == "its mission starts at another time"
    unmarked = log_text([shot]).replace("mission_file_mark", "something_else")
    assert reason(unmarked) is None
    assert reason(log_text([])) == "none of this mission's units did anything"


def write(path: Path, text: str, modified: float) -> None:
    path.parent.mkdir(exist_ok=True)
    path.write_text(text, encoding="utf-8")
    os.utime(path, (modified, modified))


def test_waiting_for_the_log(tmp_path: Path, roster: MissionRoster) -> None:
    path = tmp_path / "Logs" / "debrief.log"
    found: list[MissionRecord] = []
    thread = DebriefLogThread(found.append, roster, 1000, path)
    unit_id, entry = next(iter(roster.entries.items()))
    shot = deed("shot", 2, 5) | unit("initiator", 1, unit_id, entry.type_id, BLUE, AIR)
    text = log_text([shot])

    def look() -> int:
        thread.check()
        thread.check()
        thread.check()
        return len(found)

    assert look() == 0
    write(path, text, 900)
    assert look() == 0
    # Only once it stops growing.
    write(path, text[:-50], 1100)
    thread.check()
    write(path, text, 1101)
    thread.check()
    assert not found
    assert look() == 1
    write(path, text[:-50], 1200)
    assert look() == 1
    write(path, log_text([shot], mark=500), 1300)
    assert look() == 1
    # The same mission, flown again.
    write(path, log_text([shot, shot]), 1400)
    assert look() == 2
    assert len(found[1].log.shots) == 2
    thread.stop()
    write(path, text, 1500)
    assert look() == 2


def test_the_thread_gives_up_some_time(tmp_path: Path, roster: MissionRoster) -> None:
    thread = DebriefLogThread(
        lambda _: None, roster, 1000, tmp_path / "x", interval=0.01
    )
    thread.stop_after(0.05)
    thread.start()
    thread.join(5)
    assert not thread.is_alive()


@pytest.fixture
def no_log(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """The tests look for the log themselves, at the right moment."""
    monkeypatch.setattr(DebriefLogThread, "start", lambda _: None)
    debrief_log_path().unlink(missing_ok=True)
    yield
    debrief_log_path().unlink(missing_ok=True)


def dcs_writes_log(host: FakeOwner, time: float = 10) -> None:
    """And waits until the host has it."""
    thread = host._log_thread
    assert thread is not None
    roster = thread._roster
    unit_id, entry = next(
        (i, e) for i, e in roster.entries.items() if e.pilot is not None
    )
    shot = deed("shot", 2, time) | unit(
        "initiator", 1, unit_id, entry.type_id, BLUE, AIR
    )
    path = debrief_log_path()
    path.parent.mkdir(exist_ok=True)
    text = log_text([shot]).replace(str(START_CLOCK), str(int(roster.start_clock)))
    path.write_text(text, encoding="utf-8")
    thread.check()
    thread.check()
    host.executor.submit(lambda: None).result()


def kept(host: FakeOwner) -> MissionRecord | None:
    """A call, so that mypy doesn't expect it to stay the same."""
    return host.last_record


def accept(admin: TestClient, host: FakeOwner, monkeypatch: pytest.MonkeyPatch) -> None:
    """Without planning the next turn, which takes long."""
    game = host.game
    assert game is not None

    def pass_turn() -> None:
        for side in game.coalitions:
            side.ready_turn = None

    monkeypatch.setattr(game, "pass_turn", pass_turn)
    ok(admin.post("/api/host/accept-results", json={"turn": game.turn}))


def is_looking(host: FakeOwner) -> bool:
    return host._log_thread is not None


def test_the_log_is_kept_with_the_results(
    admin: TestClient, host: FakeOwner, monkeypatch: pytest.MonkeyPatch, no_log: None
) -> None:
    take_off(admin, host)
    game = host.game
    assert game is not None
    dcs_writes_log(host)
    assert kept(host) is None
    finish_mission(admin)
    accept(admin, host, monkeypatch)
    record = kept(host)
    assert record is not None
    shooter = record.who(record.log.shots[0].actor)
    assert shooter is not None and shooter.pilot is not None
    # If a server flies it once more, that isn't what was accepted.
    assert not is_looking(host)

    take_off(admin, host)
    dcs_writes_log(host, time=30)
    # Until the new results are accepted, the last ones are shown.
    assert kept(host) is record
    thread = host._log_thread
    assert thread is not None
    ok(admin.post("/api/host/abort-mission"))
    assert host.mission.phase is MissionPhase.PLANNING
    thread._callback(record)
    host.executor.submit(lambda: None).result()
    assert kept(host) is record and host._record is None
    host.executor.submit(host.use_game, game).result()
    assert kept(host) is None


def test_flying_the_mission_again_before_accepting(
    admin: TestClient, host: FakeOwner, monkeypatch: pytest.MonkeyPatch, no_log: None
) -> None:
    take_off(admin, host)
    game, loop = host.game, host.game_loop
    assert game is not None and loop is not None

    def results(ended: bool) -> None:
        debriefing = loop.sim.debrief({**empty_results(), "mission_ended": ended})
        host.executor.submit(host._receive_results, host._poller, debriefing).result()

    results(True)
    dcs_writes_log(host, time=10)
    results(False)
    results(True)
    accept(admin, host, monkeypatch)
    # Not the one of the first time.
    assert kept(host) is None
    dcs_writes_log(host, time=20)
    record = kept(host)
    assert record is not None and record.log.shots[0].time == 20
    assert not is_looking(host)


def test_take_off_does_not_depend_on_the_log(
    admin: TestClient, host: FakeOwner, monkeypatch: pytest.MonkeyPatch, no_log: None
) -> None:
    def fail(*_: Any) -> None:
        raise RuntimeError("Something broke")

    monkeypatch.setattr(MissionRoster, "of", fail)
    take_off(admin, host)
    assert host.mission.phase is MissionPhase.FLYING
    finish_mission(admin)
    assert host.game is not None
    accept(admin, host, monkeypatch)
    assert kept(host) is None


def test_the_last_mission_of_a_campaign(
    admin: TestClient,
    host: FakeOwner,
    browsers: Browsers,
    monkeypatch: pytest.MonkeyPatch,
    no_log: None,
) -> None:
    take_off(admin, host)
    game = host.game
    assert game is not None
    monkeypatch.setattr(game, "check_win_loss", lambda: TurnState.WIN)
    finish_mission(admin)
    accept(admin, host, monkeypatch)
    assert host.game is None and host.last_report is not None
    assert kept(host) is None
    dcs_writes_log(host)
    assert kept(host) is not None
    state = ok(browsers.signed_in(AccountId.BLUE_GENERAL).get("/api/host/state"))
    assert state["has_debriefing"]


def test_failing_to_process_results(
    admin: TestClient, host: FakeOwner, monkeypatch: pytest.MonkeyPatch, no_log: None
) -> None:
    take_off(admin, host)
    game = host.game
    assert game is not None
    finish_mission(admin)

    def fail() -> None:
        raise RuntimeError("Something broke")

    monkeypatch.setattr(game, "pass_turn", fail)
    with pytest.raises(RuntimeError):
        host.executor.submit(host.accept_results, game.turn).result()
    assert not is_looking(host)
