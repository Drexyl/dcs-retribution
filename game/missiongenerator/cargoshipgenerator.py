from __future__ import annotations

import itertools
from typing import Optional, TYPE_CHECKING

from dcs import Mission
from dcs.unitgroup import ShipGroup

from game.missiongenerator.missiondata import MissionData
from game.missiongenerator.pathingdata import pathing_enabled
from game.transfers import CargoShip
from game.unitmap import UnitMap
from game.utils import knots

if TYPE_CHECKING:
    from game import Game


class CargoShipGenerator:
    def __init__(
        self,
        mission: Mission,
        game: Game,
        unit_map: UnitMap,
        mission_data: Optional[MissionData] = None,
    ) -> None:
        self.mission = mission
        self.game = game
        self.unit_map = unit_map
        self.mission_data = mission_data
        self.count = itertools.count()

    def generate(self) -> None:
        # Reset the count to make generation deterministic.
        if not self.game.settings.perf_disable_cargo_ships:
            for coalition in self.game.coalitions:
                for ship in coalition.transfers.cargo_ships:
                    self.generate_cargo_ship(ship)

    def generate_cargo_ship(self, ship: CargoShip) -> ShipGroup:
        coalition = self.game.coalition_for(ship.player_owned)
        waypoints = ship.route

        country = coalition.faction.country
        country = self.mission.country(country.name)

        group = self.mission.ship_group(
            country,
            ship.name,
            coalition.faction.cargo_ship.dcs_unit_type,
            position=waypoints[0],
            group_size=1,
        )
        for waypoint in waypoints[1:]:
            # 12 knots is very slow but it's also nearly the max allowed by DCS for this
            # type of ship.
            group.add_waypoint(waypoint, speed=knots(12).kph)
        self.unit_map.add_cargo_ship(group, ship)
        if self.mission_data is not None and pathing_enabled(self.game.settings):
            self.mission_data.pathing_cargo_ships.append((ship.name, ship.player_owned))
        return group
