"""What each account is shown of the mission being flown."""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from pathlib import Path
from time import sleep
from typing import Any

import pytest

from game import Game
from game.livemission import LiveDataThread, LiveFileError, LivePicture, LiveTracker
from game.livemission.tracker import has_orders
from game.missiongenerator.scriptedgroups import ScriptedGroupsOption
from game.server.auth import AccountId
from game.server.eventstream.models import GameUpdateEventsJs
from game.sim import GameUpdateEvents
from game.viewer import VIEWERS
from .conftest import Browsers, FakeOwner
from .test_reckoning_mission import Flown, fly, script_errors

ADMIN, BLUE, RED = (
    AccountId.ADMIN,
    AccountId.BLUE_OFFICER,
    AccountId.RED_COMMANDER,
)


@pytest.fixture(scope="module")
def flown(campaign: Game, tmp_path_factory: pytest.TempPathFactory) -> Iterator[Flown]:
    result = fly(campaign, tmp_path_factory.mktemp("live"), ScriptedGroupsOption.NONE)
    result.world.advance(10)
    yield result


@pytest.fixture
def data(flown: Flown) -> dict[str, Any]:
    text = (flown.folder / "live.json").read_text(encoding="utf-8")
    loaded: dict[str, Any] = json.loads(text)
    return loaded


@pytest.fixture
def tracker(flown: Flown, owner: FakeOwner) -> LiveTracker:
    assert flown.simulation.unit_map is not None
    owner.live = LiveTracker(flown.simulation.unit_map)
    return owner.live


def show(tracker: LiveTracker, data: dict[str, Any]) -> None:
    tracker.update(LivePicture.from_json(json.dumps(data)))


def live(browsers: Browsers, account: AccountId) -> Any:
    response = browsers.signed_in(account).get("/api/live")
    assert response.status_code == 200, response.text
    return response.json()


def flight_unit(data: dict[str, Any], flown: Flown, side: int) -> list[Any]:
    assert flown.simulation.unit_map is not None
    aircraft = flown.simulation.unit_map.aircraft
    found: list[Any] = next(
        u
        for u in data["units"]
        if u[0] in aircraft
        and u[2] == side
        and u[3] == 0
        and has_orders(aircraft[u[0]].flight)
    )
    return found


def test_a_real_mission(
    flown: Flown, data: dict[str, Any], tracker: LiveTracker, browsers: Browsers
) -> None:
    assert script_errors(flown.world) == []
    assert flown.simulation.unit_map is not None
    aircraft = flown.simulation.unit_map.aircraft
    spare = {n for n, a in aircraft.items() if not has_orders(a.flight)}
    for unit in data["units"]:
        # The stand-in for DCS doesn't know that these are parked.
        if unit[0] in spare:
            unit[9] = False
    assert data["mission"] == flown.simulation.unit_map.mission_id
    show(tracker, data)
    everything = live(browsers, ADMIN)
    assert live(browsers, ADMIN) == everything and not everything["silent"]
    tracker.silent = True
    assert live(browsers, ADMIN)["silent"]
    assert len({u["side"] for u in everything["units"]}) >= 2
    flight_ids = {str(f.id) for f in flown.game.db.flights.objects.values()}
    # Drones that guide ground forces belong to no flight.
    planes = [u for u in everything["units"] if u["flight_id"]]
    assert planes and {p["flight_id"] for p in planes} <= flight_ids
    for plane in planes:
        assert plane["label"] and plane["type"]
    # What stands where the campaign's map shows it already is left out.
    shown = {u.name for u in tracker.units(LivePicture.from_json(json.dumps(data)))}
    still = flown.simulation.unit_map.theater_objects
    standing = {u[0] for u in data["units"] if u[3] == 2 and u[0] in still}
    assert spare and standing
    assert not (spare | standing) & shown


def test_each_side_sees_only_what_it_detects(
    flown: Flown, data: dict[str, Any], tracker: LiveTracker, browsers: Browsers
) -> None:
    blue, red = flight_unit(data, flown, 2), flight_unit(data, flown, 1)
    data["units"] = [blue, red]
    show(tracker, data)
    assert len(live(browsers, ADMIN)["units"]) == 2
    for account, own in ((BLUE, blue), (RED, red)):
        [seen] = live(browsers, account)["units"]
        assert seen["id"] == str(tracker.id_of(own[0]))

    red[-1] = 1
    show(tracker, data)
    [contact] = [
        u
        for u in live(browsers, BLUE)["units"]
        if u["id"] == str(tracker.id_of(red[0]))
    ]
    secrets = ("type", "label", "flight_id")
    assert [contact[s] for s in secrets] == [None, None, None]
    assert contact["kind"] == "plane"

    red[-1] = 2
    show(tracker, data)
    text = browsers.signed_in(BLUE).get("/api/live").text
    identity = tracker.identify(red[0], red[1])
    assert json.dumps(identity.type_name) in text
    assert str(identity.flight_id) not in text
    assert red[0] not in text and identity.label not in text


