"""What happened in a mission, told with the campaign's pilots and flights."""

from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property

from .attacks import Attack, attacks_in
from .events import (
    DebriefLog,
    Deed,
    Hit,
    IncidentKind,
    Kill,
    Party,
    Shot,
    UnitClass,
)
from .roster import MissionRoster, RosterEntry

#: How something ends of which DCS doesn't name a killer.
FATAL = frozenset({IncidentKind.CRASH, IncidentKind.DEAD, IncidentKind.PILOT_DEAD})


@dataclass(frozen=True)
class Loss:
    """Something that was destroyed, by whom if anybody is known."""

    time: float
    victim: Party
    #: The kill that DCS reported, or otherwise the last hit before it.
    cause: Kill | Hit | None

    @property
    def is_confirmed(self) -> bool:
        """False if the last one to hit it only probably destroyed it."""
        return isinstance(self.cause, Kill)


@dataclass(frozen=True)
class ShotResult:
    shot: Shot
    hits: tuple[Hit, ...]
    kills: tuple[Kill, ...]


@dataclass(frozen=True)
class MissionRecord:
    """Stays valid after the campaign has moved on, and after DCS replaced its log."""

    log: DebriefLog
    roster: MissionRoster

    def who(self, party: Party | None) -> RosterEntry | None:
        """Null for strangers, such as units that a script made."""
        return None if party is None else self.roster.find(party)

    @cached_property
    def results(self) -> tuple[ShotResult, ...]:
        """What became of each shot, as far as DCS connects them."""
        hits: dict[int, list[Hit]] = {}
        for hit in self.log.hits:
            if hit.cause is not None:
                hits.setdefault(hit.cause, []).append(hit)
        kills: dict[int, list[Kill]] = {}
        for kill in self.log.kills:
            if kill.cause is not None:
                kills.setdefault(kill.cause, []).append(kill)

        def result(shot: Shot) -> ShotResult:
            own = hits.get(shot.event_id, []) if shot.event_id is not None else []
            return ShotResult(
                shot,
                tuple(own),
                tuple(
                    kill
                    for hit in own
                    if hit.event_id is not None
                    for kill in kills.get(hit.event_id, [])
                ),
            )

        return tuple(result(shot) for shot in self.log.shots)

    @cached_property
    def attacks(self) -> tuple[Attack, ...]:
        """Everything that was fired, together with what it hit."""
        return attacks_in(self.log)

    @cached_property
    def losses(self) -> tuple[Loss, ...]:
        """Each unit or building that was destroyed, once."""
        found: dict[int, Loss] = {}
        for kill in self.log.kills:
            victim = kill.target
            if (
                victim is not None
                and victim.object_id is not None
                and victim.unit_class is not UnitClass.WEAPON
            ):
                found.setdefault(victim.object_id, Loss(kill.time, victim, kill))
        last_hits: dict[int, list[Hit]] = {}
        for hit in self.log.hits:
            if hit.target is not None and hit.target.object_id is not None:
                last_hits.setdefault(hit.target.object_id, []).append(hit)
        for incident in self.log.incidents:
            victim = incident.who
            if (
                incident.kind not in FATAL
                or victim.object_id is None
                or victim.object_id in found
                # Pilots who ejected have no type.
                or not victim.type_id
                or victim.unit_class is UnitClass.WEAPON
                # Bombed airfields die again and again, but are never gone.
                or (victim.unit_class is UnitClass.STRUCTURE and victim.unit_id is None)
            ):
                continue
            before = [
                h
                for h in last_hits.get(victim.object_id, [])
                if h.time <= incident.time
            ]
            found[victim.object_id] = Loss(
                incident.time, victim, before[-1] if before else None
            )
        return tuple(sorted(found.values(), key=lambda loss: loss.time))

    def __str__(self) -> str:
        log = self.log
        deeds: list[Deed] = [*log.shots, *log.hits, *log.kills]
        tied = sum(self.who(deed.actor) is not None for deed in deeds)
        return (
            f"{len(log.shots)} shots, {len(log.hits)} hits, {len(log.kills)} kills and "
            f"{len(self.losses)} losses in {log.duration / 60:.0f} minutes. "
            f"{tied} of {len(deeds)} shots, hits and kills are by units of the mission."
        )
