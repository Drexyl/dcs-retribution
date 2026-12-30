"""The status cards, messages, package lists and the app's own window."""

from __future__ import annotations

import pickle
from collections.abc import Iterator
from io import BytesIO
from typing import Any, cast
from unittest.mock import MagicMock

import pytest
from PIL import Image

from game import Game
from game.ato import Flight, Package
from game.ato.flightplans.planningerror import PlanningError
from game.ato.flightplans.rtb import RtbFlightPlan
from game.ato.flightstate import Killed, Navigating
from game.balance import economic_strength, forces_strength
from game.coalition import Coalition
from game.commands.revisions import REVISIONS
from game.infos.information import Information
from game.server.auth import AccountId
from game.server.dependencies import GameContext, QtContext
from game.server.desktop import DesktopAction, DesktopState
from game.server.eventstream.models import GameUpdateEventsJs
from game.sim import GameUpdateEvents
from game.sim.simspeedsetting import SimSpeedSetting
from game.theater import Player
from game.viewer import VIEWERS
from .conftest import Browsers, FakeOwner


@pytest.fixture
def messages(campaign: Game) -> Iterator[None]:
    before = list(campaign.informations)
    campaign.informations = []
    yield
    campaign.informations = before


def _counts(coalition: Coalition) -> dict[Any, tuple[int, int]]:
    return {
        s: (s.untasked_aircraft, len(s.available_pilots))
        for s in coalition.air_wing.iter_squadrons()
    }


def _cloneable(coalition: Coalition, monkeypatch: pytest.MonkeyPatch) -> Package:
    """Returns a package, with enough spare aircraft to clone it."""
    package = next(p for p in coalition.ato.packages if p.flights)
    for squadron in {f.squadron for f in package.flights}:
        monkeypatch.setattr(squadron, "untasked_aircraft", 20)
    return package


def _listed(client: Any, package_id: object) -> Any:
    for ato in client.get("/api/ato/").json():
        for package in ato["packages"]:
            if package["id"] == str(package_id):
                return package
    return None


def _post(client: Any, path: str, revision: str) -> Any:
    return client.post(f"/api/ato/{path}", headers={"If-Match": revision})


def test_each_side_sees_its_own_overview(browsers: Browsers, campaign: Game) -> None:
    blue = browsers.signed_in(AccountId.BLUE_OFFICER).get("/api/overview").json()
    red = browsers.signed_in(AccountId.RED_OFFICER).get("/api/overview").json()
    admin = browsers.signed_in(AccountId.ADMIN).get("/api/overview").json()
    assert blue["player_faction"] == red["enemy_faction"] == "USA 2005"
    assert red["player_faction"] == blue["enemy_faction"] == "Russia 1990"
    assert blue["budget"] == round(campaign.blue.budget, 2)
    assert red["budget"] == round(campaign.red.budget, 2)
    assert [w["level"] for w in blue["weather"]["winds"]] == ["GL", "FL08", "FL26"]
    assert blue["air_superiority"] == "gathering intel"
    assert [r["side"] for r in blue["ready"]] == ["Blue"]
    assert [r["side"] for r in red["ready"]] == ["Red"]
    assert [r["side"] for r in admin["ready"]] == ["Blue", "Red"]
    assert admin["side"] == "Blue"


