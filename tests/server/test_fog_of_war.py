"""What each account can find out about the other side with fog of war."""

from __future__ import annotations

import pickle
from collections.abc import Iterator
from dataclasses import replace
from functools import partial
from typing import Any
from unittest.mock import MagicMock

import pytest

from game import Game, naming
from game.ato.flightplans.capbuilder import CapBuilder
from game.ato.flightplans.waypointbuilder import WaypointBuilder
from game.ato.flightwaypointtype import FlightWaypointType
from game.ato.knownplaces import known_places
from game.ato.package import Package
from game.coalition import Coalition
from game.commander.objectivefinder import ObjectiveFinder
from game.commander.tasks.primitive.strike import PlanStrike
from game.intel import IntelLevel, IntelSource, IntelStore, knowledge_of
from game.intel.ageing import level_after
from game.intel.collector import IntelCollector
from game.intel.knowledge import (
    can_target,
    expected_units,
    is_hidden_from_enemy,
    known_targets,
    site_of,
)
from game.server.auth import AccountId
from game.server.eventstream.models import GameUpdateEventsJs
from game.server.mapzones.models import UnculledZoneJs
from game.settings import Settings
from game.settings.fog import FogOfWar, IntelAgeing
from game.sim import GameUpdateEvents
from game.theater import Player, TheaterGroundObject
from game.theater.theatergroundobject import (
    BuildingGroundObject,
    EwrGroundObject,
    NavalGroundObject,
    SamGroundObject,
)
from game.viewer import AdminPicture, VIEWERS
from .conftest import Browsers

ALL = IntelLevel
SOURCE = IntelSource.PILOT


@pytest.fixture
def foggy(campaign: Game) -> Iterator[Game]:
    """The campaign with full fog of war, in which nobody knows anything yet."""
    before = dict(campaign.settings.__dict__)
    stores = [(c, c.intel) for c in campaign.coalitions]
    campaign.settings.fog_of_war = FogOfWar.FULL
    for coalition, _ in stores:
        coalition.intel = IntelStore(started=True)
    campaign.compute_threat_zones(GameUpdateEvents())
    yield campaign
    campaign.settings.__dict__.update(before)
    for coalition, store in stores:
        coalition.intel = store
    AdminPicture.side = Player.BLUE
    campaign.set_bullseye()
    campaign.compute_threat_zones(GameUpdateEvents())


def sites(game: Game, side: Player) -> list[TheaterGroundObject]:
    return [
        t for cp in game.theater.control_points_for(side) for t in cp.ground_objects
    ]


def observe(coalition: Coalition, tgo: TheaterGroundObject, level: IntelLevel) -> None:
    game = coalition.game
    coalition.intel.observe(tgo, level, SOURCE, game.turn, game.settings)


def red_sam(game: Game) -> SamGroundObject:
    return next(
        t
        for t in sites(game, Player.RED)
        if isinstance(t, SamGroundObject) and t.max_threat_range().meters > 10000
    )


def everything_sent_to(client: Any) -> dict[str, str]:
    sent = {}
    for path in (
        "game/",
        "tgos/",
        "control-points/",
        "iads-network/",
        "map-zones/threats",
        "supply-routes/",
        "front-lines/",
        "overview",
        "messages",
        "ato/",
        "flights/?with_waypoints=true",
    ):
        response = client.get(f"/api/{path}")
        assert response.status_code == 200, path
        sent[path] = response.text
    return sent


