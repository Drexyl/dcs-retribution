"""Puts shots and gunfire together with what they hit."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from .events import Deed, GunBurst, Hit, Kill, Party, UnitClass

if TYPE_CHECKING:
    from .events import DebriefLog

#: What is fought like an aircraft. Ships and launchers also shoot at missiles.
FLYING = frozenset({UnitClass.AIR, UnitClass.WEAPON})

#: How long after a gun began to fire its rounds can still hit, if nobody knows when it
#: stopped.
BURST_SECONDS = 60.0

#: How long a bomb or rocket may take to hit.
FLIGHT_SECONDS = 300.0

#: One bomb can report several hits on the same target at practically the same time.
SPLASH_SECONDS = 0.05


@dataclass(frozen=True)
class Struck:
    """What one attack did to one target."""

    time: float
    target: Party
    hits: int
    destroyed: bool


@dataclass(frozen=True)
class Attack:
    """A weapon that was fired, or gunfire, and what came of it."""

    time: float
    actor: Party | None
    weapon: str | None
    #: What it was aimed at, if that is known.
    target: Party | None
    #: Against aircraft or missiles, and not against something on the ground.
    at_air: bool
    #: Weapons that were launched. None if DCS only reported hits.
    shots: int
    #: Cannon and machine gun rounds.
    rounds: int
    struck: tuple[Struck, ...]


def _key(party: Party | None) -> object:
    if party is None:
        return None
    return party.object_id or (party.unit_id, party.type_id)


class _Draft:
    def __init__(self, deed: Deed, shots: int, rounds: int, is_gun: bool) -> None:
        self.deed = deed
        self.shots = shots
        self.rounds = rounds
        self.is_gun = is_gun
        self.struck: dict[object, Struck] = {}

    def strike(self, deed: Hit | Kill, hits: int, destroyed: bool) -> None:
        if deed.target is None:
            return
        key = _key(deed.target)
        known = self.struck.get(key)
        if known is None:
            self.struck[key] = Struck(deed.time, deed.target, hits, destroyed)
        else:
            self.struck[key] = Struck(
                min(known.time, deed.time),
                known.target,
                known.hits + hits,
                known.destroyed or destroyed,
            )

    def finish(self, aimed_at_air: bool | None) -> Attack:
        deed = self.deed
        if self.is_gun or aimed_at_air is None:
            aimed = [s.target for s in self.struck.values()]
            if deed.target is not None:
                aimed.insert(0, deed.target)
            aimed_at_air = bool(aimed) and aimed[0].unit_class in FLYING
        return Attack(
            deed.time,
            deed.actor,
            deed.weapon,
            deed.target,
            aimed_at_air,
            self.shots,
            self.rounds,
            tuple(sorted(self.struck.values(), key=lambda s: s.time)),
        )


def _purposes(drafts: Iterable[_Draft]) -> dict[str, bool]:
    """Whether each weapon is for use against aircraft.

    What it was aimed at decides, so that a bomb which hits a parked aircraft isn't taken
    for an air to air missile. Bombs often have no target that DCS knows of.
    """
    aimed: dict[str, Counter[bool]] = {}
    struck: dict[str, Counter[bool]] = {}
    for draft in drafts:
        weapon = draft.deed.weapon
        if weapon is None or draft.is_gun or not draft.shots:
            continue
        if draft.deed.target is not None:
            at_air = draft.deed.target.unit_class in FLYING
            aimed.setdefault(weapon, Counter())[at_air] += 1
        for s in draft.struck.values():
            struck.setdefault(weapon, Counter())[s.target.unit_class in FLYING] += 1
    found = {weapon: votes[False] == 0 for weapon, votes in struck.items()}
    found.update((w, votes[True] > votes[False]) for w, votes in aimed.items())
    return found


def attacks_in(log: DebriefLog) -> tuple[Attack, ...]:
    """In the order in which they began. Each hit and kill is in exactly one."""
    drafts: list[_Draft] = []
    by_shot: dict[int, _Draft] = {}
    fired: dict[object, list[_Draft]] = {}
    for shot in log.shots:
        draft = _Draft(shot, 1, 0, False)
        drafts.append(draft)
        if shot.actor is not None and shot.weapon is not None:
            fired.setdefault((_key(shot.actor), shot.weapon), []).append(draft)
        if shot.event_id is not None:
            by_shot[shot.event_id] = draft
    bursts: dict[object, list[tuple[GunBurst, _Draft]]] = {}
    for burst in log.bursts:
        draft = _Draft(burst, 0, burst.rounds, True)
        drafts.append(draft)
        if burst.actor is not None:
            bursts.setdefault(_key(burst.actor), []).append((burst, draft))

    strays: dict[object, _Draft] = {}

    def shot_before(deed: Hit | Kill) -> _Draft | None:
        """The likely shot, if DCS doesn't say which one it was."""
        recent = [
            draft
            for draft in fired.get((_key(deed.actor), deed.weapon), [])
            if 0 <= deed.time - draft.deed.time <= FLIGHT_SECONDS
        ]
        target = _key(deed.target)
        for draft in recent:
            known = draft.struck.get(target)
            # Later hits are of the next one of a salvo.
            if known is not None and (
                isinstance(deed, Kill) or deed.time - known.time <= SPLASH_SECONDS
            ):
                return draft
        # The first of a salvo lands first.
        return next((d for d in recent if not d.struck), recent[-1] if recent else None)

    def origin(deed: Hit | Kill) -> _Draft:
        """The shot or gunfire that a hit came from, or a new attack."""
        if deed.actor is not None:
            if (shot := shot_before(deed)) is not None:
                return shot
            # DCS names the gun when it fires and the ammunition when it hits.
            for burst, draft in reversed(bursts.get(_key(deed.actor), [])):
                if burst.time <= deed.time:
                    if deed.time - burst.time <= BURST_SECONDS:
                        return draft
                    break
        key = (_key(deed.actor), deed.weapon, _key(deed.target))
        stray = strays.get(key)
        if stray is None or deed.time - stray.deed.time > BURST_SECONDS:
            stray = strays[key] = _Draft(
                Deed(deed.event_id, deed.time, deed.actor, deed.weapon, deed.target),
                0,
                0,
                False,
            )
            drafts.append(stray)
        return stray

    by_hit: dict[int, _Draft] = {}
    for hit in log.hits:
        found = by_shot.get(hit.cause) if hit.cause is not None else None
        draft = found or origin(hit)
        draft.strike(hit, 1, False)
        if hit.event_id is not None:
            by_hit[hit.event_id] = draft
    for kill in log.kills:
        found = by_hit.get(kill.cause) if kill.cause is not None else None
        (found or origin(kill)).strike(kill, 0, True)

    purposes = _purposes(drafts)
    attacks = [d.finish(purposes.get(d.deed.weapon or "")) for d in drafts]
    return tuple(sorted(attacks, key=lambda a: a.time))
