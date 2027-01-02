"""What the live battlefield modules know about the campaign.

Becomes the Lua table dcsRetribution.Reckoning, which the scripts read as
RECKONING.data. Unlike the rest of dcsRetribution, numbers and booleans keep their type.
Positions are x (north) and y (east), as in the mission file. Sides are coalition.side.

    turn        number of the turn
    theater     name of the map
    fog         "off", "simple" or "full"
    radio       by side: frequency (MHz) and modulation of its command net
    bases       by id: name, airbase (its name in DCS, if it has one), kind, side, x, y,
                operational, ship (group of an aircraft carrier)
    fronts      list: blue, red (base ids), x, y, heading (from Blue towards Red)
    routes      list: kind ("road" or "sea"), from, to (base ids), points
    squadrons   by id: name, side, base, type, owned, idle, tasks
    pools       by id: side, kind ("aircraft" or "vehicle"), type, base, count. What
                modules may spawn. See reckoning_reserves.lua
    flights     by group name: side, task, frequency, package_frequency, drone, players
                (whether any of its aircraft are for players), and for reconnaissance
                recon: range of the camera (m) and points, between which it is on.
                helicopter, and mission for the newer mission types: id, name, x, y,
                radius. See reckoning_missions.lua
    sites       by id: name, side, category, kind (what it looks like from far away),
                base, x, y, groups, statics (unit names)
    intel       by side, only with fog: by site id: level, x, y, radius, age. A module
                must not tell a side about any other enemy site
    movers      by group name: kind ("convoy", "cargo ship" or "fleet"), side, speed
                (m/s), points, and for convoys can_sleep (after they have arrived).
                See reckoning_movement.lua
    front_groups list: names of the front line groups that move. See
                reckoning_frontline.lua
    air_defence engine ("skynet", "moose" or nothing), and by side:
                sites, radars: lists of group, range and sees (how far it shoots and
                looks, m), power and comms (names of what supplies it),
                early_warning (whether a site looks for aircraft), ship
                command: list of name, power, comms
    awacs       list: group, side, callsign, frequency
    alert       list: group, side, base, pool, type. Armed fighters, one in each group,
                that are parked with their engines off. See reckoning_alert.lua
    supply      only with logistics: level ("simple" or "full"), and
                bases: by id: fuel, munitions, weapons (tonnes), reserved (what
                planned flights need of them)
                silent: list of group and base, for sites out of missiles. See
                reckoning_supply.lua
    airfields   list, those that players use: base, name, airbase (its name in DCS),
                side, x, y, atis and tower (frequency and modulation), tacan (number of
                an X channel), ils: list of frequency and runway. See
                reckoning_airfields.lua
    carriers    list, those that the script may steer: name, base, side, group, unit,
                frequency, modulation, tacan (text), start, finish (of the lane that is
                free of land), course (true), speed (m/s), and windows: list of from and
                to (seconds), when aircraft launch or land. See reckoning_carriers.lua
    sleepers    only if they are switched on: list of group and guns (whether it is
                anti-aircraft guns), for groups that may sleep while nothing is near.
                See reckoning_sleepers.lua
    owners      by group name: who controls it. See reckoning_claims.lua
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime
from typing import Any, TYPE_CHECKING

from dcs import Point

from game.ato.flighttype import FlightType
from game.ato.flightplans.onstation import killbox_radius
from game.ato.newertasks import SIMILAR
from game.ato.flightwaypointtype import FlightWaypointType
from game.data.units import UnitClass
from game.ground_forces.ai_ground_planner import reserve_armor_for
from game.intel.collector import DRONES
from game.intel.knowledge import enemy_knowledge, fog_is_on, general_kind
from game.intel.photos import camera_range
from game.logistics.depot import Depot, supplies_enabled
from game.logistics.effects import out_of_missiles
from game.logistics.needs import uses_missiles_of_base
from game.logistics.stock import Stock
from game.missiongenerator.airoperations import (
    airboss_steers,
    airfields_as_lua,
    carriers_as_lua,
)
from game.missiongenerator.airdefence import AirDefenceData, AirDefenceEngine
from game.missiongenerator.luatables import lua_table
from game.missiongenerator.sleepers import SleeperData, blue_takes_orders
from game.radio.radios import RadioFrequency, RadioRegistry
from game.reservepools import aircraft_pool_id, vehicle_pool_id
from game.theater import Player
from game.theater.theatergroup import SceneryUnit
from game.transfers import MultiGroupTransport

if TYPE_CHECKING:
    from game import Game
    from game.missiongenerator.aircraft.flightdata import FlightData
    from game.missiongenerator.missiondata import MissionData
    from game.squadrons import Squadron


def side_id(player: Player) -> int:
    if player.is_neutral:
        return 0
    return 2 if player.is_blue else 1


class ReckoningData:
    def __init__(
        self,
        game: Game,
        mission_data: MissionData,
        radio_registry: RadioRegistry,
        start_time: datetime,
    ) -> None:
        self.game = game
        self.mission_data = mission_data
        self.radio_registry = radio_registry
        self.start_time = start_time
        self.air_defence = AirDefenceData(game)

    def as_lua(self) -> str:
        return lua_table(self.collect(), "dcsRetribution.Reckoning")

    def collect(self) -> dict[str, Any]:
        settings = self.game.settings
        data: dict[str, Any] = {
            "turn": self.game.turn,
            "mission_id": self.mission_data.mission_id,
            "theater": self.game.theater.terrain.name,
            "fog": settings.fog_of_war.name.lower(),
            "radio": self._radio(),
            "bases": self._bases(),
            "fronts": self._fronts(),
            "routes": self._routes(),
            "squadrons": self._squadrons(),
            "pools": self._pools(),
            "flights": self._flights(),
            "sites": self._sites(),
            "movers": self._movers(),
            "front_groups": self.mission_data.moving_front_line_groups,
            "air_defence": self._air_defence(),
            "awacs": self._awacs(),
            "alert": self._alert(),
            "airfields": airfields_as_lua(self.game, self.mission_data),
            "carriers": carriers_as_lua(self.game, self.mission_data, self.start_time),
            "owners": self._owners(),
        }
        if fog_is_on(self.game):
            data["intel"] = self._intel()
        if supplies_enabled(self.game):
            data["supply"] = self._supply()
        if str(settings.plugins.get("reckoning.sleepers", "Off")) != "Off":
            data["sleepers"] = SleeperData(
                self.game, self.mission_data, self.air_defence.all_group_names()
            ).as_lua()
        return data

    @staticmethod
    def _position(point: Point) -> dict[str, float]:
        return {"x": point.x, "y": point.y}

    @staticmethod
    def _frequency(frequency: RadioFrequency) -> dict[str, Any]:
        return {
            "frequency": frequency.mhz,
            "modulation": 0 if frequency.modulation.name == "AM" else 1,
        }

    def _radio(self) -> dict[int, Any]:
        return {
            side_id(player): self._frequency(self.radio_registry.alloc_uhf())
            for player in (Player.BLUE, Player.RED)
        }

    def _bases(self) -> dict[str, Any]:
        bases = {}
        for cp in self.game.theater.controlpoints:
            base = {
                "name": cp.name,
                "kind": cp.cptype.name,
                "side": side_id(cp.captured),
                "operational": cp.runway_is_operational(),
                **self._position(cp.position),
            }
            if cp.dcs_airport is not None:
                base["airbase"] = cp.dcs_airport.name
            if (ship := cp.get_carrier_group_name()) is not None:
                base["ship"] = ship
            bases[str(cp.id)] = base
        return bases

    def _fronts(self) -> list[dict[str, Any]]:
        return [
            {
                "blue": str(front.blue_cp.id),
                "red": str(front.red_cp.id),
                "heading": front.blue_forward_heading.degrees,
                **self._position(front.position),
            }
            for front in self.game.theater.conflicts()
        ]

    def _routes(self) -> list[dict[str, Any]]:
        routes = []
        seen: set[tuple[str, frozenset[str]]] = set()
        for cp in self.game.theater.controlpoints:
            for kind, lanes in (("road", cp.convoy_routes), ("sea", cp.shipping_lanes)):
                for other, points in lanes.items():
                    key = (kind, frozenset([str(cp.id), str(other.id)]))
                    # Each route is stored at both ends.
                    if key in seen:
                        continue
                    seen.add(key)
                    routes.append(
                        {
                            "kind": kind,
                            "from": str(cp.id),
                            "to": str(other.id),
                            "points": [self._position(p) for p in points],
                        }
                    )
        return routes

    def _all_squadrons(self) -> Iterable[Squadron]:
        for coalition in (self.game.blue, self.game.red):
            yield from coalition.air_wing.iter_squadrons()

    def _squadrons(self) -> dict[str, Any]:
        return {
            str(squadron.id): {
                "name": str(squadron),
                "side": side_id(squadron.player),
                "base": str(squadron.location.id),
                "type": squadron.aircraft.dcs_id,
                "owned": squadron.owned_aircraft,
                "idle": squadron.untasked_crewed_aircraft,
                "tasks": sorted(
                    t.value for t in squadron.auto_assignable_mission_types
                ),
            }
            for squadron in self._all_squadrons()
        }

    def _pools(self) -> dict[str, Any]:
        pools = {}
        for squadron in self._all_squadrons():
            if (count := squadron.untasked_crewed_aircraft) > 0:
                pools[aircraft_pool_id(squadron)] = {
                    "side": side_id(squadron.player),
                    "kind": "aircraft",
                    "type": squadron.aircraft.dcs_id,
                    "base": str(squadron.location.id),
                    "count": count,
                }
        for cp in self.game.theater.controlpoints:
            if cp.captured.is_neutral:
                continue
            for unit_type, count in reserve_armor_for(cp).items():
                pools[vehicle_pool_id(cp, unit_type)] = {
                    "side": side_id(cp.captured),
                    "kind": "vehicle",
                    "type": unit_type.dcs_id,
                    "base": str(cp.id),
                    "count": count,
                }
        return pools

    def _flights(self) -> dict[str, Any]:
        flights = {}
        for flight in self.mission_data.flights:
            if not flight.group_name:
                continue
            data: dict[str, Any] = {
                "side": side_id(flight.friendly),
                "task": flight.flight_type.value,
                "frequency": flight.intra_flight_channel.mhz,
                "players": bool(flight.client_units),
            }
            if flight.aircraft_type.dcs_unit_type.id in DRONES:
                data["drone"] = True
            run = [
                self._position(w.position)
                for w in flight.waypoints
                if w.waypoint_type is FlightWaypointType.TARGET_GROUP_LOC
            ]
            if flight.flight_type in {FlightType.RECON, FlightType.BDA} and run:
                data["recon"] = {
                    "range": camera_range(flight.aircraft_type.helicopter).meters,
                    "points": run,
                }
            if flight.aircraft_type.helicopter:
                data["helicopter"] = True
            if (mission := self._special_mission(flight)) is not None:
                data["mission"] = mission
            if flight.package.frequency is not None:
                data["package_frequency"] = flight.package.frequency.mhz
            flights[flight.group_name] = data
        return flights

    def _special_mission(self, flight: FlightData) -> dict[str, Any] | None:
        """What a flight of one of the newer kinds has to do, and where."""
        if flight.flight_type not in SIMILAR:
            return None
        track = [
            w.position
            for w in flight.waypoints
            if w.waypoint_type
            in {
                FlightWaypointType.FIELD_LANDING,
                FlightWaypointType.AIRDROP,
                FlightWaypointType.TARGET_GROUP_LOC,
                FlightWaypointType.PATROL_TRACK,
                FlightWaypointType.PATROL,
            }
        ]
        if not track:
            return None
        x = sum(p.x for p in track) / len(track)
        y = sum(p.y for p in track) / len(track)
        radius = 1000.0
        if flight.flight_type is FlightType.RUNWAY_REPAIR:
            radius = 4000.0
        elif flight.flight_type in {FlightType.KILLBOX, FlightType.SCUD_HUNT}:
            radius = killbox_radius(flight.package.target).meters
        return {
            "id": str(flight.flight_id),
            "name": flight.package.target.name,
            "x": x,
            "y": y,
            "radius": radius,
        }

    def _sites(self) -> dict[str, Any]:
        sites = {}
        for cp in self.game.theater.controlpoints:
            for tgo in cp.ground_objects:
                sites[str(tgo.id)] = {
                    "name": tgo.name,
                    "side": side_id(cp.captured),
                    "category": tgo.category,
                    "kind": general_kind(tgo),
                    "base": str(cp.id),
                    "groups": [g.group_name for g in tgo.groups],
                    "statics": [
                        # pydcs adds this to the name of every static object.
                        f"{u.unit_name} object"
                        for u in tgo.units
                        if u.is_static and not isinstance(u, SceneryUnit)
                    ],
                    **self._position(tgo.position),
                }
        return sites

    def _intel(self) -> dict[int, Any]:
        intel: dict[int, Any] = {1: {}, 2: {}}
        for cp in self.game.theater.controlpoints:
            if cp.captured.is_neutral:
                continue
            for tgo in cp.ground_objects:
                if (known := enemy_knowledge(tgo)) is None:
                    continue
                intel[side_id(cp.captured.opponent)][str(tgo.id)] = {
                    "level": known.level.name.lower(),
                    "radius": known.area_radius,
                    "age": known.age,
                    **self._position(known.position),
                }
        return intel

    def _movers(self) -> dict[str, Any]:
        # Pilots who have orders to attack a convoy must be able to see it.
        targets = {
            f.package.target.name
            for f in self.mission_data.flights
            if isinstance(f.package.target, MultiGroupTransport)
        }
        ordered_around = {2} if blue_takes_orders(self.game.settings) else set()
        movers = {}
        for mover in self.mission_data.movers:
            data = mover.as_lua()
            if mover.group_name in targets or mover.side in ordered_around:
                data["can_sleep"] = False
            movers[mover.group_name] = data
        return movers

    def _air_defence(self) -> dict[Any, Any]:
        engine = AirDefenceEngine.from_settings(self.game.settings)
        data: dict[Any, Any] = {
            side_id(player): self.air_defence.network(player.is_blue)
            for player in (Player.BLUE, Player.RED)
        }
        if engine is not None:
            data["engine"] = engine.name.lower()
        return data

    def _awacs(self) -> list[dict[str, Any]]:
        return [
            {
                "group": awacs.group_name,
                "side": side_id(awacs.blue),
                "callsign": awacs.callsign,
                **self._frequency(awacs.freq),
            }
            for awacs in self.mission_data.awacs
        ]

    def _alert(self) -> list[dict[str, Any]]:
        return [
            {
                "group": jet.group_name,
                "side": side_id(jet.squadron.player),
                "base": str(jet.squadron.location.id),
                "pool": aircraft_pool_id(jet.squadron),
                "type": jet.squadron.aircraft.display_name,
            }
            for jet in self.mission_data.alert_jets
        ]

    def _supply(self) -> dict[str, Any]:
        bases = {}
        silent: list[dict[str, str]] = []
        for cp in self.game.theater.controlpoints:
            if cp.base.stock is None or cp.captured.is_neutral:
                continue
            stock = cp.base.stock
            planned = Depot(cp).planned
            bases[str(cp.id)] = {
                "reserved": {
                    "fuel": planned.fuel,
                    "munitions": planned.munitions,
                    "weapons": Stock(weapons=planned.weapons).weight,
                },
                "fuel": stock.fuel,
                "munitions": stock.munitions,
                "weapons": Stock(weapons=stock.weapons).weight,
            }
            if out_of_missiles(cp):
                silent.extend(
                    {"group": group.group_name, "base": str(cp.id)}
                    for tgo in cp.ground_objects
                    if uses_missiles_of_base(tgo)
                    for group in tgo.groups
                )
        return {
            "level": self.game.settings.logistics.value,
            "bases": bases,
            "silent": silent,
        }

    def _owners(self) -> dict[str, str]:
        plugins = self.game.settings.plugins
        owners = {}
        engine = AirDefenceEngine.from_settings(self.game.settings)
        if engine is AirDefenceEngine.SKYNET:
            owners.update({n: "skynetiads" for n in self.air_defence.group_names()})
        elif engine is AirDefenceEngine.MOOSE:
            controlled = self.air_defence.controlled_groups()
            owners.update({name: "airdefence" for name in controlled})
        for carrier in self.mission_data.carriers:
            # Those only tell a carrier when to use its radar and missiles.
            owners.pop(carrier.group_name, None)
            if airboss_steers(self.game.settings, carrier):
                owners[carrier.group_name] = "airboss"
        if plugins.get("arty") or plugins.get("artymbot"):
            owners.update({name: "artillery" for name in self._artillery_groups()})
        for pilot in self.mission_data.csar_pilot_groups.values():
            owners[pilot.group_name] = "csar"
        for flight in self.mission_data.flights:
            if flight.group_name:
                owners[flight.group_name] = "campaign"
        return owners

    def _artillery_groups(self) -> Iterable[str]:
        for tgo in self.game.theater.ground_objects:
            for group in tgo.groups:
                if group.units and (unit_type := group.units[0].unit_type):
                    if unit_type.unit_class is UnitClass.ARTILLERY:
                        yield group.group_name
        for front_line_group in (
            self.mission_data.player_frontline_groups
            + self.mission_data.enemy_frontline_groups
        ):
            if front_line_group.unit_type.unit_class is UnitClass.ARTILLERY:
                yield front_line_group.group_name
