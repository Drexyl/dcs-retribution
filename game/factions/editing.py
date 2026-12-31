"""Changing what a faction consists of."""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from enum import Enum
from typing import Any, TYPE_CHECKING

from game.armedforces.forcegroup import ForceGroup
from game.ato import FlightType
from game.dcs.aircrafttype import AircraftType
from game.dcs.groundunittype import GroundUnitType
from game.dcs.shipunittype import ShipUnitType
from .faction import Faction

if TYPE_CHECKING:
    from game.coalition import Coalition


class FactionCategory(Enum):
    """The parts of a faction. The values are its attributes."""

    AIRCRAFT = "aircraft"
    AWACS = "awacs"
    TANKERS = "tankers"
    FRONT_LINE = "frontline_units"
    ARTILLERY = "artillery_units"
    LOGISTICS = "logistics_units"
    INFANTRY = "infantry_units"
    PRESET_GROUPS = "preset_groups"
    AIR_DEFENSES = "air_defense_units"
    NAVAL = "naval_units"
    MISSILES = "missiles"

    @property
    def title(self) -> str:
        return {
            FactionCategory.AIRCRAFT: "Aircraft",
            FactionCategory.AWACS: "AWACS",
            FactionCategory.TANKERS: "Tankers",
            FactionCategory.FRONT_LINE: "Front line vehicles",
            FactionCategory.ARTILLERY: "Artillery",
            FactionCategory.LOGISTICS: "Logistics",
            FactionCategory.INFANTRY: "Infantry",
            FactionCategory.PRESET_GROUPS: "Preset groups",
            FactionCategory.AIR_DEFENSES: "Air defenses",
            FactionCategory.NAVAL: "Ships",
            FactionCategory.MISSILES: "Missiles",
        }[self]


#: Which classes of ground units can be added to a category. None allows them all.
_UNIT_CLASSES: dict[FactionCategory, set[str] | None] = {
    FactionCategory.FRONT_LINE: None,
    FactionCategory.ARTILLERY: {"Artillery"},
    FactionCategory.LOGISTICS: {"Logistics"},
    FactionCategory.INFANTRY: {"Infantry"},
    FactionCategory.AIR_DEFENSES: {"EarlyWarningRadar", "AAA", "SHORAD"},
    FactionCategory.MISSILES: {"Missile"},
}


def id_of(item: Any) -> str:
    """The name that identifies a unit or a group."""
    return item.name if isinstance(item, ForceGroup) else item.variant_id


def items_in(faction: Faction, category: FactionCategory) -> list[Any]:
    return sorted(getattr(faction, category.value), key=lambda i: str(i).lower())


@dataclass(frozen=True)
class Addable:
    id: str
    name: str


def addable_to(faction: Faction, category: FactionCategory) -> list[Addable]:
    """What could still be added, in the order to show it."""
    return sorted(
        (Addable(id_of(i), str(i)) for i in _addable(faction, category)),
        key=lambda a: a.name.lower(),
    )


def _addable(faction: Faction, category: FactionCategory) -> list[Any]:
    present: Collection[Any] = getattr(faction, category.value)
    if category is FactionCategory.PRESET_GROUPS:
        ForceGroup._load_all()
        names = {group.name for group in present}
        return [g for name, g in ForceGroup._by_name.items() if name not in names]
    if category is FactionCategory.NAVAL:
        return [
            ship
            for dcs_type in ShipUnitType.each_dcs_type()
            for ship in ShipUnitType.for_dcs_type(dcs_type)
            if ship not in present
        ]
    if category in _UNIT_CLASSES:
        classes = _UNIT_CLASSES[category]
        return [
            unit
            for vehicle in GroundUnitType.each_dcs_type()
            if vehicle in faction.country.vehicles
            for unit in GroundUnitType.for_dcs_type(vehicle)
            if unit not in present
            and (classes is None or unit.unit_class.value in classes)
        ]
    used = {*faction.aircraft, *faction.awacs, *faction.tankers}
    return [
        aircraft
        for plane in AircraftType.each_dcs_type()
        for aircraft in AircraftType.for_dcs_type(plane)
        if aircraft not in used and _belongs_in(aircraft, category)
    ]


def _belongs_in(aircraft: AircraftType, category: FactionCategory) -> bool:
    is_awacs = FlightType.AEWC in aircraft.task_priorities
    is_tanker = FlightType.REFUELING in aircraft.task_priorities
    if category is FactionCategory.AWACS:
        return is_awacs
    if category is FactionCategory.TANKERS:
        return is_tanker
    return not is_awacs and not is_tanker


def _forget_cached(faction: Faction) -> None:
    for name in ("accessible_units", "all_aircrafts"):
        faction.__dict__.pop(name, None)


def add_to(faction: Faction, category: FactionCategory, item_id: str) -> None:
    """Raises KeyError if there is no such thing to add."""
    for item in _addable(faction, category):
        if id_of(item) == item_id:
            units = getattr(faction, category.value)
            if isinstance(units, list):
                units.append(item)
            else:
                units.add(item)
            _forget_cached(faction)
            return
    raise KeyError(item_id)


def find_in(faction: Faction, category: FactionCategory, item_id: str) -> Any:
    """Raises KeyError if it isn't in the faction."""
    for item in getattr(faction, category.value):
        if id_of(item) == item_id:
            return item
    raise KeyError(item_id)


def remove_from(faction: Faction, category: FactionCategory, item_id: str) -> None:
    """Raises KeyError if it isn't in the faction."""
    getattr(faction, category.value).remove(find_in(faction, category, item_id))
    _forget_cached(faction)


def usage_of(coalition: Coalition, item: Any) -> str | None:
    """Why a side can't give something up yet, or None if it can.

    Counts what is on the map and not what the faction lists, because a campaign that
    holds things its own faction doesn't have breaks elsewhere.
    """
    squadrons = [s for s in coalition.air_wing.iter_squadrons() if s.aircraft == item]
    if squadrons:
        names = ", ".join(sorted(s.name for s in squadrons)[:3])
        more = " and others" if len(squadrons) > 3 else ""
        return f"{len(squadrons)} squadrons fly it ({names}{more})"
    bases = list(coalition.game.theater.control_points_for(coalition.player))
    deployed = sum(
        unit.unit_type == item
        for cp in bases
        for tgo in cp.ground_objects
        for unit in tgo.units
    )
    if isinstance(item, GroundUnitType):
        deployed += sum(cp.base.armor.get(item, 0) for cp in bases)
        deployed += sum(cp.ground_unit_orders.units.get(item, 0) for cp in bases)
        deployed += sum(t.units.get(item, 0) for t in coalition.transfers)
    return f"{deployed} of them are in use or on order" if deployed else None