def test_nothing_is_shown_without_a_campaign(
    browsers: Browsers, owner: FakeOwner, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(owner, "game", None)
    client = browsers.signed_in(AccountId.ADMIN)
    assert client.get("/api/overview").json() is None
    assert client.get("/api/ato/").json() == client.get("/api/messages").json() == []


def test_strengths_are_put_into_words() -> None:
    assert forces_strength(5, 0) == "enemy eliminated"
    assert forces_strength(1, 2) == "outnumbered"
    assert forces_strength(7, 10) == "slightly outnumbered"
    assert forces_strength(10, 10) == "evenly matched"
    assert forces_strength(13, 10) == "slight advantage"
    assert forces_strength(20, 10) == "strong advantage"
    assert economic_strength(0, 10) == "strong disadvantage"
    assert economic_strength(1, 0) == "enemy economy ruined"


def test_messages_reach_only_their_side(
    browsers: Browsers, campaign: Game, messages: None
) -> None:
    campaign.message("Blue secret", side=Player.BLUE)
    campaign.message("OPFOR repairs", side=Player.RED, for_red=("We repair", ""))
    campaign.message("Taken", "ours", side=Player.NEUTRAL, for_red=("Lost", "theirs"))
    campaign.informations.append(Information("Unlabelled", turn=0))

    def titles(account: AccountId) -> list[str]:
        client = browsers.signed_in(account)
        found = [m["title"] for m in client.get("/api/messages").json()]
        overview = client.get("/api/overview").json()
        assert overview["message_count"] == len(found)
        return found

    assert titles(AccountId.BLUE_GENERAL) == ["Taken", "Blue secret"]
    assert titles(AccountId.RED_COMMANDER) == ["Lost", "We repair"]
    assert titles(AccountId.ADMIN) == [
        "Unlabelled",
        "Taken",
        "OPFOR repairs",
        "Blue secret",
    ]


def test_clone_and_cancel_a_package(
    browsers: Browsers, campaign: Game, monkeypatch: pytest.MonkeyPatch
) -> None:
    package = _cloneable(campaign.blue, monkeypatch)
    before = _counts(campaign.blue)
    count = len(campaign.blue.ato.packages)
    client = browsers.signed_in(AccountId.BLUE_GENERAL)
    listed = _listed(client, package.id)
    assert listed["description"].endswith(package.target.name)

    cloned = _post(client, f"packages/{package.id}/clone", listed["revision"])
    assert cloned.status_code == 200
    clone = _listed(client, cloned.json()["package_id"])
    assert clone["flights"][0]["id"] == cloned.json()["flight_id"]
    assert len(clone["flights"]) == len(package.flights)
    assert len(campaign.blue.ato.packages) == count + 1
    assert _counts(campaign.blue) != before

    for account, status in (
        (AccountId.BLUE_OFFICER, 403),
        (AccountId.RED_COMMANDER, 404),
    ):
        other = browsers.signed_in(account)
        path = f"packages/{clone['id']}/cancel"
        assert _post(other, path, clone["revision"]).status_code == status

    stale = _post(client, f"packages/{clone['id']}/cancel", "stale")
    assert stale.status_code == 409
    done = _post(client, f"packages/{clone['id']}/cancel", clone["revision"])
    assert done.status_code == 204
    assert _listed(client, clone["id"]) is None
    assert {s: a for s, (a, _) in _counts(campaign.blue).items()} == {
        s: a for s, (a, _) in before.items()
    }


def test_clone_and_cancel_a_flight(
    browsers: Browsers, campaign: Game, monkeypatch: pytest.MonkeyPatch
) -> None:
    package = _cloneable(campaign.red, monkeypatch)
    flight = package.flights[0]
    count = len(package.flights)
    client = browsers.signed_in(AccountId.RED_GENERAL)
    [listed] = [
        f for f in _listed(client, package.id)["flights"] if f["id"] == str(flight.id)
    ]
    response = _post(client, f"flights/{flight.id}/clone", listed["revision"])
    assert response.status_code == 200
    assert response.json()["package_id"] == str(package.id)
    clone = package.flights[-1]
    assert response.json()["flight_id"] == str(clone.id)
    assert len(clone.flight_plan.waypoints) == len(flight.flight_plan.waypoints)

    revision = _listed(client, package.id)["flights"][-1]["revision"]
    assert _post(client, f"flights/{clone.id}/cancel", revision).status_code == 204
    assert len(package.flights) == count
    assert _post(client, f"flights/{clone.id}/cancel", revision).status_code == 404


def test_changing_a_flight_makes_its_package_stale(campaign: Game) -> None:
    package = campaign.blue.ato.packages[0]
    before = REVISIONS.of(package.id)
    REVISIONS.record(GameUpdateEvents().update_flight(package.flights[0]))
    assert REVISIONS.of(package.id) != before


def _start(campaign: Game, flight: Flight) -> None:
    flight.set_state(
        Navigating(flight, campaign.settings, waypoint_index=1, has_aborted=False)
    )


@pytest.fixture
def cloned(campaign: Game, monkeypatch: pytest.MonkeyPatch) -> Iterator[Package]:
    """A package to try things on, removed afterwards."""
    package = Package.clone_package(_cloneable(campaign.blue, monkeypatch))
    package.auto_asap = True
    campaign.blue.ato.add_package(package)
    yield package
    if package in campaign.blue.ato.packages:
        campaign.blue.ato.remove_package(package)


def test_a_started_flight_is_sent_home_and_can_be_cloned(
    browsers: Browsers, campaign: Game, cloned: Package
) -> None:
    flight = cloned.flights[0]
    _start(campaign, flight)
    tot = cloned.time_over_target
    client = browsers.signed_in(AccountId.BLUE_COMMANDER)
    listed = _listed(client, cloned.id)["flights"][0]
    assert not listed["cancelable"]
    path = f"flights/{flight.id}"
    assert _post(client, f"{path}/cancel", listed["revision"]).status_code == 204
    assert isinstance(flight.flight_plan, RtbFlightPlan)
    # The others are on their way already.
    assert cloned.time_over_target == tot

    revision = _listed(client, cloned.id)["flights"][0]["revision"]
    response = _post(client, f"{path}/clone", revision)
    assert response.status_code == 200
    assert not isinstance(cloned.flights[-1].flight_plan, RtbFlightPlan)
    assert _listed(client, cloned.id)["flights"][-1]["cancelable"]


def test_a_custom_plan_can_be_cloned(
    browsers: Browsers, campaign: Game, cloned: Package
) -> None:
    flight = cloned.flights[0]
    flight.degrade_to_custom_flight_plan()
    client = browsers.signed_in(AccountId.BLUE_COMMANDER)
    revision = _listed(client, cloned.id)["flights"][0]["revision"]
    path = f"flights/{flight.id}/clone"
    assert _post(client, path, revision).status_code == 200
    copy = cloned.flights[-1].flight_plan
    assert copy.is_custom
    assert [w.position for w in copy.waypoints] == [
        w.position for w in flight.flight_plan.waypoints
    ]
    assert copy.waypoints[1] is not flight.flight_plan.waypoints[1]
    # Editing the clone must survive its plan being built again.
    copy.layout.custom_waypoints.pop()
    edited = len(copy.waypoints)
    cloned.flights[-1].recreate_flight_plan()
    assert len(cloned.flights[-1].flight_plan.waypoints) == edited
    flights = client.get("/api/flights/?with_waypoints=true")
    assert flights.status_code == 200
    assert _listed(client, cloned.id) is not None


def test_a_lost_flight_does_not_stop_the_rest_of_a_cancel(
    browsers: Browsers, campaign: Game, cloned: Package
) -> None:
    lost = cloned.flights[-1]
    lost.set_state(Killed(lost.departure.position, lost, campaign.settings))
    client = browsers.signed_in(AccountId.BLUE_COMMANDER)
    listed = _listed(client, cloned.id)
    path = f"flights/{lost.id}/cancel"
    refused = _post(client, path, listed["flights"][-1]["revision"])
    assert refused.status_code == 400
    path = f"packages/{cloned.id}/cancel"
    assert _post(client, path, listed["revision"]).status_code == 204
    assert cloned.flights == [lost]


@pytest.mark.parametrize("error", [PlanningError("No route."), AssertionError()])
def test_a_flight_that_cannot_be_planned_is_not_cloned(
    error: Exception,
    browsers: Browsers,
    campaign: Game,
    cloned: Package,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail(*_args: object) -> None:
        raise error

    monkeypatch.setattr(Flight, "copy_flight_plan", fail)
    before, count = _counts(campaign.blue), len(cloned.flights)
    client = browsers.signed_in(AccountId.BLUE_COMMANDER)
    listed = _listed(client, cloned.id)
    path = f"flights/{cloned.flights[0].id}/clone"
    response = _post(client, path, listed["flights"][0]["revision"])
    assert response.status_code == 400
    if isinstance(error, PlanningError):
        path = f"packages/{cloned.id}/clone"
        assert _post(client, path, listed["revision"]).status_code == 400
    assert len(cloned.flights) == count
    assert _counts(campaign.blue) == before


def test_a_clone_that_fails_halfway_gives_the_aircraft_back(
    browsers: Browsers, campaign: Game, monkeypatch: pytest.MonkeyPatch
) -> None:
    package = next(p for p in campaign.blue.ato.packages if len(p.flights) > 1)
    last = package.flights[-1].squadron
    for flight in package.flights[:-1]:
        # Enough for all but the last flight.
        squadron = flight.squadron
        if squadron is not last:
            monkeypatch.setattr(squadron, "untasked_aircraft", 10)
    ahead = sum(f.count for f in package.flights[:-1] if f.squadron is last)
    monkeypatch.setattr(last, "untasked_aircraft", ahead)
    before = _counts(campaign.blue)
    client = browsers.signed_in(AccountId.BLUE_GENERAL)
    revision = _listed(client, package.id)["revision"]
    response = _post(client, f"packages/{package.id}/clone", revision)
    assert response.status_code == 400
    assert "enough aircraft" in response.json()["detail"]
    assert _counts(campaign.blue) == before


def test_a_package_still_being_made_cannot_be_changed(
    browsers: Browsers, campaign: Game, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = _cloneable(campaign.blue, monkeypatch)
    unsaved = Package.clone_package(source)
    flight = unsaved.flights[0]
    client = browsers.signed_in(AccountId.BLUE_GENERAL)
    try:
        path = f"flights/{flight.id}/cancel"
        response = _post(client, path, REVISIONS.of(flight.id))
        assert response.status_code == 400
        assert flight in unsaved.flights
    finally:
        for f in list(unsaved.flights):
            unsaved.remove_flight(f)


def test_planning_closes_while_the_mission_is_flown(
    browsers: Browsers, campaign: Game, owner: FakeOwner
) -> None:
    owner.lock_reason = "The mission is being flown."
    client = browsers.signed_in(AccountId.BLUE_GENERAL)
    package = campaign.blue.ato.packages[0]
    revision = _listed(client, package.id)["revision"]
    response = _post(client, f"packages/{package.id}/cancel", revision)
    assert (response.status_code, response.json()["detail"]) == (
        503,
        owner.lock_reason,
    )
    assert client.get("/api/overview").json()["in_mission"]
    assert package in campaign.blue.ato.packages


def test_only_a_sides_own_changes_are_announced(campaign: Game) -> None:
    events = GameUpdateEvents().update_flight(campaign.blue.ato.packages[0].flights[0])
    events.update_status(Player.BLUE)
    for account, expected in (
        (AccountId.BLUE_OFFICER, True),
        (AccountId.RED_COMMANDER, False),
        (AccountId.ADMIN, True),
    ):
        seen = GameUpdateEventsJs.from_events(events, campaign, VIEWERS[account], False)
        assert seen.ato_changed is seen.status_changed is expected


def test_a_commander_marks_only_their_own_side_ready(
    browsers: Browsers, campaign: Game
) -> None:
    def mark(account: AccountId, side: str, turn: str, ready: bool = True) -> int:
        response = browsers.signed_in(account).put(
            f"/api/sides/{side}/ready",
            json={"ready": ready},
            headers={"If-Match": turn},
        )
        return response.status_code

    turn = str(campaign.turn)
    assert mark(AccountId.BLUE_COMMANDER, "Blue", turn) == 204
    assert mark(AccountId.BLUE_COMMANDER, "Red", turn) == 403
    assert mark(AccountId.BLUE_GENERAL, "Blue", turn) == 403
    assert mark(AccountId.BLUE_COMMANDER, "Blue", str(campaign.turn - 1)) == 409
    assert (campaign.blue.is_ready, campaign.red.is_ready) == (True, False)
    campaign.turn += 1
    try:
        assert not campaign.blue.is_ready
    finally:
        campaign.turn -= 1
    assert mark(AccountId.ADMIN, "Blue", turn, ready=False) == 204
    assert not campaign.blue.is_ready


def test_thumbnails(browsers: Browsers, campaign: Game) -> None:
    client = browsers.signed_in(AccountId.RED_OFFICER)
    names = {
        f["thumbnail"]
        for ato in client.get("/api/ato/").json()
        for p in ato["packages"]
        for f in p["flights"]
    } - {None}
    assert names
    response = client.get(f"/api/units/aircraft/{names.pop()}/thumbnail")
    assert response.headers["content-type"] == "image/jpeg"
    with Image.open(BytesIO(response.content)) as image:
        assert image.size == (168, 84)
    for name in ("nothing", "..%2f..%2ficon", "..%5c..%5cicon"):
        path = f"/api/units/aircraft/{name}/thumbnail"
        assert client.get(path).status_code == 404


def test_the_window_can_be_controlled_from_its_page(
    browsers: Browsers, campaign: Game, monkeypatch: pytest.MonkeyPatch
) -> None:
    qt = QtContext.get()
    monkeypatch.setattr(qt, "state", lambda: DesktopState(True, 5))
    client = browsers.signed_in(AccountId.ADMIN, desktop=True)
    assert client.get("/api/qt/state").json()["sim_speed"] == 5

    run = cast(MagicMock, qt.run_action)
    assert client.post("/api/qt/actions/save").status_code == 200
    run.assert_called_once_with(DesktopAction.SAVE, None)
    # A second click must not end a second turn.
    assert client.post("/api/qt/actions/pass_turn").status_code == 400
    assert client.post("/api/qt/actions/pass_turn?turn=3").status_code == 200
    run.assert_called_with(DesktopAction.PASS_TURN, 3)

    package = campaign.red.ato.packages[0]
    client.post(f"/api/qt/edit/package/{package.id}")
    cast(MagicMock, qt.edit_package).assert_called_once_with(package, Player.RED)
    client.put("/api/qt/ato", json={"side": "Red"})
    cast(MagicMock, qt.show_ato).assert_called_once_with(Player.RED)
    assert client.put("/api/qt/ato", json={"side": "Neutral"}).status_code == 400

    # The clock can't run before the campaign begins.
    assert campaign.turn == 0
    assert client.put("/api/qt/sim-speed", json={"speed": 5}).status_code == 400
    monkeypatch.setattr(campaign, "turn", 1)
    assert client.put("/api/qt/sim-speed", json={"speed": 3}).status_code == 400
    assert client.put("/api/qt/sim-speed", json={"speed": 5}).status_code == 200
    cast(MagicMock, qt.set_sim_speed).assert_called_once_with(SimSpeedSetting.X5)


def test_actions_need_a_campaign(
    browsers: Browsers, owner: FakeOwner, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(owner, "game", None)
    client = browsers.signed_in(AccountId.ADMIN, desktop=True)
    assert client.post("/api/qt/actions/new_game").status_code == 200
    assert client.post("/api/qt/actions/save").status_code == 404
    assert GameContext.get() is None


def test_older_saves_load(campaign: Game) -> None:
    info = Information("Old", "message", 3)
    del info.side, info.for_red
    loaded = pickle.loads(pickle.dumps(info))
    assert loaded.side is loaded.for_red is None

    package = Package(campaign.theater.controlpoints[0], campaign.db.flights)
    state = dict(package.__dict__)
    del state["id"]
    old = Package.__new__(Package)
    old.__setstate__(state)
    assert old.id and old.id != package.id
    assert old.target is package.target

    side = Coalition.__new__(Coalition)
    side.__setstate__({"player": Player.BLUE, "game": campaign})
    assert side.ready_turn is None
    assert not side.is_ready