@pytest.mark.parametrize("account", list(AccountId))
def test_unknown_sites_are_never_sent(
    account: AccountId, browsers: Browsers, foggy: Game
) -> None:
    red = account.value.startswith("red")
    enemy = Player.BLUE if red else Player.RED
    client = browsers.signed_in(account)
    sent = everything_sent_to(client)
    if account is AccountId.ADMIN:
        # The admin is sent both sides' missions, and those name their targets.
        del sent["ato/"], sent["flights/?with_waypoints=true"], sent["game/"]
    hidden = sites(foggy, enemy)
    fleets = [c for c in foggy.theater.control_points_for(enemy) if c.is_fleet]
    assert hidden and fleets
    # The campaign's missions were planned without fog, and show where they go.
    targets = [
        site_of(p.target) for p in foggy.coalition_for(enemy.opponent).ato.packages
    ]
    # Collected first, because pytest takes minutes to explain a search in long text.
    leaks = []
    things: list[Any] = [*hidden, *fleets]
    for thing in things:
        where = thing.position.latlng()
        at_known_base = any(
            thing.position.distance_to_point(cp.position) < 1
            for cp in foggy.theater.controlpoints
            if not cp.is_fleet
        )
        for path, text in sent.items():
            if str(thing.id) in text:
                leaks.append(f"{path} has the ID of {thing}")
            if thing in targets or site_of(thing) in targets or at_known_base:
                continue
            if str(where.lat) in text:
                leaks.append(f"{path} has the position of {thing}")
    assert not leaks[:10]
    for tgo in hidden:
        assert client.get(f"/api/tgos/{tgo.id}").status_code == 404
        links = client.get(f"/api/iads-network/for-tgo/{tgo.id}")
        assert links.status_code in (200, 404)
        assert links.status_code == 404 or links.json() == []
    for fleet in fleets:
        assert client.get(f"/api/control-points/{fleet.id}").status_code == 404
    mine = [t for t in sites(foggy, enemy.opponent) if not t.is_control_point]
    missing = [str(t) for t in mine if str(t.id) not in sent["tgos/"]]
    assert not missing


def test_events_say_nothing_about_enemy_sites(foggy: Game) -> None:
    sam = red_sam(foggy)
    events = GameUpdateEvents()
    events.update_tgo(sam)
    foggy.theater.iads_network.update_tgo(sam, events)
    foggy.red.compute_threat_zones(events)
    observe(foggy.blue, sam, ALL.IDENTIFIED)
    for account in AccountId:
        sent = GameUpdateEventsJs.from_events(events, foggy, VIEWERS[account], False)
        ours = account.value.startswith("red")
        assert [t.id for t in sent.updated_tgos] == ([sam.id] if ours else [])
        assert (Player.RED in sent.threat_zones_updated) == ours
        assert ours or not sent.deleted_iads


def test_each_level_shows_more(browsers: Browsers, foggy: Game) -> None:
    sam = red_sam(foggy)
    client = browsers.signed_in(AccountId.BLUE_OFFICER)

    def seen() -> Any:
        return client.get(f"/api/tgos/{sam.id}").json()

    exact = {
        "lat": pytest.approx(sam.position.latlng().lat),
        "lng": pytest.approx(sam.position.latlng().lng),
    }
    observe(foggy.blue, sam, ALL.SUSPECTED)
    first = seen()
    assert first["position"] != exact
    assert first["intel"]["area_radius"] > 0
    assert sam.name not in first["name"] and first["control_point_name"] == ""
    assert not first["units"] and not first["threat_ranges"] and first["task"] is None

    # Asking again must not narrow the position down.
    observe(foggy.blue, sam, ALL.SUSPECTED)
    assert seen()["position"] == first["position"]
    distance = foggy.blue.intel.sites[sam.id]
    assert (
        sam.position.distance_to_point(
            sam.position.new_in_same_map(distance.area_x, distance.area_y)
        )
        <= distance.area_radius
    )

    observe(foggy.blue, sam, ALL.LOCATED)
    second = seen()
    assert second["position"] == exact and second["name"] == sam.name
    assert not second["units"] and not second["threat_ranges"]

    observe(foggy.blue, sam, ALL.IDENTIFIED)
    third = seen()
    assert len(third["units"]) == sam.unit_count and any(third["threat_ranges"])


def test_damage_shows_only_once_assessed(foggy: Game) -> None:
    sam = red_sam(foggy)
    observe(foggy.blue, sam, ALL.IDENTIFIED)
    victim = next(u for u in sam.units if u.alive)
    before = [u.alive for u in sam.units]
    try:
        for unit in sam.units:
            unit.alive = False
        observe(foggy.blue, sam, ALL.IDENTIFIED)
        known = knowledge_of(foggy.blue, sam)
        assert known is not None and not known.is_destroyed
        assert any(known.threat_ranges)
        assert victim in known_targets(foggy.blue, sam)

        observe(foggy.blue, sam, ALL.ASSESSED)
        known = knowledge_of(foggy.blue, sam)
        assert known is not None and known.is_destroyed
        assert not any(known.threat_ranges)
        assert known_targets(foggy.blue, sam) == []

        # A look from further away doesn't bring them back to life.
        observe(foggy.blue, sam, ALL.IDENTIFIED)
        assert (known := knowledge_of(foggy.blue, sam)) and known.is_destroyed
    finally:
        for unit, alive in zip(sam.units, before):
            unit.alive = alive


