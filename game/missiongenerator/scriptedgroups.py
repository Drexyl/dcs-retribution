"""Moves groups out of the mission file, for the mission script to create.

DCS creates everything in a mission file when the mission is opened. Groups that are
created by script instead can wait until they are needed. They keep the names they would
have had, because the campaign recognizes losses by unit name.

Nothing that the mission file refers to by id is moved: DCS might give a group that is
created by script another id, and the reference would then be to nothing, or to something
else.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, TYPE_CHECKING

from dcs import Mission
from dcs.unit import Vehicle
from dcs.unitgroup import MovingGroup

from game.missiongenerator.luatables import lua_table

if TYPE_CHECKING:
    from game.settings import Settings
    from game.unitmap import UnitMap

# Group.Category in the DCS scripting engine.
_GROUND = 2
_SHIP = 3

SIDE_IDS = {"neutrals": 0, "red": 1, "blue": 2}

#: Where tasks and waypoints keep the ids of other groups and units.
_GROUP_ID_KEYS = {"groupId"}
_GROUP_ID_LISTS = {"groupsForEmbarking"}
_UNIT_ID_KEYS = {"unitId", "linkUnit", "helipadId"}


class ScriptedGroupsOption(Enum):
    """The values of the plugin setting reckoning.scriptedGroups."""

    NONE = "None"
    SUPPLY = "Convoys and cargo ships"
    SITES = "Convoys, cargo ships and ground sites"

    @classmethod
    def from_settings(cls, settings: Settings) -> ScriptedGroupsOption:
        if not settings.plugins.get("reckoning"):
            return cls.NONE
        try:
            return cls(settings.plugins.get("reckoning.scriptedGroups"))
        except ValueError:
            return cls.NONE


@dataclass
class References:
    """The ids that something in the mission file points to."""

    groups: set[int] = field(default_factory=set)
    units: set[int] = field(default_factory=set)

    @classmethod
    def in_mission(cls, mission: Mission) -> References:
        found = cls()
        for trigger in mission.triggerrules.triggers:
            for rule in [*trigger.rules, *trigger.actions]:
                for name in ("group", "groupid"):
                    if isinstance(value := getattr(rule, name, None), int):
                        found.groups.add(value)
                if isinstance(value := getattr(rule, "unit", None), int):
                    found.units.add(value)
        for coalition in mission.coalition.values():
            for country in coalition.countries.values():
                groups: list[MovingGroup[Any]] = [
                    *country.vehicle_group,
                    *country.ship_group,
                    *country.plane_group,
                    *country.helicopter_group,
                ]
                for group in groups:
                    for point in group.points:
                        found._search(point.dict())
                    for task in group.tasks:
                        found._search(task.dict())
        return found

    def _search(self, value: Any) -> None:
        if isinstance(value, list):
            for item in value:
                self._search(item)
        if not isinstance(value, dict):
            return
        if value.get("id") == "EPLRS":
            # Its groupId is the number of a datalink network, not of a group.
            return
        for key, item in value.items():
            if key in _GROUP_ID_KEYS and isinstance(item, int):
                self.groups.add(item)
            elif key in _UNIT_ID_KEYS and isinstance(item, int):
                self.units.add(item)
            elif key in _GROUP_ID_LISTS:
                ids = item.values() if isinstance(item, dict) else item
                self.groups.update(ids)
            else:
                self._search(item)

    def include(self, group: MovingGroup[Any]) -> bool:
        return group.id in self.groups or any(u.id in self.units for u in group.units)


@dataclass(frozen=True)
class ScriptedGroup:
    side: int
    country: int
    category: int
    group: dict[str, Any]
    #: False if a module asks for the group during the mission.
    at_start: bool = True

    def for_lua(self) -> dict[str, Any]:
        return {
            "when": "start" if self.at_start else "request",
            "side": self.side,
            "country": self.country,
            "category": self.category,
            "group": self.group,
        }


def scripted_groups_lua(groups: list[ScriptedGroup]) -> str:
    # Tabs make the file easier to read when somebody has to debug a mission.
    return lua_table([g.for_lua() for g in groups], "RECKONING_GROUPS", 1) + "\n"


class ScriptedGroupExtractor:
    def __init__(self, mission: Mission, unit_map: UnitMap) -> None:
        self.mission = mission
        self.unit_map = unit_map
        self.strings: dict[str, str] = mission.translation.strings.get("DEFAULT", {})

    def extract(self, option: ScriptedGroupsOption) -> list[ScriptedGroup]:
        """Removes the groups that the option asks for from the mission."""
        if option is ScriptedGroupsOption.NONE:
            return []
        references = References.in_mission(self.mission)
        extracted: list[ScriptedGroup] = []
        kept = 0
        for side, country, groups, category in self._lists():
            for group in list(groups):
                if not self._is_wanted(group, option):
                    continue
                if references.include(group) or not self._starts_normally(group):
                    kept += 1
                    continue
                groups.remove(group)
                extracted.append(
                    ScriptedGroup(side, country, category, self.as_table(group))
                )
        logging.info(
            "%d groups will be created by script. %d more stay in the mission file, "
            "which refers to them.",
            len(extracted),
            kept,
        )
        return extracted

    def _lists(self) -> Iterator[tuple[int, int, list[Any], int]]:
        for name, coalition in self.mission.coalition.items():
            for country in coalition.countries.values():
                yield SIDE_IDS[name], country.id, country.vehicle_group, _GROUND
                yield SIDE_IDS[name], country.id, country.ship_group, _SHIP

    def _is_wanted(self, group: MovingGroup[Any], option: ScriptedGroupsOption) -> bool:
        names = [str(u.name) for u in group.units]
        if not names:
            return False
        if all(
            n in self.unit_map.convoys or n in self.unit_map.cargo_ships for n in names
        ):
            return True
        # Warships stay: they are also bases and warehouses, which have to be in the
        # mission file.
        return option is ScriptedGroupsOption.SITES and all(
            isinstance(unit, Vehicle)
            and str(unit.name) in self.unit_map.theater_objects
            for unit in group.units
        )

    @staticmethod
    def _starts_normally(group: MovingGroup[Any]) -> bool:
        return (
            not group.late_activation
            and not group.start_time
            and group.spawn_probability == 1.0
        )

    def as_table(self, group: MovingGroup[Any]) -> dict[str, Any]:
        table = self._translate(group.dict())
        assert isinstance(table, dict)
        return table

    def _translate(self, value: Any) -> Any:
        """Replaces the keys of texts, which only work in a mission file."""
        if isinstance(value, dict):
            return {k: self._translate(v) for k, v in value.items()}
        if isinstance(value, list):
            return [self._translate(v) for v in value]
        if isinstance(value, str):
            return self.strings.get(value, value)
        return value
