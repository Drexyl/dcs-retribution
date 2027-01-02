import type {
  DebriefAttack,
  DebriefLoss,
  DebriefParty,
  DetailedDebriefing,
} from "../../api/liberationApi";

const UNKNOWN: Record<string, string> = {
  air: "Unknown aircraft",
  ground: "Unknown vehicle",
  ship: "Unknown ship",
  weapon: "Missile or bomb",
  structure: "Unknown building",
};

export const typeOf = (party: DebriefParty) =>
  party.type ?? UNKNOWN[party.kind] ?? "Unknown unit";

/** "Jane (Lt. Smith)", for the person and the campaign's pilot. */
export const crewOf = ({ player, pilot }: DebriefParty) =>
  player && pilot && player !== pilot
    ? `${player} (${pilot})`
    : (player ?? pilot);

/** "Lt. Smith, F-16CM" or "SA-11 launcher". */
export function nameOf(party: DebriefParty): string {
  const crew = crewOf(party);
  return crew ? `${crew}, ${typeOf(party)}` : typeOf(party);
}

export type SideChoice = "both" | "ours" | "enemy";

export const isOurs = (data: DetailedDebriefing, party: number | null) =>
  party !== null && data.parties[party].side === data.side;

const isEnemy = (data: DetailedDebriefing, party: number | null) => {
  const side = party === null ? null : data.parties[party].side;
  return side !== null && side !== data.side && side !== "Neutral";
};

export const isOn = (
  data: DetailedDebriefing,
  party: number | null,
  choice: SideChoice,
) =>
  choice === "both" ||
  (choice === "ours" ? isOurs(data, party) : isEnemy(data, party));

export interface Tally {
  shots: number;
  // Shots that hit something, which one bomb can do several times.
  shotsThatHit: number;
  rounds: number;
  hits: number;
  kills: number;
  // Missiles and bombs that were shot down.
  intercepted: number;
  friendlyKills: number;
}

export const isFriendlyFire = (
  data: DetailedDebriefing,
  actor: number | null,
  target: number,
) => {
  const side = actor === null ? null : data.parties[actor].side;
  return (
    side !== null &&
    side !== "Neutral" &&
    side === data.parties[target].side &&
    actor !== target
  );
};

export function tally(
  data: DetailedDebriefing,
  attacks: DebriefAttack[],
): Tally {
  const sum: Tally = {
    shots: 0,
    shotsThatHit: 0,
    rounds: 0,
    hits: 0,
    kills: 0,
    intercepted: 0,
    friendlyKills: 0,
  };
  for (const attack of attacks) {
    sum.shots += attack.shots;
    sum.rounds += attack.rounds;
    if (attack.shots > 0 && attack.struck.length > 0) {
      sum.shotsThatHit++;
    }
    for (const struck of attack.struck) {
      sum.hits += struck.hits;
      // Blowing oneself up is nobody's success.
      if (!struck.destroyed || struck.target === attack.actor) {
        continue;
      }
      if (data.parties[struck.target].kind === "weapon") {
        sum.intercepted++;
      } else if (isFriendlyFire(data, attack.actor, struck.target)) {
        sum.friendlyKills++;
      } else {
        sum.kills++;
      }
    }
  }
  return sum;
}

/** Null if nothing was launched, as with guns. */
export const hitRate = (t: Tally) =>
  t.shots === 0 ? null : t.shotsThatHit / t.shots;

export function groupBy<T, K>(items: T[], key: (item: T) => K): Map<K, T[]> {
  const groups = new Map<K, T[]>();
  for (const item of items) {
    const k = key(item);
    const group = groups.get(k);
    if (group) {
      group.push(item);
    } else {
      groups.set(k, [item]);
    }
  }
  return groups;
}

/** "4 × MiG-29S, MiG-31", the most frequent first. */
export function countWords(words: string[]): string {
  return [...groupBy(words, (w) => w)]
    .sort(([a, x], [b, y]) => y.length - x.length || a.localeCompare(b))
    .map(([word, { length }]) => (length > 1 ? `${length} × ${word}` : word))
    .join(", ");
}

export interface ChartPoints {
  // Seconds.
  times: number[];
  ours: number[];
  enemy: number[];
}

/** How many each side had lost by then, at regular times. */
export function lossesOverTime(
  data: DetailedDebriefing,
  steps = 60,
): ChartPoints {
  const end = Math.max(1, data.duration);
  const times = Array.from({ length: steps + 1 }, (_, i) => (end * i) / steps);
  const count = (choice: SideChoice) => {
    const lost = data.losses.filter((l) => isOn(data, l.victim, choice));
    return times.map((t) => lost.filter((l) => l.time <= t).length);
  };
  return { times, ours: count("ours"), enemy: count("enemy") };
}

