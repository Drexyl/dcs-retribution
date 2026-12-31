"""What aircraft carry, in terms of the stock of a base."""

from __future__ import annotations

import logging
import re
from collections import Counter
from collections.abc import Collection, Iterable, Iterator, Mapping
from dataclasses import dataclass
from datetime import date
from enum import Enum, unique
from functools import lru_cache
from typing import Any, Optional, TYPE_CHECKING

from dcs.weapons_data import weapon_ids

from game.ato.loadouts import Loadout
from game.data.weapons import Pylon, Weapon, WeaponGroup
from game.dcs.aircrafttype import AircraftType

from .stock import Stock

if TYPE_CHECKING:
    from game.ato.flight import Flight
    from game.coalition import Coalition
    from game.ato.flighttype import FlightType
    from game.squadrons import Squadron

_SEVERAL_BEFORE = re.compile(r"^(\d+)\s*x\s*(.+)$")
_SEVERAL_AFTER = re.compile(r"^(.+?)\s*(?:x|\*)\s*(\d+)$")
#: Several of a weapon on one rack, such as "2x AIM-120C7" or "BRU-42A - 2 x GBU-12".
_IN_NAME = (
    re.compile(r"(?:^|- )(\d{1,2})\s?[xX*]\s"),
    re.compile(r"^(\d{1,2})x?\s(?=[A-Z])"),
    re.compile(r"\*\s?(\d{1,2})\b"),
    re.compile(r"\sx\s?(\d{1,2})$"),
)
_ROCKETS = re.compile(r"\bRkts\b|\brockets\b", re.IGNORECASE)
_GUIDED_BOMB = re.compile(r"^(GBU|KAB|JDAM|APKWS)|APKWS")


@unique
class Kind(Enum):
    """How the mission script counts what is fired."""

    AIR_TO_AIR = "aa"
    ROCKET = "rocket"
    OTHER = "other"


def split_name(group: str) -> tuple[str, int]:
    """'2xGBU-12' becomes 'GBU-12' and 2."""
    if match := _SEVERAL_BEFORE.match(group):
        return match[2].strip(), int(match[1])
    if match := _SEVERAL_AFTER.match(group):
        return match[1].strip(), int(match[2])
    return group, 1


@dataclass(frozen=True)
class Store:
    """What hangs on a pylon."""

    #: The name in a stock, for guided weapons.
    name: Optional[str]
    count: int
    #: Tonnes, all of it together.
    weight: float
    kind: Kind


def store_for(weapon: Weapon) -> Optional[Store]:
    """None for pods, fuel tanks and everything else that isn't used up."""
    if weapon.clsid not in weapon_ids:
        # From a mod that isn't switched on.
        return None
    return _store_for(weapon)


@lru_cache(maxsize=None)
def _store_for(weapon: Weapon) -> Optional[Store]:
    group = weapon.weapon_group
    folder = group.folder
    if folder not in ("a2a-missiles", "bombs", "rockets", "standoff"):
        # Not every rocket pod is in the campaign's lists.
        if folder in ("pods", "fuel") or not _ROCKETS.search(weapon.name):
            return None
        folder = "rockets"
    name, count = split_name(group.name)
    if count == 1:
        for pattern in _IN_NAME:
            if match := pattern.search(weapon.name):
                count = max(1, int(match[1]))
                break
    kind = Kind.OTHER
    if folder == "a2a-missiles":
        kind = Kind.AIR_TO_AIR
    elif folder == "rockets":
        kind = Kind.ROCKET
    guided = folder in ("a2a-missiles", "standoff") or _GUIDED_BOMB.search(name)
    return Store(
        name if guided else None,
        count,
        max(0.0, float(weapon.pydcs_data.get("weight") or 0)) / 1000,
        kind,
    )


@lru_cache(maxsize=None)
def weapon_weight(name: str) -> float:
    """Tonnes for one guided weapon."""
    weights = [
        store.weight / store.count
        for weapon in _weapons_named().get(name, ())
        if (store := store_for(weapon)) is not None and store.weight > 0
    ]
    return min(weights) if weights else 0.25


