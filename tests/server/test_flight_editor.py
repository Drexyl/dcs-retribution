"""Planning packages and flights through the API, against a real campaign."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import dcs.lua as lua
import pytest

from game import Game
from game.ato import Flight, FlightType, Package
from game.ato.flightwaypointtype import FlightWaypointType
from game.ato.loadouts import Loadout
from game.dcs.aircrafttype import AircraftType
from game.persistency import payloads_dir
from game.server.auth import AccountId
from game.theater import Player, TheaterGroundObject
from .conftest import Browsers


@pytest.fixture(autouse=True)
def restored_plan(campaign: Game) -> Iterator[None]:
    """Undoes what each test planned, because the tests share a campaign."""
    before = {c.player: list(c.ato.packages) for c in (campaign.blue, campaign.red)}
    yield
    for coalition in (campaign.blue, campaign.red):
        for package in list(coalition.ato.packages):
            if package not in before[coalition.player]:
                coalition.ato.remove_package(package)


@pytest.fixture
def blue(browsers: Browsers) -> Any:
    return browsers.signed_in(AccountId.BLUE_GENERAL)


def turn(game: Game) -> dict[str, str]:
    return {"If-Match": str(game.turn)}


def enemy_site(game: Game, side: Player = Player.RED) -> TheaterGroundObject:
    from game.intel.knowledge import can_target

    for tgo in game.theater.ground_objects:
        if (
            tgo.control_point.captured is side
            and tgo.strike_targets
            and can_target(game.coalition_for(side.opponent), tgo)
            and FlightType.STRIKE in tgo.mission_types(side.opponent)
        ):
            return tgo
    raise AssertionError("nothing to attack")


def new_package(client: Any, game: Game) -> str:
    response = client.post(
        "/api/planning/packages",
        json={"side": "Blue", "kind": "tgo", "target_id": str(enemy_site(game).id)},
        headers=turn(game),
    )
    assert response.status_code == 200, response.text
    return str(response.json()["package_id"])


def package_editor(client: Any, package: str) -> Any:
    return client.get(f"/api/planning/packages/{package}").json()


def editor(client: Any, flight: str) -> Any:
    response = client.get(f"/api/planning/flights/{flight}")
    assert response.status_code == 200, response.text
    return response.json()


def options(client: Any, flight: str) -> Any:
    response = client.get(f"/api/planning/flights/{flight}/options")
    assert response.status_code == 200, response.text
    return response.json()


def change(client: Any, flight: str, method: str, path: str = "", **body: Any) -> Any:
    """Edits with the current revision."""
    return client.request(
        method,
        f"/api/planning/flights/{flight}{path}",
        json=body,
        headers={"If-Match": editor(client, flight)["revision"]},
    )


def new_flight(
    client: Any, game: Game, task: str = "Strike", size: int = 2
) -> tuple[str, str]:
    package = new_package(client, game)
    choices = client.get(
        f"/api/planning/packages/{package}/new-flight", params={"task": task}
    ).json()
    assert choices["task"] == task
    squadron = next(
        s
        for a in sorted(
            choices["aircraft"], key=lambda a: not AircraftType.named(a["name"]).flyable
        )
        for s in a["squadrons"]
        if s["max_size"] >= size
    )
    response = client.post(
        f"/api/planning/packages/{package}/flights",
        json={"task": task, "squadron_id": squadron["id"], "size": size},
        headers={"If-Match": package_editor(client, package)["revision"]},
    )
    assert response.status_code == 200, response.text
    return package, response.json()["flight_id"]


def find(game: Game, flight: str) -> Flight:
    from uuid import UUID

    return game.db.flights.get(UUID(flight))


def test_planning_a_flight_from_nothing(blue: Any, campaign: Game) -> None:
    before = {
        s.id: s.untasked_aircraft for s in campaign.blue.air_wing.iter_squadrons()
    }
    package, flight = new_flight(blue, campaign)
    planned = find(campaign, flight)
    assert str(planned.package.id) == package
    assert planned.package in campaign.blue.ato.packages
    assert planned.squadron.untasked_aircraft == before[planned.squadron.id] - 2
    assert len(planned.flight_plan.waypoints) > 3

    shown = package_editor(blue, package)
    assert shown["side"] == "Blue"
    assert [f["id"] for f in shown["flights"]] == [flight]
    assert shown["time_over_target"] > shown["flights"][0]["startup_time"]
    assert not shown["only_escorts"]


def test_package_settings(blue: Any, campaign: Game) -> None:
    package, _ = new_flight(blue, campaign)

    def edit(**body: Any) -> Any:
        return blue.patch(
            f"/api/planning/packages/{package}",
            json=body,
            headers={"If-Match": package_editor(blue, package)["revision"]},
        )

    wanted = "2005-06-01T11:30:00"
    assert edit(time_over_target=wanted).status_code == 400, "ASAP is still on"
    assert edit(auto_asap=False, time_over_target=wanted).status_code == 204
    assert edit(custom_name="Hammer").status_code == 204
    assert edit(frequency={"mhz": 251.5, "modulation": "AM"}).status_code == 204
    shown = package_editor(blue, package)
    assert shown["time_over_target"] == wanted
    assert shown["custom_name"] == "Hammer"
    assert shown["frequency"] == {"mhz": 251.5, "modulation": "AM", "warning": None}
    assert edit(frequency={"mhz": 243.0, "modulation": "AM"}).status_code == 204
    assert "guard" in package_editor(blue, package)["frequency"]["warning"]
    assert edit(frequency=None).status_code == 204
    assert package_editor(blue, package)["frequency"] is None
    assert edit(frequency={"mhz": 999, "modulation": "AM"}).status_code == 400
    assert edit(custom_name="a|b").status_code == 400
    for far in ("0001-01-01T00:00:00", "9999-12-31T00:00:00"):
        assert edit(time_over_target=far).status_code == 400
    assert edit(auto_asap=True).status_code == 204
    assert package_editor(blue, package)["time_over_target"] != wanted


def test_a_stale_package_edit_is_refused(blue: Any, campaign: Game) -> None:
    package, _ = new_flight(blue, campaign)
    old = package_editor(blue, package)["revision"]
    url = f"/api/planning/packages/{package}"
    headers = {"If-Match": old}
    assert blue.patch(url, json={"custom_name": "A"}, headers=headers).is_success
    refused = blue.patch(url, json={"custom_name": "B"}, headers=headers)
    assert refused.status_code == 409


def test_auto_create(blue: Any, campaign: Game) -> None:
    package = new_package(blue, campaign)
    url = f"/api/planning/packages/{package}/auto-create"
    choices = blue.get(url).json()
    assert "Strike" in [t["task"] for t in choices["primary"]]
    headers = {"If-Match": package_editor(blue, package)["revision"]}
    claimed = {
        s.id: s.untasked_aircraft for s in campaign.blue.air_wing.iter_squadrons()
    }
    known = set(campaign.db.flights.objects)

    refused = blue.post(
        url, json={"flights": [{"task": "Escort", "size": 2}]}, headers=headers
    )
    assert refused.status_code == 400
    flights = [{"task": "Strike", "size": 2}, {"task": "TARCAP", "size": 2}]
    made = blue.post(url, json={"flights": flights}, headers=headers)
    if made.status_code == 400:
        # Not enough aircraft. Nothing may be left behind.
        assert set(campaign.db.flights.objects) == known
        assert claimed == {
            s.id: s.untasked_aircraft for s in campaign.blue.air_wing.iter_squadrons()
        }
        pytest.skip("this campaign has too few aircraft")
    assert made.status_code == 204, made.text
    shown = package_editor(blue, package)
    assert len(shown["flights"]) == 2
    for f in shown["flights"]:
        assert str(find(campaign, f["id"]).package.id) == package
    again = blue.post(
        url, json={"flights": flights}, headers={"If-Match": shown["revision"]}
    )
    assert again.status_code == 400


def test_flight_settings(blue: Any, campaign: Game) -> None:
    _, flight = new_flight(blue, campaign)
    planned = find(campaign, flight)
    choices = options(blue, flight)

    name = change(blue, flight, "PATCH", custom_name="Uzi 1", start_type="Warm")
    assert name.status_code == 204, name.text
    assert (planned.custom_name, planned.start_type.value) == ("Uzi 1", "Warm")
    assert change(blue, flight, "PATCH", custom_name=None).is_success
    assert planned.custom_name is None

    assert change(blue, flight, "PATCH", tot_offset_seconds=-120).is_success
    assert editor(blue, flight)["tot_offset_seconds"] == -120
    # A new divert field plans the route again, which mustn't lose the offset.
    divert = next(
        d for d in choices["divert_fields"] if d["id"] != str(planned.departure.id)
    )
    assert change(blue, flight, "PATCH", divert_id=divert["id"]).is_success
    shown = editor(blue, flight)
    assert (shown["divert_id"], shown["tot_offset_seconds"]) == (divert["id"], -120)
    assert change(blue, flight, "PATCH", divert_id=None).is_success

    fuel = choices["max_fuel_kg"]
    assert change(blue, flight, "PATCH", fuel_kg=fuel / 2).is_success
    assert planned.fuel == fuel / 2
    for bad in (
        {"fuel_kg": fuel + 1},
        {"size": 5},
        {"size": 0},
        {"size": None},
        {"tot_offset_seconds": 10**6},
        {"tot_offset_seconds": 10**18},
        {"tacan": {"channel": 12, "band": "X"}},
        {"callsign": {"name": "Nobody", "number": 1}},
        {"frequency": {"mhz": 1.0, "modulation": "AM"}},
        {"start_type": "Sideways"},
    ):
        assert change(blue, flight, "PATCH", **bad).status_code in (400, 422), bad

    callsign = {"name": choices["callsigns"][0], "number": 3}
    assert change(blue, flight, "PATCH", callsign=callsign).is_success
    assert editor(blue, flight)["callsign"] == callsign


def test_nothing_changes_if_part_of_an_edit_is_refused(
    blue: Any, campaign: Game
) -> None:
    _, flight = new_flight(blue, campaign)
    planned = find(campaign, flight)
    assert (
        change(
            blue, flight, "PATCH", custom_name="Kept", size=1, fuel_kg=-1
        ).status_code
        == 400
    )
    assert (planned.custom_name, planned.count) == (None, 2)


def test_resizing_returns_aircraft_and_pilots(blue: Any, campaign: Game) -> None:
    _, flight = new_flight(blue, campaign)
    planned = find(campaign, flight)
    squadron = planned.squadron
    aircraft, pilots = squadron.untasked_aircraft, len(squadron.available_pilots)
    assert change(blue, flight, "PATCH", size=1).is_success
    assert squadron.untasked_aircraft == aircraft + 1
    assert len(squadron.available_pilots) == pilots + 1
    assert change(blue, flight, "PATCH", size=2).is_success
    assert squadron.untasked_aircraft == aircraft


def test_crew_and_laser_codes(blue: Any, campaign: Game) -> None:
    _, flight = new_flight(blue, campaign)
    planned = find(campaign, flight)
    if not planned.unit_type.flyable:
        pytest.skip("needs a flyable aircraft")
    member = planned.roster.members[0]

    if not member.is_player:
        refused = change(
            blue,
            flight,
            "PATCH",
            "/members/0",
            custom_loadout=True,
            own_laser_code=True,
        )
        assert "AI" in refused.json()["detail"]
        assert not member.loadout.is_custom
    assert change(blue, flight, "PATCH", "/members/0", is_player=True).is_success
    assert member.is_player
    settings = campaign.settings
    assert planned.start_type is settings.start_type_for(planned.flight_type, True) or (
        planned.departure.required_aircraft_start_type is not None
    )
    assert change(blue, flight, "PATCH", "/members/0", own_laser_code=True).is_success
    code = member.tgp_laser_code
    assert code is not None
    assert change(
        blue, flight, "PATCH", "/members/0", weapon_laser_code=code.code
    ).is_success
    assert member.weapon_laser_code == code
    bad = change(blue, flight, "PATCH", "/members/0", weapon_laser_code=1511)
    assert bad.status_code == 400

    spare = editor(blue, flight)["pilots"][0]
    old = member.pilot
    assert change(blue, flight, "PATCH", "/members/0", pilot=spare["number"]).is_success
    assert member.pilot is planned.squadron.current_roster[spare["number"]]
    assert any(p is old for p in planned.squadron.available_pilots)
    if not planned.squadron.current_roster[spare["number"]].player:
        assert member.tgp_laser_code is None, "the AI has no use for it"
    taken = change(blue, flight, "PATCH", "/members/1", pilot=spare["number"])
    assert taken.status_code == 400
    assert change(blue, flight, "PATCH", "/members/0", pilot=None).is_success
    assert editor(blue, flight)["members"][0]["pilot"] is None
    assert old is not None
    old.player = False


def test_custom_loadout(
    blue: Any, campaign: Game, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, flight = new_flight(blue, campaign)
    planned = find(campaign, flight)
    choices = options(blue, flight)
    monkeypatch.setattr(
        Loadout, "iter_for", lambda _flight: iter([Loadout("Stored", {}, None)])
    )
    assert change(blue, flight, "PATCH", "/members/0", loadout="Stored").is_success
    assert [m.loadout.name for m in planned.iter_members()] == ["Stored", "Stored"]
    gone = change(blue, flight, "PATCH", "/members/0", loadout="Other")
    assert gone.status_code == 400

    pylon = next(p for p in choices["pylons"] if p["weapons"])
    weapon = pylon["weapons"][0]["clsid"]
    path = "/members/0"
    fitted = change(blue, flight, "PATCH", path, pylons={pylon["number"]: weapon})
    assert fitted.is_success, fitted.text
    for shown in editor(blue, flight)["members"]:
        assert shown["custom_loadout"]
        carried = {w["pylon"]: w["clsid"] for w in shown["weapons"]}
        assert carried[pylon["number"]] == weapon

    wrong = change(
        blue, flight, "PATCH", path, pylons={pylon["number"]: "{NOT-A-WEAPON}"}
    )
    assert wrong.status_code == 400
    shared = change(blue, flight, "PATCH", "/members/1", pylons={pylon["number"]: None})
    assert shared.status_code == 400, "the first aircraft decides"
    assert change(blue, flight, "PATCH", same_loadout=False).is_success
    assert change(
        blue, flight, "PATCH", "/members/1", pylons={pylon["number"]: None}
    ).is_success
    first, second = planned.roster.members
    assert first.loadout.pylons[pylon["number"]] is not None
    assert second.loadout.pylons[pylon["number"]] is None
    assert change(blue, flight, "PATCH", path, custom_loadout=False).is_success
    assert not first.loadout.is_custom


def test_weapon_settings(blue: Any, campaign: Game) -> None:
    _, flight = new_flight(blue, campaign)
    planned = find(campaign, flight)
    from game.data.weapons import Pylon

    found = next(
        (
            (pylon.number, weapon)
            for pylon in Pylon.iter_pylons(planned.unit_type)
            for weapon in sorted(pylon.allowed, key=lambda w: w.name)
            if weapon.has_settings()
        ),
        None,
    )
    if found is None:
        pytest.skip("this aircraft carries nothing that can be configured")
    number, weapon = found
    assert change(blue, flight, "PATCH", size=1).is_success
    assert change(
        blue, flight, "PATCH", "/members/0", pylons={number: weapon.clsid}
    ).is_success
    # One that joins later uses the first aircraft's loadout and settings too.
    assert change(blue, flight, "PATCH", size=2).is_success
    path = f"/members/0/pylons/{number}/settings"
    settings = blue.get(f"/api/planning/flights/{flight}{path}").json()
    setting = next(s for s in settings if len(s["choices"]) > 1 and not s["read_only"])
    value = next(
        c["value"] for c in setting["choices"] if c["value"] != setting["value"]
    )
    assert change(blue, flight, "PATCH", path, values={setting["id"]: value}).is_success
    stored = planned.roster.members[0].loadout.pylon_settings[number]
    assert stored[setting["id"]] == value
    assert planned.roster.members[1].loadout.pylon_settings[number] == stored
    for bad in ({setting["id"]: "nonsense"}, {"no-such-setting": 1}):
        assert change(blue, flight, "PATCH", path, values=bad).status_code == 400
    assert change(blue, flight, "PATCH", path, values=None).is_success
    stored = planned.roster.members[0].loadout.pylon_settings[number]
    assert stored[setting["id"]] == setting["value"]


def test_properties_are_checked(blue: Any, campaign: Game) -> None:
    _, flight = new_flight(blue, campaign)
    member = find(campaign, flight).roster.members[0]
    for prop in options(blue, flight)["properties"]:
        ident = prop["id"]
        value = {
            "checkbox": not prop["default"],
            "comboList": prop["choices"][-1]["value"] if prop["choices"] else None,
            "spinbox": prop["minimum"],
            "slider": prop["minimum"],
        }.get(prop["control"])
        if value is None:
            continue
        path = "/members/0"
        done = change(blue, flight, "PATCH", path, properties={ident: value})
        assert done.is_success, (prop, done.text)
        assert member.properties[ident] == value
        assert (
            change(blue, flight, "PATCH", path, properties={ident: ["no"]}).status_code
            == 400
        )
        assert change(blue, flight, "PATCH", path, properties={ident: None}).is_success
        assert ident not in member.properties
    assert (
        change(
            blue, flight, "PATCH", "/members/0", properties={"NoSuchThing": 1}
        ).status_code
        == 400
    )


def test_waypoints(blue: Any, campaign: Game) -> None:
    _, flight = new_flight(blue, campaign)
    planned = find(campaign, flight)

    def names() -> list[str]:
        return [w["name"] for w in editor(blue, flight)["waypoints"]]

    count = len(names())
    edited = change(
        blue, flight, "PATCH", "/waypoints/1", name="Gate", altitude_ft=12345
    )
    assert edited.is_success, edited.text
    shown = editor(blue, flight)["waypoints"][1]
    assert (shown["name"], shown["altitude_ft"]) == ("Gate", 12345)
    assert change(blue, flight, "PATCH", "/waypoints/1", name=None).is_success
    assert names()[1] != "Gate"

    assert change(blue, flight, "PUT", "/cruise-altitude", altitude_ft=20000).is_success
    for w in editor(blue, flight)["waypoints"]:
        assert not w["cruise"] or w["altitude_ft"] == 20000
    assert planned.flight_plan.waypoints[-1].alt.feet == 0

    assert change(blue, flight, "POST", "/waypoints/0/insert").is_success
    assert len(names()) == count + 1
    nav = next(
        i
        for i, w in enumerate(planned.flight_plan.waypoints)
        if w.waypoint_type is FlightWaypointType.NAV
    )
    assert change(blue, flight, "DELETE", f"/waypoints/{nav}").is_success
    assert len(names()) == count
    assert change(blue, flight, "DELETE", "/waypoints/0").status_code == 400
    assert change(blue, flight, "PATCH", "/waypoints/99", name="x").status_code == 400
    assert change(blue, flight, "DELETE", "/waypoints/-1").status_code == 400

    # Deleting something that the task needs has to be confirmed.
    needed = next(
        i
        for i, w in enumerate(planned.flight_plan.waypoints)
        if "INGRESS" in w.waypoint_type.name
    )
    refused = change(blue, flight, "DELETE", f"/waypoints/{needed}")
    assert refused.json() == {"deleted": False}
    assert not editor(blue, flight)["custom_plan"]
    before = names()
    path = f"/waypoints/{needed}?allow_custom=true"
    assert change(blue, flight, "DELETE", path).is_success
    assert editor(blue, flight)["custom_plan"]
    assert len(names()) == len(before) - 1
    assert change(blue, flight, "POST", "/waypoints/1/insert").is_success
    assert len(names()) == len(before)
    assert change(blue, flight, "POST", "/return-to-base").is_success
    assert len(names()) == len(before) + 1

    places = blue.get(f"/api/planning/flights/{flight}/known-places").json()
    place = next(p for p in places if p["kind"] == "Enemy units")
    added = change(blue, flight, "POST", "/known-places", place=place["id"])
    assert added.is_success, added.text
    assert len(names()) == len(before) + 1 + len(place["points"])
    unknown = change(blue, flight, "POST", "/known-places", place="tgo:none")
    assert unknown.status_code == 400

    # Planning it again brings back the waypoints that the task needs.
    assert change(blue, flight, "POST", "/task", task="Strike").is_success
    assert not editor(blue, flight)["custom_plan"]


def test_changing_the_task_keeps_custom_loadouts(blue: Any, campaign: Game) -> None:
    _, flight = new_flight(blue, campaign)
    planned = find(campaign, flight)
    assert change(blue, flight, "POST", "/task", task="BARCAP").status_code == 400
    others = [t for t in options(blue, flight)["tasks"] if t in ("TARCAP", "Escort")]
    assert change(blue, flight, "POST", "/task", task=others[0]).is_success
    assert planned.flight_type.value == others[0]
    assert change(blue, flight, "PATCH", "/members/0", custom_loadout=True).is_success
    loadout = planned.roster.members[0].loadout
    assert change(blue, flight, "POST", "/task", task="Strike").is_success
    assert planned.roster.members[0].loadout is loadout


def test_changing_the_squadron(blue: Any, campaign: Game) -> None:
    package, flight = new_flight(blue, campaign)
    old = find(campaign, flight)
    squadrons = options(blue, flight)["squadrons"]
    if not squadrons:
        pytest.skip("no other squadron can do it")
    available = old.squadron.untasked_aircraft
    changed = change(blue, flight, "POST", "/squadron", squadron_id=squadrons[0]["id"])
    assert changed.status_code == 200, changed.text
    replacement = changed.json()["flight_id"]
    assert [f["id"] for f in package_editor(blue, package)["flights"]] == [replacement]
    assert old.squadron.untasked_aircraft == available + 2
    assert blue.get(f"/api/planning/flights/{flight}").status_code == 404


def test_each_side_only_plans_for_itself(
    browsers: Browsers, blue: Any, campaign: Game
) -> None:
    package, flight = new_flight(blue, campaign)
    red = browsers.signed_in(AccountId.RED_COMMANDER)
    for path in (
        f"/packages/{package}",
        f"/packages/{package}/new-flight",
        f"/packages/{package}/auto-create",
        f"/flights/{flight}",
        f"/flights/{flight}/options",
        f"/flights/{flight}/known-places",
        f"/flights/{flight}/members/0/pylons/1/settings",
    ):
        assert red.get(f"/api/planning{path}").status_code == 404, path
    revision = {"If-Match": editor(blue, flight)["revision"]}
    refused = red.patch(
        f"/api/planning/flights/{flight}", json={"custom_name": "x"}, headers=revision
    )
    assert refused.status_code == 404
    wrong_side = red.post(
        "/api/planning/packages",
        json={
            "side": "Blue",
            "kind": "tgo",
            "target_id": str(enemy_site(campaign).id),
        },
        headers=turn(campaign),
    )
    assert wrong_side.status_code in (403, 404)
    officer = browsers.signed_in(AccountId.BLUE_OFFICER)
    assert officer.get(f"/api/planning/flights/{flight}").status_code == 200


def test_flights_that_have_started_are_left_alone(blue: Any, campaign: Game) -> None:
    from game.ato.flightstate import Completed

    _, flight = new_flight(blue, campaign)
    planned = find(campaign, flight)
    state = planned.state
    planned.set_state(Completed(planned, campaign.settings))
    try:
        assert not editor(blue, flight)["editable"]
        refused = change(blue, flight, "PATCH", custom_name="Late")
        assert refused.status_code == 400
        assert planned.custom_name is None
    finally:
        planned.set_state(state)


def test_every_planned_flight_can_be_shown(browsers: Browsers, campaign: Game) -> None:
    admin = browsers.signed_in(AccountId.ADMIN)
    packages: list[Package] = campaign.blue.ato.packages + campaign.red.ato.packages
    assert packages
    seen = set()
    for package in packages:
        assert package_editor(admin, str(package.id))["flights"]
        for flight in package.flights:
            shown = editor(admin, str(flight.id))
            assert len(shown["members"]) == flight.count
            if flight.unit_type not in seen:
                seen.add(flight.unit_type)
                assert options(admin, str(flight.id))["tasks"]


def test_saving_a_loadout(browsers: Browsers, blue: Any, campaign: Game) -> None:
    _, flight = new_flight(blue, campaign)
    planned = find(campaign, flight)
    pylon = next(p for p in options(blue, flight)["pylons"] if p["weapons"])
    path = "/members/0"
    pylons = {pylon["number"]: pylon["weapons"][0]["clsid"]}
    assert change(blue, flight, "PATCH", path, pylons=pylons).is_success
    save = path + "/save-loadout"
    assert change(blue, flight, "POST", save, name="Mine").status_code == 403
    admin = browsers.signed_in(AccountId.ADMIN)
    assert change(admin, flight, "POST", "/back-up-loadouts").json() == {"path": None}
    for name in ("Mine", "Other", "Mine"):
        saved = change(admin, flight, "POST", save, name=name)
        assert saved.status_code == 200, saved.text
    file = payloads_dir() / f"{planned.unit_type.dcs_unit_type.id}.lua"
    assert saved.json() == {"path": str(file)}
    payloads = lua.loads(file.read_text())["unitPayloads"]["payloads"]
    assert [p["name"] for p in payloads.values()] == ["Mine", "Other"]
    names = [loadout["name"] for loadout in options(blue, flight)["loadouts"]]
    assert {"Mine", "Other"} <= set(names)
    assert change(admin, flight, "POST", "/back-up-loadouts").json()["path"]
    assert change(admin, flight, "POST", save, name=" ").status_code == 400
