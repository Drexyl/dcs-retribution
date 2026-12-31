"""Where a squadron can move to, and whether its aircraft fit there."""

from __future__ import annotations

from collections.abc import Iterator
from copy import deepcopy
from dataclasses import dataclass, field

from game.dcs.aircrafttype import AircraftType
from game.theater import ControlPoint, ParkingType
from .squadron import Squadron


@dataclass(frozen=True)
class ParkingRoom:
    #: How many more aircraft of the type fit.
    free: int
    #: Squadrons that are already more than the base has places for.
    overflowing: list[Squadron] = field(default_factory=list)


def room_for(aircraft: AircraftType, base: ControlPoint) -> ParkingRoom:
    """Counts the parking places that will be free next turn and are large enough."""
    settings = base.coalition.game.settings
    if base.dcs_airport is None:
        parking = ParkingType().from_aircraft(aircraft, settings.ground_start_ai_planes)
        return ParkingRoom(base.unclaimed_parking(parking))

    airport = deepcopy(base.dcs_airport)
    helipads = base.total_aircraft_parking(ParkingType(rotary_wing=True))
    ground_spawns = base.total_aircraft_parking(ParkingType(fixed_wing_stol=True))
    # Squadrons that are leaving still count, because they return if their destination
    # is captured this turn.
    occupants = list(base.squadrons)
    occupants += [
        s for s in base.coalition.air_wing.iter_squadrons() if s.destination == base
    ]
    overflowing = []
    for squadron in occupants:
        is_helicopter = squadron.aircraft.helicopter
        uses_ground_spawns = (
            is_helicopter
            or squadron.aircraft.lha_capable
            or squadron.aircraft.flyable
            or settings.ground_start_ai_planes
        )
        for count in range(squadron.owned_aircraft):
            if helipads > 0 and is_helicopter:
                helipads -= 1
            elif ground_spawns > 0 and uses_ground_spawns:
                ground_spawns -= 1
            else:
                slot = airport.free_parking_slot(squadron.aircraft.dcs_unit_type)
                if slot is None:
                    overflowing.append(squadron)
                    break
                slot.unit_id = id(squadron) + count
    free = len(airport.free_parking_slots(aircraft.dcs_unit_type))
    return ParkingRoom(free + helipads + ground_spawns, overflowing)


@dataclass(frozen=True)
class Destination:
    base: ControlPoint
    room: ParkingRoom
    #: How many aircraft don't fit.
    missing: int

    @property
    def is_possible(self) -> bool:
        return self.missing == 0 and self.room.free > 0


def destinations_for(squadron: Squadron) -> Iterator[Destination]:
    """Friendly bases that could take the squadron, by name."""
    size = squadron.expected_size_next_turn
    parking = ParkingType().from_squadron(squadron)
    theater = squadron.coalition.game.theater
    for base in sorted(theater.control_points_for(squadron.player), key=str):
        if base == squadron.location or not base.can_operate(squadron.aircraft):
            continue
        room = room_for(squadron.aircraft, base)
        if (
            squadron.destination is not base
            and base.unclaimed_parking(parking) < size
            and room.free < size
        ):
            continue
        yield Destination(base, room, max(0, squadron.owned_aircraft - room.free))
