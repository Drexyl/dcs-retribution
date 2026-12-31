"""What each of the seven accounts can reach, against a real campaign."""

from __future__ import annotations

import json
from typing import Any, NamedTuple
from uuid import uuid4

import pytest
from dcs import Point
from fastapi.routing import APIRoute, APIWebSocketRoute

from game import Game
from game.server.app import api
from game.server.auth import AccountId
from game.server.auth.dependencies import operation_id
from game.server.auth.policy import POLICY
from game.server.eventstream.models import GameUpdateEventsJs
from game.sim import GameUpdateEvents
from game.theater import Player
from game.theater.presetlocation import PresetLocation
from game.theater.theatergroundobject import MotorpoolGroundObject
from game.utils import Heading
from game.viewer import VIEWERS, Viewer
from .conftest import Browsers

ADMIN = {AccountId.ADMIN}
COMMANDERS = ADMIN | {AccountId.BLUE_COMMANDER, AccountId.RED_COMMANDER}
PLANNERS = COMMANDERS | {AccountId.BLUE_GENERAL, AccountId.RED_GENERAL}
EVERYONE = set(AccountId)
#: Only the map inside the app's own window.
DESKTOP: set[AccountId] = set()

BLUE = {a for a in AccountId if a.value.startswith("blue")}
RED = {a for a in AccountId if a.value.startswith("red")}

# Written out separately from the policy itself so that a slip there is noticed.
EXPECTED = {
    "list_accounts": ADMIN,
    "set_account_password": ADMIN,
    "disable_account": ADMIN,
    "get_audit_log": ADMIN,
    "get_network_status": ADMIN,
    "set_network_mode": ADMIN,
    "get_acme_terms": ADMIN,
    "request_certificate": ADMIN,
    "install_certificate": ADMIN,
    "view_as": ADMIN,
    "get_game_state": EVERYONE,
    "list_control_points": EVERYONE,
    "get_control_point_by_id": EVERYONE,
    "list_tgos": EVERYONE,
    "get_tgo_by_id": EVERYONE,
    "list_downed_pilots": EVERYONE,
    "get_downed_pilot_by_id": EVERYONE,
    "list_flights": EVERYONE,
    "get_flight_by_id": EVERYONE,
    "get_commit_boundary_for_flight": EVERYONE,
    "list_all_waypoints_for_flight": EVERYONE,
    "get_debug_hold_zones": EVERYONE,
    "get_debug_join_zones": EVERYONE,
    "list_front_lines": EVERYONE,
    "get_front_line_by_id": EVERYONE,
    "get_iads_network": EVERYONE,
    "get_iads_connections_for_tgo": EVERYONE,
    "get_terrain_zones": EVERYONE,
    "list_unculled_zones": EVERYONE,
    "get_threat_zones": EVERYONE,
    "get_navmesh": EVERYONE,
    "list_supply_routes": EVERYONE,
    "get_overview": EVERYONE,
    "list_messages": EVERYONE,
    "list_atos": EVERYONE,
    "get_aircraft_thumbnail": EVERYONE,
    "set_waypoint_position": PLANNERS,
    "clone_package": PLANNERS,
    "cancel_package": PLANNERS,
    "clone_flight": PLANNERS,
    "cancel_flight": PLANNERS,
    "set_side_ready": COMMANDERS,
    "set_intel_picture": {AccountId.ADMIN},
    "control_point_destination_in_range": COMMANDERS,
    "set_control_point_destination": COMMANDERS,
    "clear_control_point_destination": COMMANDERS,
    "tgo_destination_in_range": COMMANDERS,
    "set_tgo_destination": COMMANDERS,
    "clear_tgo_destination": COMMANDERS,
    "open_new_front_line_package_dialog": DESKTOP,
    "open_new_tgo_package_dialog": DESKTOP,
    "open_tgo_info_dialog": DESKTOP,
    "open_new_control_point_package_dialog": DESKTOP,
    "open_new_downed_pilot_package_dialog": DESKTOP,
    "select_flight": DESKTOP,
    "open_control_point_info_dialog": DESKTOP,
    "get_desktop_state": DESKTOP,
    "run_desktop_action": DESKTOP,
    "open_edit_package_dialog": DESKTOP,
    "open_edit_flight_dialog": DESKTOP,
    "show_ato": DESKTOP,
    "set_sim_speed": DESKTOP,
}
#: Reachable while signed out, or (for signing out) with any session.
SESSION_ROUTES = {"get_session", "login", "redeem_desktop_token", "logout"}


def api_routes() -> dict[str, APIRoute]:
    return {str(operation_id(r)): r for r in api.routes if isinstance(r, APIRoute)}