def test_losses(
    flown: Flown, data: dict[str, Any], tracker: LiveTracker, browsers: Browsers
) -> None:
    blue, red = flight_unit(data, flown, 2), flight_unit(data, flown, 1)
    data["units"] = []
    data["losses"] = [
        [60, red[0], red[1], 1, 0, red[4], red[5], None, None, 0],
        [70, blue[0], blue[1], 2, 0, blue[4], blue[5], red[0], 1, 0],
    ]
    show(tracker, data)
    assert len(live(browsers, ADMIN)["losses"]) == 2
    # Blue lost one, and doesn't know that Red did too, or who shot it down.
    [own] = live(browsers, BLUE)["losses"]
    assert own["time"] == 70 and own["label"] and own["killer"] is None
    first, second = live(browsers, RED)["losses"]
    assert first["label"] and second["label"] is None and second["type"] is None
    assert second["killer"] == tracker.identify(red[0], "").label


def test_nothing_without_a_mission(browsers: Browsers, owner: FakeOwner) -> None:
    assert owner.live is None
    assert live(browsers, ADMIN) is None


def test_a_mission_that_starts_again(
    flown: Flown, data: dict[str, Any], tracker: LiveTracker
) -> None:
    parked = flight_unit(data, flown, 2)
    parked[0], parked[9] = "Somebody else's", False
    data["units"] = [parked]

    def shown() -> int:
        picture = LivePicture.from_json(json.dumps(data))
        tracker.update(picture)
        return len(list(tracker.units(picture)))

    assert shown() == 0
    parked[4] += 500
    data["time"] += 5
    assert shown() == 1
    data["time"] = 1
    assert shown() == 0


def test_everyone_is_told_that_there_is_news() -> None:
    for viewer in VIEWERS.values():
        events = GameUpdateEvents(live_changed=True)
        assert GameUpdateEventsJs.from_events(events, None, viewer, False).live_changed


def write(path: Path, text: str, modified: float) -> None:
    path.write_text(text, encoding="utf-8")
    os.utime(path, (modified, modified))


def test_reading_the_file(tmp_path: Path) -> None:
    path, pictures = tmp_path / "live.json", list[LivePicture]()
    silences: list[int] = []
    reader = LiveDataThread(
        pictures.append, lambda: silences.append(1), "this", 1000, path, silence=0
    )
    good: dict[str, Any] = {
        "version": 1,
        "mission": "this",
        "time": 5,
        "clock": 6,
        "ended": False,
    }
    good |= {"units": [], "losses": []}
    reader.check()
    # From before this mission was written.
    write(path, json.dumps(good), 999)
    reader.check()
    # From an earlier mission, which a server still runs.
    write(path, json.dumps(good | {"mission": "earlier"}), 1001)
    reader.check()
    # DCS is still writing it.
    write(path, json.dumps(good)[:-5], 1002)
    reader.check()
    path.write_bytes(json.dumps(good).encode()[:-5] + b"\xc3")
    os.utime(path, (1002, 1002))
    reader.check()
    assert pictures == [] and silences == []
    write(path, json.dumps(good), 1002)
    reader.check()
    sleep(0.05)
    reader.check()
    reader.check()
    assert [p.time for p in pictures] == [5]
    assert silences == [1]


@pytest.mark.parametrize(
    "text",
    [
        "",
        "[]",
        "{}",
        '{"version": 2}',
        '{"version":1,"mission":"a","time":NaN,"clock":1,"ended":false,"units":[],"losses":[]}',
        '{"version":1,"mission":"a","time":1,"clock":1,"ended":false,"units":1,"losses":[]}',
    ],
)
def test_damaged_files(text: str) -> None:
    with pytest.raises(LiveFileError):
        LivePicture.from_json(text)


def test_one_odd_entry_does_not_hide_the_others() -> None:
    good = ["A", "T-90", 1, 2, 5, 6, 0, 0, 0, False, False, 0]
    text = {"version": 1, "mission": "a", "time": 1, "clock": 1, "ended": False}
    odd = [[1], None, [*good[:3], 9, *good[4:]], [*good[:4], "x", *good[5:]]]
    odd.append([*good[:4], 3e7, *good[5:]])
    picture = LivePicture.from_json(
        json.dumps({**text, "units": [*odd, good], "losses": [[1]]})
    )
    assert [u.name for u in picture.units] == ["A"] and not picture.losses


def test_an_unknown_site_shows_once_it_is_detected(
    flown: Flown,
    data: dict[str, Any],
    tracker: LiveTracker,
    browsers: Browsers,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert flown.simulation.unit_map is not None
    sites = flown.simulation.unit_map.theater_objects
    unit = next(u for u in data["units"] if u[0] in sites and u[2] == 1 and u[3] == 2)
    data["units"] = [unit]
    unit[-1] = 2
    show(tracker, data)
    assert live(browsers, BLUE)["units"] == []
    monkeypatch.setattr("game.server.live.models.can_target", lambda *_: False)
    show(tracker, data)
    assert len(live(browsers, BLUE)["units"]) == 1
    unit[-1] = 0
    show(tracker, data)
    assert live(browsers, BLUE)["units"] == []
