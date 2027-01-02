"""Who took part in a mission, by the ids that debrief.log uses."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from game.theater.player import Player
from .events import DebriefLog, Party

if TYPE_CHECKING:
    from game.unitmap import FlyingUnit, UnitMap

#: How much of what a log tells must fit. Mods can rename types.
REQUIRED_MATCHES = 0.8

#: Clocks and file systems round times.
FILE_TIME_TOLERANCE_SECONDS = 2.0
CLOCK_TOLERANCE_SECONDS = 1.0
SECONDS_PER_DAY = 86400


@dataclass(frozen=True)
class RosterEntry:
    """What the campaign knew about a unit when the mission started.

    Only holds text, because the turn that follows changes or removes the units.
    """

    #: In the mission.
    unit_name: str
    #: DCS's id.
    type_id: str
    #: Null for what isn't part of the campaign, such as infantry.
    side: Player | None = None
    type_name: str | None = None
    #: Its flight, convoy, site or base.
    group: str | None = None
    # For aircraft only.
    flight_id: UUID | None = None
    task: str | None = None
    target: str | None = None
    squadron: str | None = None
    pilot: str | None = None
    #: For units of sites.
    site_id: UUID | None = None
    #: Both sides can see the front line.
    at_front_line: bool = False

    @property
    def is_known(self) -> bool:
        return self.side is not None


@dataclass(frozen=True)
class MissionRoster:
    #: The mission's start in seconds since midnight.
    start_clock: float
    entries: dict[int, RosterEntry]

    @staticmethod
    def of(unit_map: UnitMap, start: datetime) -> MissionRoster:
        return MissionRoster(
            start.hour * 3600 + start.minute * 60 + start.second,
            {
                unit_id: _entry(unit_map, unit.name, unit.type_id)
                for unit_id, unit in unit_map.mission_units.items()
            },
        )

    def find(self, party: Party) -> RosterEntry | None:
        if party.unit_id is None:
            return None
        entry = self.entries.get(party.unit_id)
        if entry is None or (party.type_id and party.type_id != entry.type_id):
            return None
        return entry

    def reason_against(self, log: DebriefLog, mission_written_at: float) -> str | None:
        """Why a log is about another mission, or None if it is about this one.

        A server can still run an earlier mission, which even has the same file name, and
        write its log long after the new mission was made.
        """
        mark = log.mission_file_mark
        if mark is not None and mark < mission_written_at - FILE_TIME_TOLERANCE_SECONDS:
            return "its mission file is older"
        if log.start_clock is not None:
            apart = abs(log.start_clock - self.start_clock) % SECONDS_PER_DAY
            if min(apart, SECONDS_PER_DAY - apart) > CLOCK_TOLERANCE_SECONDS:
                return "its mission starts at another time"
        types: dict[int, str] = {}
        for party in _parties(log):
            if party.unit_id in self.entries and party.type_id:
                types[party.unit_id] = party.type_id
        matching = sum(t == self.entries[i].type_id for i, t in types.items())
        if not types:
            return "none of this mission's units did anything"
        if matching < REQUIRED_MATCHES * len(types):
            return "its units are others"
        return None


def _parties(log: DebriefLog) -> list[Party]:
    deeds = (*log.shots, *log.bursts, *log.hits, *log.kills)
    found = [p for deed in deeds for p in (deed.actor, deed.target) if p is not None]
    return found + [incident.who for incident in log.incidents]


def _aircraft(unit: FlyingUnit, name: str, type_id: str) -> RosterEntry:
    flight = unit.flight
    # Parked spares have a flight that nobody planned.
    planned = flight in flight.package.flights
    return RosterEntry(
        name,
        type_id,
        flight.squadron.player,
        flight.unit_type.display_name,
        group=(
            flight.custom_name or f"{flight.flight_type} {flight.package.target.name}"
            if planned
            else None
        ),
        flight_id=flight.id if planned else None,
        task=str(flight.flight_type) if planned else None,
        target=flight.package.target.name if planned else None,
        squadron=str(flight.squadron),
        pilot=None if unit.pilot is None else unit.pilot.name,
    )


def _entry(unit_map: UnitMap, name: str, type_id: str) -> RosterEntry:
    if (flying := unit_map.flight(name)) is not None:
        return _aircraft(flying, name, type_id)
    if (convoy := unit_map.convoy_unit(name)) is not None:
        return RosterEntry(
            name,
            type_id,
            convoy.convoy.player_owned,
            convoy.unit_type.display_name,
            convoy.convoy.name,
        )
    if (ship := unit_map.cargo_ship(name)) is not None:
        return RosterEntry(name, type_id, ship.player_owned, type_id, ship.name)
    fighting = unit_map.front_line_unit(name)
    ground = fighting or unit_map.motorpool_unit(name)
    if ground is not None:
        return RosterEntry(
            name,
            type_id,
            ground.origin.captured,
            ground.unit_type.display_name,
            f"Ground forces of {ground.origin.name}",
            at_front_line=fighting is not None,
        )
    if (theater := unit_map.theater_units(name)) is not None:
        unit = theater.theater_unit
        site = unit.ground_object
        return RosterEntry(
            name,
            type_id,
            site.control_point.captured,
            unit.type_name,
            site.name,
            site_id=site.id,
        )
    return RosterEntry(name, type_id)