def call(client: Any, route: APIRoute) -> Any:
    """Calls a route with an ID that doesn't exist and no usable body or revision."""
    path = route.path
    for name in map(str, route.param_convertors):
        path = path.replace(
            f"{{{name}}}", "0" if name == "waypoint_idx" else str(uuid4())
        )
    # An unusable value, so that the test never contacts Let's Encrypt.
    query = "?staging=unusable" if route.operation_id == "get_acme_terms" else ""
    [method] = route.methods
    return client.request(method, f"/api{path}{query}")


def test_every_route_has_a_rule() -> None:
    websockets = {r.name for r in api.routes if isinstance(r, APIWebSocketRoute)}
    others = [r for r in api.routes if not isinstance(r, (APIRoute, APIWebSocketRoute))]
    assert not others, "routes outside FastAPI bypass the permission check"
    assert websockets == {"event_stream"}
    assert set(POLICY) == set(api_routes()) | websockets
    assert set(api_routes()) == set(EXPECTED) | SESSION_ROUTES


def test_every_route_against_every_account(browsers: Browsers) -> None:
    clients = {a: browsers.signed_in(a) for a in AccountId}
    anonymous = browsers.anonymous()
    desktop = browsers.signed_in(AccountId.ADMIN, desktop=True)
    wrong = []
    for name, allowed in EXPECTED.items():
        route = api_routes()[name]
        if call(anonymous, route).status_code != 401:
            wrong.append(f"{name} answered someone who is signed out")
        for account, client in clients.items():
            status = call(client, route).status_code
            assert status < 500, f"{name} broke for {account}"
            if (status not in (401, 403)) != (account in allowed):
                wrong.append(f"{name} gave {account.value} {status}")
        if call(desktop, route).status_code in (401, 403):
            wrong.append(f"{name} refused the app's own window")
    assert not wrong


