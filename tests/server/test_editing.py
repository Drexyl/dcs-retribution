"""Two people editing at once, live updates, and the thread that owns the game."""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any
from uuid import UUID, uuid4

import pytest
from starlette.websockets import WebSocketDisconnect

from game import Game
from game.commands.command import Command, CommandContext
from game.commands.dispatcher import CommandDispatcher
from game.commands.errors import BusyError, InvalidCommandError, StaleRevisionError
from game.commands.revisions import REVISIONS, RevisionTracker
from game.server import EventStream
from game.server.auth import ADMIN_VIEWER, AccountId, AuthContext
from game.sim import GameUpdateEvents
from game.theater import Player
from game.viewer import Permission
from .conftest import Browsers, FakeOwner

ORIGIN = {"origin": "http://localhost:16880"}
# The test client ignores its base URL for websockets.
EVENTS = "ws://localhost:16880/api/eventstream"


def _movable_waypoint(client: Any) -> tuple[str, int, dict[str, float], str]:
    for flight in client.get("/api/flights/?with_waypoints=true").json():
        for idx, waypoint in enumerate(flight["waypoints"]):
            if waypoint["is_movable"]:
                return flight["id"], idx, waypoint["position"], flight["revision"]
    raise AssertionError("no movable waypoint")


def _move(client: Any, flight: str, idx: int, lat: float, revision: str) -> Any:
    return client.post(
        f"/api/waypoints/{flight}/{idx}/position",
        json={"lat": lat, "lng": 40.0},
        headers={"If-Match": revision},
    )


def test_second_editor_is_told_instead_of_overwriting(
    browsers: Browsers, owner: FakeOwner
) -> None:
    first = browsers.signed_in(AccountId.BLUE_COMMANDER)
    second = browsers.signed_in(AccountId.BLUE_GENERAL)
    flight, idx, position, revision = _movable_waypoint(first)

    lat = position["lat"] + 0.05
    assert _move(first, flight, idx, lat, revision).status_code == 204
    refused = _move(second, flight, idx, position["lat"] - 0.05, revision)
    assert refused.status_code == 409
    assert "Someone else" in refused.json()["detail"]

    latest = second.get(f"/api/flights/{flight}?with_waypoints=true").json()
    assert latest["waypoints"][idx]["position"]["lat"] == pytest.approx(lat, abs=1e-3)
    assert latest["revision"] != revision
    again = _move(second, flight, idx, lat + 0.01, latest["revision"])
    assert again.status_code == 204
    assert len(owner.applied) == 2


def test_edits_reach_the_right_browsers_live(
    browsers: Browsers, campaign: Game
) -> None:
    blue = browsers.signed_in(AccountId.BLUE_GENERAL)
    red = browsers.signed_in(AccountId.RED_COMMANDER)
    flight, idx, position, revision = _movable_waypoint(blue)
    with (
        blue.websocket_connect(EVENTS, headers=ORIGIN) as blue_socket,
        red.websocket_connect(EVENTS, headers=ORIGIN) as red_socket,
    ):
        _wait_for_subscribers(2)
        moved = _move(blue, flight, idx, position["lat"] + 0.02, revision)
        assert moved.status_code == 204
        [update] = blue_socket.receive_json()["updated_flights"]
        assert update["id"] == flight
        assert update["revision"] != revision
        blue_flight = campaign.blue.ato.packages[0].flights[0]
        red_flight = campaign.red.ato.packages[0].flights[0]
        events = GameUpdateEvents(selected_flight=blue_flight.id)
        for f in (blue_flight, red_flight):
            events.update_flight(f)
            events.new_flights.add(f)
            events.update_flight_position(f, f.departure.position)
            events.deleted_flights[f.id] = f.blue
        EventStream.put_nowait(events)
        for socket, own, other in (
            (blue_socket, blue_flight, red_flight),
            (red_socket, red_flight, blue_flight),
        ):
            message = socket.receive_json()
            assert str(other.id) not in str(message)
            assert message["deleted_flights"] == [str(own.id)]
            assert list(message["updated_flight_positions"]) == [str(own.id)]
            assert message["selected_flight"] is None
    _wait_for_subscribers(0)


def test_connections_end_quietly(browsers: Browsers) -> None:
    """A server that stops while a connection ends must not see another cancellation."""
    client = browsers.signed_in(AccountId.BLUE_GENERAL)
    for _ in range(200):
        with client.websocket_connect(EVENTS, headers=ORIGIN):
            pass
    _wait_for_subscribers(0)


def _wait_for_subscribers(count: int) -> None:
    done = threading.Event()
    for _ in range(500):
        if len(EventStream._current()) == count:
            return
        done.wait(0.01)
    raise AssertionError(f"{len(EventStream._current())} connections, not {count}")


def test_live_updates_need_a_session_from_this_site(browsers: Browsers) -> None:
    for client, headers, code in (
        (browsers.anonymous(), ORIGIN, 4401),
        (
            browsers.signed_in(AccountId.ADMIN),
            {"origin": "https://evil.example"},
            1008,
        ),
    ):
        with pytest.raises(WebSocketDisconnect) as refused:
            with client.websocket_connect(EVENTS, headers=headers) as ws:
                ws.receive_json()
        assert refused.value.code == code


