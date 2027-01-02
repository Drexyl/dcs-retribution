"""Ties live data to the campaign."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from math import hypot
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from game.unitmap import UnitMap
from .picture import LiveLoss, LivePicture, LiveUnit, LiveUnitKind

if TYPE_CHECKING:
    from game.ato.flight import Flight
    from game.theater.theatergroundobject import TheaterGroundObject

#: What hasn't moved this far is where the campaign's map shows it already.
MOVED_METERS = 100.0


def has_orders(flight: Flight) -> bool:
    """False for parked spare aircraft, which are given a flight that nobody planned."""
    return flight in flight.package.flights


@dataclass(frozen=True)
class Identity:
    """What the campaign calls a unit. Only for its own side."""

    #: Such as its flight and pilot, its convoy or its site.
    label: str
    #: The name of its type for people.
    type_name: str
    flight_id: UUID | None = None


class LiveTracker:
    """Keeps the latest picture of one mission. Safe to read from any thread."""

    def __init__(self, unit_map: UnitMap) -> None:
        self._unit_map = unit_map
        self.picture: LivePicture | None = None
        #: True if nothing has come for a while, as when the mission is paused.
        self.silent = False
        self._first_seen: dict[str, tuple[float, float]] = {}
        self._moved: set[str] = set()
        self._ids: dict[str, UUID] = {}

    def update(self, picture: LivePicture) -> None:
        if self.picture is not None and picture.time < self.picture.time:
            # The mission was started once more.
            self._first_seen.clear()
            self._moved.clear()
        for unit in picture.units:
            self._register(unit.name)
            x, y = self._first_seen.setdefault(unit.name, (unit.x, unit.y))
            if hypot(unit.x - x, unit.y - y) >= MOVED_METERS:
                self._moved.add(unit.name)
        for loss in picture.losses:
            self._register(self._key(loss))
        self.silent = False
        self.picture = picture

    def _register(self, name: str) -> None:
        if name not in self._ids:
            self._ids[name] = uuid4()

    def id_of(self, name: str) -> UUID:
        """Random, because the name of a unit says too much, and a number would tell how
        many others there are.
        """
        return self._ids[name]

    @staticmethod
    def _key(loss: LiveLoss) -> str:
        # A player can lose several aircraft with the same name.
        return f"{loss.name} lost at {loss.time}"

    def id_of_loss(self, loss: LiveLoss) -> UUID:
        return self._ids[self._key(loss)]

    def units(
        self,
        picture: LivePicture,
        is_on_map: Callable[[TheaterGroundObject], bool] = lambda _: True,
    ) -> Iterator[LiveUnit]:
        """Everything that the campaign's own map doesn't show already.

        Args:
            is_on_map: Whether the map shows a site to whoever this is for.
        """
        for unit in picture.units:
            if self._is_worth_showing(unit, is_on_map):
                yield unit

    def _is_worth_showing(
        self, unit: LiveUnit, is_on_map: Callable[[TheaterGroundObject], bool]
    ) -> bool:
        if unit.kind is LiveUnitKind.SHIP or unit.in_air or unit.name in self._moved:
            return True
        units = self._unit_map
        if unit.kind is LiveUnitKind.VEHICLE:
            # Parts of sites and parked reserves wait where the campaign put them.
            if (site := units.theater_units(unit.name)) is not None:
                return not is_on_map(site.theater_unit.ground_object)
            return unit.name not in units.motorpool_units
        flying = units.flight(unit.name)
        return unit.is_player or flying is not None and has_orders(flying.flight)

    def identify(self, name: str, type_id: str) -> Identity:
        units = self._unit_map
        if (flying := units.flight(name)) is not None:
            flight = flying.flight
            planned = has_orders(flight)
            label = str(flight.squadron)
            if planned:
                label = flight.custom_name or f"{flight.flight_type} {label}"
            if flying.pilot is not None:
                label = f"{label}, {flying.pilot.name}"
            return Identity(
                label, flight.unit_type.display_name, flight.id if planned else None
            )
        if (convoy := units.convoy_unit(name)) is not None:
            return Identity(convoy.convoy.name, convoy.unit_type.display_name)
        if (ship := units.cargo_ship(name)) is not None:
            return Identity(ship.name, type_id)
        ground = units.front_line_unit(name) or units.motorpool_unit(name)
        if ground is not None:
            return Identity(
                f"Ground forces of {ground.origin.name}", ground.unit_type.display_name
            )
        if (theater := units.theater_units(name)) is not None:
            unit = theater.theater_unit
            return Identity(unit.ground_object.name, unit.type_name)
        return Identity(type_id, type_id)