def test_a_route_without_a_rule_is_refused(
    browsers: Browsers, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delitem(POLICY, "list_tgos")
    client = browsers.signed_in(AccountId.ADMIN, desktop=True)
    assert client.get("/api/tgos/").status_code == 403


class Secrets(NamedTuple):
    ids: set[str]
    fleets: set[str]


@pytest.fixture
def secrets(campaign: Game) -> Any:
    """Things each side must not learn about the other."""
    moved = []
    found = {}
    for coalition in (campaign.blue, campaign.red):
        flights = [f for p in coalition.ato.packages for f in p.flights]
        assert flights
        movable: list[Any] = [
            cp
            for cp in campaign.theater.controlpoints
            if cp.moveable and cp.captured is coalition.player
        ]
        assert movable
        for cp in movable:
            position = cp.position
            cp.target_position = Point(
                position.x + 5000, position.y, campaign.theater.terrain
            )
            moved.append(cp)
        found[coalition.player] = Secrets(
            {str(f.id) for f in flights}, {str(cp.id) for cp in movable}
        )
    yield found
    for cp in moved:
        cp.target_position = None


@pytest.mark.parametrize("account", [a for a in AccountId if a is not AccountId.ADMIN])
def test_nothing_leaks_from_the_other_side(
    account: AccountId, browsers: Browsers, secrets: dict[Player, Secrets]
) -> None:
    mine, theirs = Player.BLUE, Player.RED
    if account in RED:
        mine, theirs = theirs, mine
    client = browsers.signed_in(account)

    everything = ""
    for name, allowed in EXPECTED.items():
        route = api_routes()[name]
        if account in allowed and route.methods == {"GET"} and "{" not in route.path:
            suffix = {
                "list_flights": "?with_waypoints=true",
                "get_navmesh": f"?for_player={mine.value}",
            }.get(name, "")
            response = client.get(f"/api{route.path}{suffix}")
            assert response.status_code == 200, name
            everything += response.text
    assert all(i in everything for i in secrets[mine].ids)
    assert not [i for i in secrets[theirs].ids if i in everything]

    state = client.get("/api/game/").json()
    destinations = {
        cp["id"]: cp["destination"]
        for cp in state["control_points"]
        if cp["id"] in secrets[mine].fleets | secrets[theirs].fleets
    }
    assert all(destinations[i] is not None for i in secrets[mine].fleets)
    assert all(destinations[i] is None for i in secrets[theirs].fleets)
    assert state["unculled_zones"] == []
    other = "red" if mine is Player.BLUE else "blue"
    assert state["navmeshes"][other] is None or not state["navmeshes"][other]["polys"]

    flight = next(iter(secrets[theirs].ids))
    for path in (
        f"flights/{flight}",
        f"flights/{flight}/commit-boundary",
        f"waypoints/{flight}",
        f"debug/waypoint-geometries/hold/{flight}",
        f"debug/waypoint-geometries/join/{flight}",
    ):
        assert client.get(f"/api/{path}").status_code == 404, path
    assert client.get(f"/api/navmesh/?for_player={theirs.value}").status_code == 403


def test_view_as_shows_exactly_what_that_account_sees(
    browsers: Browsers, secrets: dict[Player, Secrets]
) -> None:
    admin = browsers.signed_in(AccountId.ADMIN)
    before = admin.get("/api/flights/").text
    assert all(i in before for s in secrets.values() for i in s.ids)

    session = admin.post("/api/session/view-as", json={"account": "red-officer"})
    assert session.json()["permissions"] == ["view"]
    officer = browsers.signed_in(AccountId.RED_OFFICER)
    for path in ("game/", "flights/", "control-points/", "tgos/"):
        seen, real = (c.get(f"/api/{path}").json() for c in (admin, officer))
        assert json.dumps(seen, sort_keys=True) == json.dumps(real, sort_keys=True)
    assert admin.get("/api/admin/accounts").status_code == 403

    back = admin.post("/api/session/view-as", json={"account": None})
    assert back.status_code == 200
    assert admin.get("/api/flights/").text == before


def test_generals_cannot_touch_the_other_sides_waypoints(
    browsers: Browsers, campaign: Game
) -> None:
    flight = campaign.red.ato.packages[0].flights[0]
    client = browsers.signed_in(AccountId.BLUE_GENERAL)
    response = client.post(
        f"/api/waypoints/{flight.id}/1/position",
        json={"lat": 42, "lng": 42},
        headers={"If-Match": "guess"},
    )
    assert response.status_code == 404


def test_commanders_cannot_move_the_other_sides_ships(
    browsers: Browsers, secrets: dict[Player, Secrets], auth: Any
) -> None:
    client = browsers.signed_in(AccountId.BLUE_COMMANDER)
    ship = next(iter(secrets[Player.RED].fleets))
    assert client.get(f"/api/control-points/{ship}").json()["revision"] == ""
    admin = browsers.signed_in(AccountId.ADMIN)
    revision = admin.get(f"/api/control-points/{ship}").json()["revision"]
    response = client.put(
        f"/api/control-points/{ship}/cancel-travel", headers={"If-Match": revision}
    )
    assert response.status_code == 403
    [entry] = auth.audit.recent(1)
    assert (entry["account"], entry["ok"]) == ("blue-commander", False)


def test_enemy_reserves_and_fleet_orders_stay_hidden(
    campaign: Game, browsers: Browsers, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = next(
        cp
        for cp in campaign.theater.controlpoints
        if cp.captured is Player.RED and not cp.moveable and cp.ground_objects
    )
    fleet = next(
        cp
        for cp in campaign.theater.controlpoints
        if cp.captured is Player.RED and cp.moveable
    )
    monkeypatch.setattr(campaign.settings, "motorpool_enabled", True)
    monkeypatch.setitem(
        base.base.armor, next(iter(campaign.red.faction.frontline_units)), 7
    )
    location = PresetLocation("Pool", base.position, Heading.from_degrees(0))
    pool = MotorpoolGroundObject("Pool", location, base, None)
    base.connected_objectives.append(pool)
    campaign.db.tgos.add(pool.id, pool)
    try:
        events = GameUpdateEvents()
        campaign.refresh_motorpools(base, events=events)
        events.update_control_point_orders(fleet)
        assert pool.units

        url = f"/api/tgos/{pool.id}"
        seen = browsers.signed_in(AccountId.BLUE_OFFICER).get(url).json()
        assert seen["units"] == seen["reserve_units"] == []
        assert (seen["dead"], seen["revision"]) == (False, "")
        assert browsers.signed_in(AccountId.RED_OFFICER).get(url).json()["units"]

        def batch(viewer: Viewer) -> GameUpdateEventsJs:
            return GameUpdateEventsJs.from_events(events, campaign, viewer, False)

        blue = batch(VIEWERS[AccountId.BLUE_OFFICER])
        assert (blue.updated_tgos, blue.updated_control_points) == ([], [])
        red = batch(VIEWERS[AccountId.RED_OFFICER])
        assert [t.id for t in red.updated_tgos] == [pool.id]
        assert [c.id for c in red.updated_control_points] == [fleet.id]

        # Something everyone can see, such as a capture, is still announced.
        events.update_control_point(fleet)
        assert batch(VIEWERS[AccountId.BLUE_OFFICER]).updated_control_points
    finally:
        base.connected_objectives.remove(pool)
        campaign.db.tgos.remove(pool.id)