@pytest.mark.parametrize("change", ["sign out", "view as", "app closing"])
def test_connection_ends_when_identity_changes(
    change: str, browsers: Browsers, auth: AuthContext
) -> None:
    client = browsers.signed_in(AccountId.ADMIN)
    with client.websocket_connect(EVENTS, headers=ORIGIN) as socket:
        _wait_for_subscribers(1)
        if change == "sign out":
            assert client.post("/api/session/logout").status_code == 204
        elif change == "view as":
            client.post("/api/session/view-as", json={"account": "red-general"})
        else:
            EventStream.put_nowait(GameUpdateEvents().shut_down())
        with pytest.raises(WebSocketDisconnect) as closed:
            socket.receive_json()
        assert closed.value.code == (4401 if change == "sign out" else 1013)


class _Touch(Command):
    permission = Permission.PLAN_MISSIONS

    def __init__(self, target: UUID, action: Callable[[], None]) -> None:
        self.target = target
        self.action = action

    @property
    def side(self) -> Player | None:
        return Player.BLUE

    @property
    def target_id(self) -> UUID | None:
        return self.target

    def describe(self) -> str:
        return "touch"

    def _apply(self, context: CommandContext) -> None:
        self.action()


def test_a_busy_game_changes_nothing(owner: FakeOwner) -> None:
    dispatcher = CommandDispatcher(owner, timeout=0.05)
    release = threading.Event()
    owner.executor.submit(release.wait, 5)
    ran: list[bool] = []
    target = uuid4()
    with pytest.raises(BusyError):
        dispatcher.execute(
            lambda _game: _Touch(target, lambda: ran.append(True)),
            ADMIN_VIEWER,
            REVISIONS.of(target),
        )
    release.set()
    owner.executor.submit(lambda: None).result(5)
    assert not ran


def test_closing_the_app_releases_waiting_edits(owner: FakeOwner) -> None:
    dispatcher = CommandDispatcher(owner, timeout=30)
    release = threading.Event()
    owner.executor.submit(release.wait, 5)
    threading.Timer(0.2, dispatcher.close).start()
    ran: list[bool] = []
    for _ in range(2):
        with pytest.raises(BusyError, match="closing"):
            dispatcher.execute(
                lambda _game: _Touch(uuid4(), lambda: ran.append(True)),
                ADMIN_VIEWER,
                "any",
            )
    release.set()
    owner.executor.submit(lambda: None).result(5)
    assert not ran


def test_commands_run_on_the_owning_thread(owner: FakeOwner) -> None:
    dispatcher = CommandDispatcher(owner)
    target = uuid4()
    threads: list[int] = []
    dispatcher.execute(
        lambda _game: _Touch(target, lambda: threads.append(threading.get_ident())),
        ADMIN_VIEWER,
        REVISIONS.of(target),
    )
    assert threads == [owner.executor.submit(threading.get_ident).result(5)]
    assert threads != [threading.get_ident()]


def test_refusals_reach_the_caller(owner: FakeOwner) -> None:
    dispatcher = CommandDispatcher(owner)
    target = uuid4()

    def refuse() -> None:
        raise InvalidCommandError("no")

    with pytest.raises(InvalidCommandError):
        dispatcher.execute(
            lambda _game: _Touch(target, refuse), ADMIN_VIEWER, REVISIONS.of(target)
        )
    with pytest.raises(StaleRevisionError):
        dispatcher.execute(lambda _game: _Touch(target, refuse), ADMIN_VIEWER, "old")
    assert owner.applied == []


def test_new_turns_make_every_revision_stale() -> None:
    tracker = RevisionTracker()
    target = uuid4()
    before = tracker.of(target)
    assert tracker.of(target) == before
    tracker.record(GameUpdateEvents().begin_new_turn())
    assert tracker.of(target) != before


@pytest.mark.parametrize("lat", ["NaN", "Infinity", "1e308", "-91"])
def test_impossible_positions_change_nothing(
    lat: str, browsers: Browsers, owner: FakeOwner
) -> None:
    client = browsers.signed_in(AccountId.BLUE_GENERAL)
    flight, idx, position, revision = _movable_waypoint(client)
    refused = client.post(
        f"/api/waypoints/{flight}/{idx}/position",
        content=f'{{"lat": {lat}, "lng": 40}}',
        headers={"If-Match": revision, "content-type": "application/json"},
    )
    assert refused.status_code in (400, 422)
    after = client.get(f"/api/flights/{flight}?with_waypoints=true").json()
    assert after["waypoints"][idx]["position"] == position
    assert client.get("/api/game/").status_code == 200


def test_a_move_that_breaks_the_plan_is_undone(
    browsers: Browsers, campaign: Game, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = browsers.signed_in(AccountId.BLUE_GENERAL)
    flight, idx, position, revision = _movable_waypoint(client)
    with monkeypatch.context() as patch:

        def fail(*_args: Any) -> None:
            raise ZeroDivisionError

        patch.setattr("game.commands.planning.refresh_tot", fail)
        refused = _move(client, flight, idx, position["lat"] + 0.1, revision)
    assert refused.status_code == 400
    after = client.get(f"/api/flights/{flight}?with_waypoints=true").json()
    assert after["waypoints"][idx]["position"] == position


def test_fixed_waypoints_stay_put(browsers: Browsers) -> None:
    client = browsers.signed_in(AccountId.BLUE_GENERAL)
    flight = client.get("/api/flights/?with_waypoints=true").json()[0]
    fixed = [i for i, w in enumerate(flight["waypoints"]) if i and not w["is_movable"]]
    assert fixed
    for idx in fixed:
        refused = _move(client, flight["id"], idx, 43.0, flight["revision"])
        assert refused.status_code == 400