@lru_cache(maxsize=1)
def _weapons_named() -> Mapping[str, list[Weapon]]:
    named: dict[str, list[Weapon]] = {}
    for group in WeaponGroup.every():
        named.setdefault(split_name(group.name)[0], []).extend(group.weapons)
    return named


def stores_on(loadout: Loadout) -> Iterator[Store]:
    for weapon in loadout.pylons.values():
        if weapon is not None and (store := store_for(weapon)) is not None:
            yield store


def armament(stores: Iterable[Store], counted: Collection[str]) -> Stock:
    """What it takes to load an aircraft.

    Weapons that a base doesn't count are general munitions.
    """
    weapons: Counter[str] = Counter()
    munitions = 0.0
    for store in stores:
        if store.name is not None and store.name in counted:
            weapons[store.name] += store.count
        else:
            munitions += store.weight
    return Stock(0, munitions, dict(weapons))


_carried: dict[Any, tuple[Store, ...]] = {}


def stores_carried(flight: Flight, loadout: Loadout) -> tuple[Store, ...]:
    """What is on the aircraft, once the date of the campaign was taken into account."""
    game, faction = flight.coalition.game, flight.coalition.faction
    if not game.settings.restrict_weapons_by_date or loadout.date is not None:
        return tuple(stores_on(loadout))
    # Replacing weapons is slow, and this is asked for every flight again and again.
    key = (
        flight.unit_type.variant_id,
        loadout.is_custom,
        tuple(sorted((n, w.clsid) for n, w in loadout.pylons.items() if w)),
        game.date,
        faction.name,
        tuple(sorted(faction.weapons_introduction_year_overrides.items())),
    )
    if key not in _carried:
        if len(_carried) > 2000:
            _carried.clear()
        older = loadout.degrade_for_date(flight.unit_type, game.date, faction)
        _carried[key] = tuple(stores_on(older))
    return _carried[key]


def weapons_of(squadron: Squadron, sorties: float) -> Counter[str]:
    """How many guided weapons a squadron should have for a number of sorties.

    Its usual missions decide. Everything else in its presets is there for one sortie
    of a pair.
    """
    game = squadron.coalition.game
    until = game.date if game.settings.restrict_weapons_by_date else None
    usual, possible = _guided_weapons(
        squadron.aircraft, frozenset(squadron.auto_assignable_mission_types)
    )
    wanted: Counter[str] = Counter()
    needed: float
    aircraft = squadron.owned_aircraft + max(0, squadron.pending_deliveries)
    if aircraft <= 0:
        return wanted
    for name, count in possible.items():
        if until is None or _available(name, until, squadron):
            needed = 2 * count
            if name in usual:
                needed = max(needed, usual[name] * aircraft * sorties)
            wanted[name] = int(needed + 0.5)
    if until is not None:
        # An older weapon stands in for each one that doesn't exist yet.
        for name, per_aircraft in usual.items():
            if name in wanted:
                continue
            older = _older(name, until, squadron)
            if older is not None:
                wanted[older] = max(
                    wanted[older], int(per_aircraft * aircraft * sorties + 0.5)
                )
    return wanted


def _available(name: str, when: date, squadron: Squadron) -> bool:
    return any(
        w.available_on(when, squadron.coalition.faction)
        for w in _weapons_named().get(name, ())
    )


def _older(name: str, when: date, squadron: Squadron) -> Optional[str]:
    weapons = _weapons_named().get(name)
    group = weapons[0].weapon_group if weapons else None
    while group is not None:
        candidate = split_name(group.name)[0]
        if _available(candidate, when, squadron):
            store = store_for(group.weapons[0]) if group.weapons else None
            return candidate if store is not None and store.name is not None else None
        group = group.fallback
    return None