def test_knowledge_ages_by_type() -> None:
    settings = Settings()
    settings.fog_of_war = FogOfWar.FULL
    ship = MagicMock(spec=NavalGroundObject)
    building = MagicMock(spec=BuildingGroundObject)
    sam = MagicMock(spec=SamGroundObject, task=None)

    def after(tgo: Any, turns: int) -> IntelLevel:
        return level_after(ALL.ASSESSED, turns, tgo, settings)

    assert all(after(t, 0) is ALL.ASSESSED for t in (ship, building, sam))
    assert after(ship, 1) is ALL.SUSPECTED and after(ship, 2) is ALL.UNKNOWN
    assert [after(sam, n) for n in (1, 2, 4, 6, 8)] == [4, 3, 2, 1, 0]
    assert after(building, 100) is ALL.IDENTIFIED
    settings.intel_ageing = IntelAgeing.FAST
    assert after(sam, 4) is ALL.UNKNOWN
    settings.fog_of_war = FogOfWar.SIMPLE
    settings.intel_lifetime = 3
    assert [after(sam, n) for n in (2, 3)] == [ALL.ASSESSED, ALL.UNKNOWN]


def test_threats_and_targets_are_limited_to_what_is_known(foggy: Game) -> None:
    sam = red_sam(foggy)
    assert foggy.red.threat_zone.threatened_by_air_defense(sam.position)
    assert not foggy.red.known_threat_zone.threatened_by_air_defense(sam.position)
    finder = ObjectiveFinder(foggy, Player.BLUE)
    assert sam not in [t for t in finder.enemy_air_defenses()]
    assert not can_target(foggy.blue, sam) and is_hidden_from_enemy(sam)

    observe(foggy.blue, sam, ALL.IDENTIFIED)
    foggy.compute_threat_zones(GameUpdateEvents())
    assert foggy.red.known_threat_zone.threatened_by_air_defense(sam.position)
    assert sam in [t for t in finder.enemy_air_defenses()]
    assert can_target(foggy.blue, sam) and not is_hidden_from_enemy(sam)

    foggy.settings.intel_limits_planner = False
    everything = ObjectiveFinder(foggy, Player.BLUE).enemy_air_defenses()
    assert len(list(everything)) > 1


def test_the_admin_can_change_the_picture(browsers: Browsers, foggy: Game) -> None:
    sam = red_sam(foggy)
    admin = browsers.signed_in(AccountId.ADMIN)
    commander = browsers.signed_in(AccountId.BLUE_COMMANDER)
    url = f"/api/tgos/{sam.id}"
    assert admin.get("/api/overview").json()["intel_side"] == "Blue"
    assert admin.get("/api/overview").json()["air_superiority"] == "unknown"
    assert admin.get(url).status_code == 404

    body = {"side": None}
    assert commander.put("/api/intel-picture", json=body).status_code == 403
    assert admin.put("/api/intel-picture", json=body).status_code == 204
    assert admin.get(url).json()["intel"] is None
    assert admin.get("/api/overview").json()["air_superiority"] != "unknown"
    assert commander.get(url).status_code == 404
    assert commander.get("/api/overview").json()["air_superiority"] == "unknown"
    changed = GameUpdateEvents(admin_picture_changed=True)
    for account in (AccountId.ADMIN, AccountId.BLUE_COMMANDER):
        sent = GameUpdateEventsJs.from_events(changed, foggy, VIEWERS[account], False)
        assert sent.new_turn == (account is AccountId.ADMIN)
    assert admin.put("/api/intel-picture", json={"side": "Neutral"}).status_code == 400