export type EntryKind = "shot" | "hit" | "loss" | "other";

export interface Entry {
  time: number;
  kind: EntryKind;
  who: number | null;
  // The side filter also finds those who were hit.
  target: number | null;
  text: string;
}

const INCIDENTS: Record<string, string> = {
  takeoff: "took off",
  landing: "landed",
  trap: "was graded by the LSO",
  ejection: "ejected",
  abort: "gave up the mission",
  capture: "captured the base",
};

const FROM: Record<string, string> = {
  takeoff: "from",
  landing: "at",
};

/** "destroyed by Lt. Smith, F-16CM with AIM-120C" */
export function causeOf(data: DetailedDebriefing, loss: DebriefLoss): string {
  if (!loss.was_hit) {
    return "lost";
  }
  const who =
    loss.killer === null
      ? "somebody unknown"
      : nameOf(data.parties[loss.killer]);
  const friendly =
    loss.killer !== null && isFriendlyFire(data, loss.killer, loss.victim);
  return [
    loss.confirmed ? "destroyed" : "probably destroyed",
    `by ${friendly ? "friendly " : ""}${who}`,
    loss.weapon && `with ${loss.weapon}`,
  ]
    .filter(Boolean)
    .join(" ");
}

/** What was fired: "AIM-120C", or "M-61, 120 rounds". */
export const weaponOf = (attack: DebriefAttack) =>
  (attack.weapon ?? "unknown weapon") +
  (attack.rounds > 0 ? `, ${attack.rounds} rounds` : "");

export function timeline(data: DetailedDebriefing): Entry[] {
  const name = (party: number | null) =>
    party === null ? "Somebody" : nameOf(data.parties[party]);
  const entries: Entry[] = [];
  for (const attack of data.attacks) {
    const { actor, target } = attack;
    // Hits that don't belong to a shot only have hits to tell about.
    if (attack.shots > 0 || attack.rounds > 0 || attack.struck.length === 0) {
      entries.push({
        time: attack.time,
        kind: "shot",
        who: actor,
        target,
        text:
          `${name(actor)} fired ${weaponOf(attack)}` +
          (target === null ? "" : ` at ${name(target)}`),
      });
    }
    for (const struck of attack.struck) {
      const isIntercepted =
        struck.destroyed && data.parties[struck.target].kind === "weapon";
      if (struck.hits > 0 || isIntercepted) {
        entries.push({
          time: struck.time,
          kind: "hit",
          who: actor,
          target: struck.target,
          text:
            `${name(actor)} ${isIntercepted ? "shot down" : "hit"} ` +
            name(struck.target) +
            (attack.weapon ? ` with ${attack.weapon}` : "") +
            (struck.hits > 1 ? `, ${struck.hits} times` : ""),
        });
      }
    }
  }
  for (const loss of data.losses) {
    entries.push({
      time: loss.time,
      kind: "loss",
      who: loss.killer,
      target: loss.victim,
      text: `${name(loss.victim)} was ${causeOf(data, loss)}`,
    });
  }
  for (const { time, kind, who, place, comment } of data.incidents) {
    const what = kind === "capture" && place ? "captured" : INCIDENTS[kind];
    entries.push({
      time,
      kind: "other",
      who,
      target: null,
      text:
        `${name(who)} ${what ?? kind}` +
        (place ? ` ${FROM[kind] ? `${FROM[kind]} ` : ""}${place}` : "") +
        (comment ? `: ${comment}` : ""),
    });
  }
  // Sorting keeps the order of what happened at the same time.
  return entries.sort((a, b) => a.time - b.time);
}

/** How a flight ended for one aircraft. Null if the log doesn't tell. */
export function outcomeOf(
  data: DetailedDebriefing,
  party: number,
): { time: number; text: string; isLoss: boolean } | null {
  const own = data.incidents.filter((i) => i.who === party);
  const loss = data.losses.find((l) => l.victim === party);
  if (loss) {
    const ejected = own.some((i) => i.kind === "ejection");
    return {
      time: loss.time,
      text:
        causeOf(data, loss).replace(/^./, (c) => c.toUpperCase()) +
        (ejected ? ", pilot ejected" : ""),
      isLoss: true,
    };
  }
  const last = own
    .filter((i) => ["takeoff", "landing", "ejection"].includes(i.kind))
    .at(-1);
  if (!last) {
    return null;
  }
  const text = {
    takeoff: "Still in the air at the end",
    landing: last.place ? `Landed at ${last.place}` : "Landed",
    ejection: "Pilot ejected",
  }[last.kind];
  return { time: last.time, text: text ?? "", isLoss: false };
}