@lru_cache(maxsize=512)
def _guided_weapons(
    aircraft: AircraftType, tasks: frozenset[FlightType]
) -> tuple[dict[str, float], dict[str, int]]:
    """Per aircraft: how many are used on average, and the most that any preset has."""
    possible: Counter[str] = Counter()
    try:
        for loadout in Loadout.iter_for_aircraft(aircraft):
            for name, count in _guided_on(loadout).items():
                possible[name] = max(possible[name], count)
    except Exception:
        logging.exception("Could not read the loadouts of %s", aircraft)
    usual: dict[str, float] = {}
    for task in tasks:
        loadout = Loadout.default_for_task_and_aircraft(task, aircraft.dcs_unit_type)
        for name, count in _guided_on(loadout).items():
            usual[name] = max(usual.get(name, 0), count)
            possible[name] = max(possible[name], count)
    # An aircraft flies one of its missions, not all of them.
    if len(tasks) > 1:
        usual = {name: count * 0.6 for name, count in usual.items()}
    return usual, dict(possible)


@lru_cache(maxsize=None)
def usual_stores(aircraft: AircraftType, task: FlightType) -> tuple[Store, ...]:
    """What the default loadout has for the mission itself, without what else is on it."""
    try:
        loadout = Loadout.default_for_task_and_aircraft(task, aircraft.dcs_unit_type)
    except Exception:
        logging.exception("Could not read the loadouts of %s", aircraft)
        return ()
    return tuple(s for s in stores_on(loadout) if is_for(s, task))


_dated: dict[Any, Loadout] = {}


def dated_loadout(
    coalition: Coalition, aircraft: AircraftType, task: FlightType
) -> Loadout:
    """The default loadout, without what doesn't exist yet in the campaign."""
    game, faction = coalition.game, coalition.faction
    if not game.settings.restrict_weapons_by_date:
        return Loadout.default_for_task_and_aircraft(task, aircraft.dcs_unit_type)
    key = (
        aircraft.variant_id,
        task,
        game.date,
        faction.name,
        tuple(sorted(faction.weapons_introduction_year_overrides.items())),
    )
    if key not in _dated:
        if len(_dated) > 2000:
            _dated.clear()
        loadout = Loadout.default_for_task_and_aircraft(task, aircraft.dcs_unit_type)
        _dated[key] = loadout.degrade_for_date(aircraft, game.date, faction)
    return _dated[key]


def is_for(store: Store, task: FlightType) -> bool:
    """True if the mission is about using it."""
    if task.is_air_to_air:
        return store.kind is Kind.AIR_TO_AIR
    return task.is_air_to_ground and store.kind is not Kind.AIR_TO_AIR


def _guided_on(loadout: Loadout) -> Counter[str]:
    weapons: Counter[str] = Counter()
    for store in stores_on(loadout):
        if store.name is not None:
            weapons[store.name] += store.count
    return weapons


def weapons_in_stock_only(
    loadout: Loadout,
    aircraft: AircraftType,
    in_stock: Mapping[str, int],
    each: int,
) -> Loadout:
    """Replaces what isn't in stock with the next best weapon that is.

    Args:
        each: How many aircraft will carry the loadout.
    """
    left = dict(in_stock)
    result = loadout.clone()
    changed = False
    for number, weapon in sorted(loadout.pylons.items()):
        if weapon is None or _take(weapon, left, each):
            continue
        pylon = Pylon.for_aircraft(aircraft, number)
        changed = True
        result.pylon_settings.pop(number, None)
        result.pylons.pop(number, None)
        for fallback in weapon.fallbacks:
            store = store_for(fallback)
            if (
                store is not None
                # Otherwise the base would never run out of the older weapon.
                and (store.name is None or store.name in left)
                and pylon.can_equip(fallback)
                and _take(fallback, left, each)
            ):
                result.pylons[number] = fallback
                break
    return result if changed else loadout


def _take(weapon: Weapon, left: dict[str, int], each: int) -> bool:
    store = store_for(weapon)
    if store is None or store.name is None or store.name not in left:
        return True
    needed = store.count * each
    if left[store.name] < needed:
        return False
    left[store.name] -= needed
    return True
