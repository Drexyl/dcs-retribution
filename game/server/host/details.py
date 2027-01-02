"""The mission as DCS's own log tells it, as far as a viewer may know.

With fog of war, a side is told

- everything that its own units did, and what became of them,
- which enemy aircraft and front line units were lost, which everybody can see,
- who hit it. Only aircraft are recognized by everyone. Anything on the ground has to be
  identified by the side's intelligence, as on the map.

An enemy's shots that missed, its take-offs and its other losses are left out, and so are
the names of its pilots, flights and sites.
"""

from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel

from game import Game
from game.debrieflog import Attack, IncidentKind, MissionRecord, Party, UnitClass
from game.debrieflog.record import Loss
from game.intel.knowledge import fog_is_on, knowledge_of, sees_everything
from game.theater import Player
from game.viewer import Viewer

#: Deaths are told as losses. Engines and parking aren't worth telling.
INCIDENTS = {
    IncidentKind.TAKEOFF: "takeoff",
    IncidentKind.LANDING: "landing",
    IncidentKind.TRAP: "trap",
    IncidentKind.EJECTION: "ejection",
    IncidentKind.ABORT: "abort",
    IncidentKind.CAPTURE: "capture",
}


class PartyJs(BaseModel):
    """Somebody who fought. The others refer to it by its place in the list."""

    side: Player | None
    #: "air", "ground", "ship", "weapon", "structure" or "unknown".
    kind: str
    #: Null if the viewer's side doesn't know.
    type: str | None
    # Null for the enemy's units, and for what the campaign doesn't know.
    #: Its flight, convoy, site or base.
    group: str | None
    flight_id: UUID | None
    task: str | None
    squadron: str | None
    #: Of the campaign.
    pilot: str | None
    #: The name of the person who flew it.
    player: str | None

    class Config:
        title = "DebriefParty"


class StruckJs(BaseModel):
    time: float
    target: int
    hits: int
    destroyed: bool

    class Config:
        title = "DebriefStruck"


class AttackJs(BaseModel):
    #: Seconds since the mission started.
    time: float
    actor: int | None
    weapon: str | None
    target: int | None
    at_air: bool
    shots: int
    rounds: int
    struck: list[StruckJs]

    class Config:
        title = "DebriefAttack"


class DebriefLossJs(BaseModel):
    time: float
    victim: int
    killer: int | None
    weapon: str | None
    #: False if nothing is known to have hit it. The killer can be unknown anyway.
    was_hit: bool
    #: False if it was only hit before it was lost.
    confirmed: bool

    class Config:
        title = "DebriefLoss"


class IncidentJs(BaseModel):
    time: float
    kind: str
    who: int
    place: str | None
    comment: str | None

    class Config:
        title = "DebriefIncident"


class DetailedDebriefingJs(BaseModel):
    turn: int
    #: The side to call ours.
    side: Player
    #: False if fog of war hides some of it.
    complete: bool
    #: When the mission began, in seconds since midnight.
    start_clock: float
    duration: float
    parties: list[PartyJs]
    attacks: list[AttackJs]
    losses: list[DebriefLossJs]
    incidents: list[IncidentJs]

    class Config:
        title = "DetailedDebriefing"

    @staticmethod
    def for_viewer(
        record: MissionRecord, turn: int, game: Game | None, viewer: Viewer
    ) -> DetailedDebriefingJs:
        return _Teller(record, game, viewer).tell(turn)