def test_missions_bring_back_reports(foggy: Game) -> None:
    package = next(
        p
        for p in foggy.blue.ato.packages
        if isinstance(p.target, TheaterGroundObject)
        and p.flights
        and p.flights[0].flight_type.is_air_to_ground
        and p.target.control_point.captured.is_red
    )
    debriefing: Any = MagicMock(base_captures=[])
    debriefing.captured_pilots_for.return_value = []
    debriefing.air_losses.surviving_flight_members.return_value = 0
    collector = IntelCollector(foggy)
    collector.after_mission(debriefing)
    assert not foggy.blue.intel.sites, "nobody came back to tell"

    debriefing.air_losses.surviving_flight_members.return_value = 2
    collector.after_mission(debriefing)
    assert isinstance(package.target, TheaterGroundObject)
    report = foggy.blue.intel.sites[package.target.id]
    assert report.level is ALL.ASSESSED and report.turn == foggy.turn + 1


def test_the_start_depends_on_the_setting(foggy: Game) -> None:
    targets = {site_of(p.target) for p in foggy.blue.ato.packages}
    planned = {t.id for t in targets if t and t.control_point.captured.is_red}
    assert planned
    for percent, expected in ((0, False), (100, True)):
        foggy.settings.starting_intel_percent = percent
        foggy.blue.intel = IntelStore()
        IntelCollector(foggy)._collect_prewar(foggy.blue)
        reports = foggy.blue.intel.sites.values()
        exact = [r for r in reports if r.level >= ALL.LOCATED]
        assert planned <= set(foggy.blue.intel.sites)
        assert (len(exact) > len(planned)) == expected
        filled = [t for t in sites(foggy, Player.RED) if any(t.units)]
        assert not expected or len(exact) >= len(filled)


def test_plans_do_not_point_at_a_hidden_fleet(foggy: Game) -> None:
    assert any(cp.is_fleet for cp in foggy.theater.enemy_points())
    foggy.set_bullseye()
    for coalition in foggy.coalitions:
        fleets = [
            cp
            for cp in foggy.theater.control_points_for(coalition.player.opponent)
            if cp.is_fleet
        ]
        where = coalition.bullseye.position
        assert all(where.distance_to_point(f.position) > 1 for f in fleets)


def test_changes_to_enemy_air_defense_links_are_not_sent(foggy: Game) -> None:
    network = foggy.theater.iads_network
    for side, sent_to_blue in ((Player.RED, False), (Player.BLUE, True)):
        sam = next(
            node.group.ground_object
            for node in network.nodes
            if node.group.ground_object.control_point.captured is side
        )
        observe(foggy.blue, sam, ALL.ASSESSED)
        events = GameUpdateEvents()
        network.update_tgo(sam, events)
        events.delete_iads_connection(sam.id, side)
        blue = VIEWERS[AccountId.BLUE_COMMANDER]
        sent = GameUpdateEventsJs.from_events(events, foggy, blue, False)
        assert (sam.id in sent.deleted_iads) is sent_to_blue
        assert sent_to_blue or not sent.updated_iads


def test_planned_missions_do_not_keep_a_fleet_as_bullseye(foggy: Game) -> None:
    waypoints = [
        w
        for p in foggy.blue.ato.packages
        for f in p.flights
        for w in f.flight_plan.waypoints
        if w.waypoint_type is FlightWaypointType.BULLSEYE
    ]
    assert waypoints
    fleet = next(cp for cp in foggy.theater.enemy_points() if cp.is_fleet)
    for waypoint in waypoints:
        waypoint.position = fleet.position
    foggy.refresh_intel(GameUpdateEvents())
    assert {(w.position.x, w.position.y) for w in waypoints} == {
        (foggy.blue.bullseye.position.x, foggy.blue.bullseye.position.y)
    }


def test_a_located_ship_does_not_name_its_fleet(foggy: Game) -> None:
    fleet = next(cp for cp in foggy.theater.enemy_points() if cp.is_fleet)
    ship = site_of(fleet)
    assert ship is not None
    observe(foggy.blue, ship, ALL.LOCATED)
    known = knowledge_of(foggy.blue, ship)
    assert known is not None
    assert (known.name, known.base_name) == ("Unidentified ships", "")
    observe(foggy.blue, ship, ALL.IDENTIFIED)
    known = knowledge_of(foggy.blue, ship)
    assert known is not None and known.base_name == fleet.name


