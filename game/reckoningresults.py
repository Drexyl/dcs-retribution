"""What the live battlefield modules reported at the end of a mission.

The scripts write it to state.json under "reckoning" (see
resources/plugins/reckoning/reckoning_results.lua). Everything is optional: missions
without the plugin, and state files from older versions, don't have it. An entry that
makes no sense is skipped, so that it can't cost the rest of the mission's results.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any, Optional, TypeVar
from uuid import UUID

from game.intel.report import IntelLevel, IntelSource
from game.theater.player import Player

T = TypeVar("T")

#: The version of the format that the scripts write (RECKONING.VERSION).
SUPPORTED_VERSION = 1


@dataclass(frozen=True)
class ReportedIntel:
    side: Player
    #: Of a ground object or of a base.
    site: UUID
    level: IntelLevel
    source: IntelSource


@dataclass(frozen=True)
class ReserveUse:
    """How a module used the aircraft or vehicles that were in reserve."""

    #: See reservepools.py.
    pool: str
    drawn: int
    lost: int
    #: How many there were in reserve when the mission was made.
    size: Optional[int] = None


@dataclass(frozen=True)
class StockLevel:
    base: UUID
    item: str
    amount: float


@dataclass(frozen=True)
class Delivery:
    transfer: UUID
    base: UUID
    amount: float


@dataclass(frozen=True)
class TaskResult:
    id: str
    result: str
    detail: str


@dataclass(frozen=True)
class SortieUse:
    """What one aircraft used up."""

    unit: str
    #: Kilograms.
    fuel: float
    #: By kind of weapon (see game/logistics/arsenal.py), as a share of what it had at
    #: first. More than 1 if it was rearmed.
    fired: dict[str, float]


@dataclass(frozen=True)
class SupplyRun:
    """Something that a player carried from one base to another."""

    origin: UUID
    destination: UUID
    #: "fuel", "munitions" or "weapons".
    kind: str
    tonnes: float


@dataclass(frozen=True)
class ReckoningResults:
    intel: tuple[ReportedIntel, ...] = ()
    reserves: tuple[ReserveUse, ...] = ()
    # Nothing in the campaign uses these three yet.
    stock: tuple[StockLevel, ...] = ()
    deliveries: tuple[Delivery, ...] = ()
    tasks: tuple[TaskResult, ...] = ()
    sorties: tuple[SortieUse, ...] = ()
    #: Missiles that the sites of each base fired.
    site_shots: Mapping[UUID, int] = field(default_factory=dict)
    supply_runs: tuple[SupplyRun, ...] = ()
    #: Modules that ran until the end.
    working_modules: tuple[str, ...] = ()
    #: Modules that were switched off because of errors.
    failed_modules: tuple[str, ...] = ()
    #: Groups that should have been created by script, but weren't. Their units never
    #: existed in the mission, so they weren't lost either.
    missing_groups: tuple[str, ...] = ()

    @classmethod
    def from_json(cls, data: Any) -> ReckoningResults:
        if not isinstance(data, dict):
            return cls()
        if data.get("version") != SUPPORTED_VERSION:
            logging.warning(
                "Ignoring live battlefield results of unknown version %r",
                data.get("version"),
            )
            return cls()
        spawned = data.get("spawned")
        missing = spawned.get("failed") if isinstance(spawned, dict) else None
        results = cls(
            intel=_read(data, "intel", _intel),
            reserves=_read(data, "reserves", _reserve),
            stock=_read(data, "stock", _stock),
            deliveries=_read(data, "deliveries", _delivery),
            tasks=_read(data, "tasks", _task),
            sorties=_read(data, "sorties", _sortie),
            site_shots=dict(_read(data, "site_shots", _site_shots)),
            supply_runs=_read(data, "supply_runs", _supply_run),
            working_modules=_read(data, "modules", _working_module),
            failed_modules=_read(data, "modules", _failed_module),
            missing_groups=tuple(str(name) for name in _entries(missing)),
        )
        return results

    def log_problems(self) -> None:
        for name in self.failed_modules:
            logging.error(
                "The live battlefield module %s was switched off during the mission. "
                "The reason is in dcs.log, in lines that contain RECKONING.",
                name,
            )
        if self.missing_groups:
            logging.error(
                "These groups could not be created in the mission: %s",
                ", ".join(self.missing_groups),
            )


def _entries(value: Any) -> Iterable[Any]:
    # An empty Lua table could be a list or an object. Both mean that there is nothing.
    return value if isinstance(value, list) else ()


def _read(
    data: dict[str, Any], key: str, parse: Callable[[Any], Optional[T]]
) -> tuple[T, ...]:
    parsed = []
    for entry in _entries(data.get(key)):
        try:
            item = parse(entry)
        except (AttributeError, KeyError, OverflowError, TypeError, ValueError):
            logging.warning("Ignoring malformed %s result: %s", key, entry)
            continue
        if item is not None:
            parsed.append(item)
    return tuple(parsed)


def _intel(entry: Any) -> ReportedIntel:
    return ReportedIntel(
        side={1: Player.RED, 2: Player.BLUE}[entry["side"]],
        site=UUID(entry["site"]),
        level=IntelLevel[entry["level"].upper()],
        source=IntelSource[entry["source"].upper()],
    )


def _count(value: Any) -> int:
    count = int(value)
    if count < 0:
        raise ValueError("Negative count")
    return count


def _reserve(entry: Any) -> ReserveUse:
    return ReserveUse(
        pool=str(entry["pool"]),
        drawn=_count(entry["drawn"]),
        lost=_count(entry["lost"]),
        size=_count(entry["size"]) if "size" in entry else None,
    )


def _stock(entry: Any) -> StockLevel:
    return StockLevel(UUID(entry["base"]), str(entry["item"]), float(entry["amount"]))


def _delivery(entry: Any) -> Delivery:
    return Delivery(
        UUID(entry["transfer"]), UUID(entry["base"]), float(entry["amount"])
    )


def _amount(value: Any, most: float) -> float:
    amount = float(value)
    if not 0 <= amount <= most:
        raise ValueError("Impossible amount")
    return amount


def _sortie(entry: Any) -> SortieUse:
    # An empty Lua table is written as a list.
    fired = entry["fired"] or {}
    return SortieUse(
        str(entry["unit"]),
        _amount(entry["fuel"], 1_000_000),
        {str(kind): _amount(share, 100) for kind, share in fired.items()},
    )


def _site_shots(entry: Any) -> tuple[UUID, int]:
    return UUID(entry["base"]), _count(entry["count"])


def _supply_run(entry: Any) -> SupplyRun:
    if entry["kind"] not in ("fuel", "munitions", "weapons"):
        raise ValueError("Unknown kind")
    return SupplyRun(
        UUID(entry["origin"]),
        UUID(entry["destination"]),
        entry["kind"],
        _amount(entry["tonnes"], 10_000),
    )


def _task(entry: Any) -> TaskResult:
    if entry["result"] not in ("success", "partial", "failed"):
        raise ValueError("Unknown result")
    return TaskResult(str(entry["id"]), entry["result"], str(entry.get("detail", "")))


def _working_module(entry: Any) -> Optional[str]:
    return str(entry["name"]) if entry["state"] == "running" else None


def _failed_module(entry: Any) -> Optional[str]:
    return str(entry["name"]) if entry["state"] == "failed" else None