class _Teller:
    def __init__(
        self, record: MissionRecord, game: Game | None, viewer: Viewer
    ) -> None:
        self.record = record
        self.game = game
        self.viewer = viewer
        # There is nothing left to hide once the campaign has ended.
        self.sees_all = game is None or viewer.intel_side is None or not fog_is_on(game)
        self.parties: list[PartyJs] = []
        self._indexes: dict[object, int] = {}

    def side_of(self, party: Party) -> Player | None:
        entry = self.record.who(party)
        return entry.side if entry is not None and entry.side else party.side

    def is_ours(self, party: Party | None) -> bool:
        return party is not None and self.side_of(party) is self.viewer.intel_side

    def _has_names(self, party: Party) -> bool:
        """Even without fog, nobody reads the enemy's orders during the campaign."""
        if self.game is None or self.is_ours(party):
            return True
        return self.sees_all and self.viewer.on_side(self.side_of(party))

    def _is_open(self, party: Party) -> bool:
        """True for what is in plain sight of everyone when it is lost."""
        if party.unit_class is UnitClass.AIR:
            return True
        entry = self.record.who(party)
        return entry is not None and entry.at_front_line

    def _is_recognized(self, party: Party) -> bool:
        if self.sees_all or self.is_ours(party) or self._is_open(party):
            return True
        entry, game, side = self.record.who(party), self.game, self.viewer.intel_side
        if entry is None or entry.site_id is None or game is None or side is None:
            return False
        site = game.db.tgos.objects.get(entry.site_id)
        if site is None:
            return False
        if sees_everything(game, side, site.control_point.captured):
            return True
        known = knowledge_of(game.coalition_for(side), site)
        return known is not None and known.is_identified

    def index_of(self, party: Party) -> int:
        """Only for what the viewer is told about, because it adds it to the answer."""
        key = party.object_id or (party.unit_id, party.type_id, party.player)
        index = self._indexes.get(key)
        if index is None:
            index = self._indexes[key] = len(self.parties)
            self.parties.append(self._describe(party))
        return index

    def _index_or_none(self, party: Party | None) -> int | None:
        return None if party is None else self.index_of(party)

    def _describe(self, party: Party) -> PartyJs:
        entry = self.record.who(party) if self._has_names(party) else None
        type_name: str | None = None
        if self._is_recognized(party):
            known = self.record.who(party)
            type_name = (known.type_name if known else None) or party.type_id or None
        return PartyJs(
            side=self.side_of(party),
            kind=party.unit_class.name.lower(),
            type=type_name,
            group=entry.group if entry else None,
            flight_id=entry.flight_id if entry else None,
            task=entry.task if entry else None,
            squadron=entry.squadron if entry else None,
            pilot=entry.pilot if entry else None,
            player=party.player if self._has_names(party) else None,
        )

    def _as_told(self, attack: Attack) -> Attack | None:
        if self.sees_all or self.is_ours(attack.actor):
            return attack
        # Only what it did to us, and not when, from where or how often it fired.
        struck = tuple(s for s in attack.struck if self.is_ours(s.target))
        if not struck:
            return None
        return Attack(
            struck[0].time,
            attack.actor,
            attack.weapon if self._knows_weapon_of(attack.actor) else None,
            None,
            attack.at_air,
            0,
            0,
            struck,
        )

    def _knows_weapon_of(self, actor: Party | None) -> bool:
        """A missile's name tells what launched it."""
        return actor is not None and self._is_recognized(actor)

    def _attack_js(self, attack: Attack) -> AttackJs:
        return AttackJs(
            time=attack.time,
            actor=self._index_or_none(attack.actor),
            weapon=attack.weapon,
            target=self._index_or_none(attack.target),
            at_air=attack.at_air,
            shots=attack.shots,
            rounds=attack.rounds,
            struck=[
                StruckJs(
                    time=s.time,
                    target=self.index_of(s.target),
                    hits=s.hits,
                    destroyed=s.destroyed,
                )
                for s in attack.struck
            ],
        )

    def _loss(self, loss: Loss) -> DebriefLossJs | None:
        cause = loss.cause
        killer = None if cause is None else cause.actor
        weapon = None if cause is None else cause.weapon
        if not (self.sees_all or self.is_ours(killer)):
            if self.is_ours(loss.victim):
                if not self._knows_weapon_of(killer):
                    weapon = None
            elif self._is_open(loss.victim) and not self._is_neutral(loss.victim):
                killer = weapon = cause = None
            else:
                return None
        return DebriefLossJs(
            time=loss.time,
            victim=self.index_of(loss.victim),
            killer=self._index_or_none(killer),
            weapon=weapon,
            was_hit=cause is not None,
            confirmed=loss.is_confirmed if cause is not None else False,
        )

    def _is_neutral(self, party: Party) -> bool:
        side = self.side_of(party)
        return side is None or side.is_neutral

    def _tell_incidents(self) -> list[IncidentJs]:
        told = []
        for incident in self.record.log.incidents:
            kind = INCIDENTS.get(incident.kind)
            # Everybody hears about captured bases.
            if kind is None or not (
                self.sees_all or kind == "capture" or self.is_ours(incident.who)
            ):
                continue
            told.append(
                IncidentJs(
                    time=incident.time,
                    kind=kind,
                    who=self.index_of(incident.who),
                    place=incident.place,
                    comment=incident.comment,
                )
            )
        return told

    def tell(self, turn: int) -> DetailedDebriefingJs:
        record = self.record
        told = [a for x in record.attacks if (a := self._as_told(x)) is not None]
        # Their own order would tell when the enemy fired what hit us.
        told.sort(key=lambda attack: attack.time)
        attacks = [self._attack_js(attack) for attack in told]
        losses = [l for x in record.losses if (l := self._loss(x)) is not None]
        incidents = self._tell_incidents()
        return DetailedDebriefingJs(
            turn=turn,
            side=Player.RED if self.viewer.side is Player.RED else Player.BLUE,
            complete=self.sees_all,
            start_clock=record.roster.start_clock,
            duration=record.log.duration,
            parties=self.parties,
            attacks=attacks,
            losses=losses,
            incidents=incidents,
        )