def test_planning_against_a_located_fleet_does_not_name_it(
    foggy: Game, browsers: Browsers, monkeypatch: pytest.MonkeyPatch
) -> None:
    fleet = next(cp for cp in foggy.theater.enemy_points() if cp.is_fleet)
    ship = site_of(fleet)
    assert ship is not None
    observe(foggy.blue, ship, ALL.LOCATED)
    client = browsers.signed_in(AccountId.BLUE_COMMANDER)
    created = client.post(
        "/api/planning/packages",
        json={"side": "Blue", "kind": "control-point", "target_id": str(fleet.id)},
        headers={"If-Match": str(foggy.turn)},
    )
    assert created.status_code == 200, created.text
    package = next(
        p for p in foggy.blue.ato.packages if str(p.id) == created.json()["package_id"]
    )
    try:
        objective = foggy.blue.ato.packages[0].flights[0]
        ingress = WaypointBuilder(objective).ingress(
            FlightWaypointType.INGRESS_ANTI_SHIP, fleet.position, fleet
        )
        assert ingress.pretty_name == "INGRESS on Unidentified ships"
        with monkeypatch.context() as patch:
            patch.setattr(objective.package, "target", fleet)
            group = naming.namegen.next_aircraft_name(MagicMock(id=2), objective)
        assert group.startswith("Unidentified ships ")
        sent = [
            client.get(f"/api/{path}").text
            for path in ("ato/", f"planning/packages/{package.id}", "air-wing")
        ]
        assert "Unidentified ships" in sent[0] and "Unidentified ships" in sent[1]
        names = [p.name for p in known_places(foggy, Player.BLUE, Player.BLUE)]
        assert "Unidentified ships" in names
        # Counted first, because pytest is slow to explain a search in long text.
        assert not sum(fleet.name in text for text in (*sent, *names))

        observe(foggy.blue, ship, ALL.IDENTIFIED)
        assert fleet.name in client.get(f"/api/planning/packages/{package.id}").text
    finally:
        foggy.blue.ato.remove_package(package)


def test_culling_zones_need_the_complete_picture(foggy: Game) -> None:
    foggy.compute_unculled_zones(GameUpdateEvents())
    admin = VIEWERS[AccountId.ADMIN]
    AdminPicture.side = Player.BLUE
    assert not UnculledZoneJs.from_game(foggy, admin)
    AdminPicture.side = None
    assert UnculledZoneJs.from_game(foggy, admin)


def test_a_destroyed_site_stays_destroyed_until_seen_again(foggy: Game) -> None:
    blue, sam = foggy.blue, red_sam(foggy)
    units = list(sam.units)
    turn = foggy.turn
    finder = ObjectiveFinder(foggy, Player.BLUE)
    try:
        for unit in units:
            unit.alive = False
        observe(blue, sam, ALL.ASSESSED)
        assert sam not in finder.enemy_air_defenses()
        # A repair that nobody saw isn't known to the planner either.
        for unit in units:
            unit.alive = True
        assert sam not in finder.enemy_air_defenses()
        ruins = blue.intel.sites[sam.id]
        blue.intel.observe(sam, ALL.LOCATED, IntelSource.ELINT, turn, foggy.settings)
        assert sam in finder.enemy_air_defenses()
        blue.intel.sites[sam.id] = replace(ruins, turn=turn - 60)
        observe(blue, sam, ALL.LOCATED)
        known = knowledge_of(blue, sam)
        assert known is not None and known.ranges_to_avoid == [] and not known.units
        # A radar that is transmitting isn't in ruins.
        blue.intel.observe(sam, ALL.LOCATED, IntelSource.ELINT, turn, foggy.settings)
        known = knowledge_of(blue, sam)
        assert known is not None and known.ranges_to_avoid
        assert sam in finder.enemy_air_defenses()
    finally:
        for unit in units:
            unit.alive = True


def test_a_target_that_died_unseen_is_still_attacked(foggy: Game) -> None:
    building = next(
        t
        for t in sites(foggy, Player.RED)
        if isinstance(t, BuildingGroundObject) and any(t.units)
    )
    observe(foggy.blue, building, ALL.IDENTIFIED)
    units = list(building.units)
    try:
        for unit in units:
            unit.alive = False
        assert expected_units(foggy.blue, building) == len(units)
        task = PlanStrike(building)
        task.propose_flights()
        assert task.flights[0].num_aircraft > 0
    finally:
        for unit in units:
            unit.alive = True


