"""Which scripts control the radars and missile sites, and what they are told."""

from __future__ import annotations

from collections.abc import Iterator
from enum import Enum
from typing import Any, TYPE_CHECKING

from game.data.units import UnitClass
from game.theater.iadsnetwork.iadsrole import IadsRole

if TYPE_CHECKING:
    from game import Game
    from game.settings import Settings
    from game.theater.iadsnetwork.iadsnetwork import SkynetNode
    from game.theater.theatergroup import TheaterGroup


class AirDefenceEngine(Enum):
    """The values of the plugin setting reckoning.airDefence."""

    SKYNET = "Skynet IADS plugin, if it is on"
    MOOSE = "MOOSE (MANTIS, SEAD and SHORAD)"

    @classmethod
    def from_settings(cls, settings: Settings) -> AirDefenceEngine | None:
        """Returns the one that runs in the next mission. There is never more than one."""
        plugins = settings.plugins
        if (
            plugins.get("reckoning")
            and plugins.get("reckoning.airDefence") == cls.MOOSE.value
        ):
            return cls.MOOSE
        return cls.SKYNET if plugins.get("skynetiads") else None


class AirDefenceData:
    """Describes the network of each side for reckoning_airdefence.lua."""

    def __init__(self, game: Game) -> None:
        self.nodes = game.theater.iads_network.skynet_nodes(game)
        self.groups: dict[str, TheaterGroup] = {}
        # Some nodes are named after a unit, others after the group.
        for tgo in game.theater.ground_objects:
            for group in tgo.groups:
                self.groups[group.group_name] = group
                for unit in group.units:
                    self.groups[unit.unit_name] = group

    def group_names(self) -> Iterator[str]:
        """The names of all groups in the network."""
        for node in self.nodes:
            group = self.groups.get(node.dcs_name)
            yield node.dcs_name if group is None else group.group_name

    def all_group_names(self) -> set[str]:
        """Like group_names, with point defences, power, communications and command."""
        names = set(self.group_names())
        for node in self.nodes:
            for connected in node.connections.values():
                names.update(
                    self.groups[name].group_name
                    for name in connected
                    if name in self.groups
                )
        return names

    @staticmethod
    def _supply(node: SkynetNode) -> dict[str, Any]:
        return {
            "power": node.connections.get(IadsRole.POWER_SOURCE.value, []),
            "comms": node.connections.get(IadsRole.CONNECTION_NODE.value, []),
        }

    def _site(self, name: str) -> dict[str, Any]:
        group = self.groups[name]
        return {
            "group": group.group_name,
            "range": group.max_threat_range().meters,
            "sees": group.max_detection_range().meters,
        }

    def network(self, blue: bool) -> dict[str, Any]:
        network: dict[str, list[dict[str, Any]]] = {
            "sites": [],
            "radars": [],
            "command": [],
        }
        for node in self.nodes:
            if node.player.is_blue != blue or node.player.is_neutral:
                continue
            if node.iads_role is IadsRole.COMMAND_CENTER:
                network["command"].append({"name": node.dcs_name, **self._supply(node)})
                continue
            if (group := self.groups.get(node.dcs_name)) is None:
                continue
            site = {**self._site(node.dcs_name), **self._supply(node)}
            if node.iads_role in (IadsRole.SAM, IadsRole.SAM_AS_EWR):
                site["early_warning"] = node.iads_role is IadsRole.SAM_AS_EWR
                network["sites"].append(site)
            elif node.iads_role is IadsRole.EWR:
                unit_type = group.units[0].unit_type
                if unit_type is not None and unit_type.unit_class is UnitClass.AAA:
                    # Guns look for targets themselves.
                    continue
                if group.units[0].is_ship:
                    # Even if it lies next to a power station.
                    site.update(ship=True, power=[], comms=[])
                network["radars"].append(site)
            for name in node.connections.get(IadsRole.POINT_DEFENSE.value, []):
                if name in self.groups:
                    network["sites"].append(self._site(name))
        return network

    def controlled_groups(self) -> Iterator[str]:
        """The groups that MOOSE's scripts switch on and off."""
        for blue in (True, False):
            network = self.network(blue)
            for site in network["sites"]:
                yield site["group"]
            for radar in network["radars"]:
                if not radar.get("ship"):
                    yield radar["group"]