def test_a_dead_early_warning_radar_does_not_transmit(foggy: Game) -> None:
    radar = next(t for t in sites(foggy, Player.RED) if isinstance(t, EwrGroundObject))
    units = list(radar.units)
    assert IntelCollector._emits(radar)
    try:
        for unit in units:
            unit.alive = False
        assert not IntelCollector._emits(radar)
    finally:
        for unit in units:
            unit.alive = True


def test_fog_can_be_lifted_after_the_campaign_ended(foggy: Game) -> None:
    lost = [(cp, cp._coalition) for cp in foggy.theater.enemy_points()]
    try:
        for cp, _ in lost:
            cp._coalition = foggy.blue
        foggy.settings.fog_of_war = FogOfWar.OFF
        events = GameUpdateEvents()
        foggy.refresh_intel(events)
        assert events.new_turn
    finally:
        for cp, coalition in lost:
            cp._coalition = coalition


def test_a_removed_site_is_reported_gone(foggy: Game) -> None:
    sam = red_sam(foggy)
    observe(foggy.blue, sam, ALL.IDENTIFIED)
    groups, sam.groups = sam.groups, []
    try:
        observe(foggy.blue, sam, ALL.SUSPECTED)
        assert knowledge_of(foggy.blue, sam) is not None
        observe(foggy.blue, sam, ALL.LOCATED)
        assert knowledge_of(foggy.blue, sam) is None
    finally:
        sam.groups = groups


def test_the_kind_of_fog_can_change_during_a_campaign(foggy: Game) -> None:
    sam = red_sam(foggy)
    observe(foggy.blue, sam, ALL.LOCATED)
    foggy.settings.fog_of_war = FogOfWar.SIMPLE
    IntelCollector(foggy).begin()
    known = knowledge_of(foggy.blue, sam)
    assert known is not None and known.units and known.ranges_to_avoid

    # What was planned while everything was visible gives its targets away.
    foggy.settings.fog_of_war = FogOfWar.OFF
    IntelCollector(foggy).begin()
    foggy.blue.intel.sites.clear()
    foggy.settings.fog_of_war = FogOfWar.FULL
    foggy.settings.starting_intel_percent = 0
    IntelCollector(foggy).begin()
    assert all(can_target(foggy.blue, p.target) for p in foggy.blue.ato.packages)


def test_an_enemy_with_only_hidden_fleets(foggy: Game) -> None:
    fleets = [cp for cp in foggy.theater.enemy_points() if cp.is_fleet]
    bases = [cp for cp in foggy.theater.enemy_points() if not cp.is_fleet]
    assert fleets
    red = foggy.red
    try:
        for cp in bases:
            cp._coalition = foggy.blue
        foggy.set_bullseye()
        where = foggy.blue.bullseye.position
        assert all(where.distance_to_point(f.position) > 1 for f in fleets)
        base = next(cp for cp in bases if cp.runway_is_operational())
        package = Package(base, foggy.db.flights)
        builder: Any = MagicMock(
            package=package,
            coalition=foggy.blue,
            is_player=Player.BLUE,
            doctrine=foggy.blue.doctrine,
            threat_zones=foggy.red.known_threat_zone,
        )
        builder._guess_enemy_position = partial(
            CapBuilder._guess_enemy_position, builder
        )
        start, end = CapBuilder.cap_racetrack_for_objective(builder, base, True)
        assert start.distance_to_point(end) > 0
    finally:
        for cp in bases:
            cp._coalition = red


def test_saves_without_intel_load_with_fog_off(campaign: Game) -> None:
    state = campaign.blue.__getstate__()
    del state["intel"]
    loaded = Coalition.__new__(Coalition)
    loaded.__setstate__(dict(state))
    assert loaded.intel == IntelStore()
    settings = Settings()
    old = {k: v for k, v in settings.__dict__.items() if "intel" not in k}
    del old["fog_of_war"]
    settings.__setstate__(old)
    assert settings.fog_of_war is FogOfWar.OFF


def test_reports_survive_a_save(foggy: Game) -> None:
    observe(foggy.blue, red_sam(foggy), ALL.ASSESSED)
    assert pickle.loads(pickle.dumps(foggy.blue.intel)) == foggy.blue.intel
