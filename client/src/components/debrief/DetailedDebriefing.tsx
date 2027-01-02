import {
  DebriefAttack,
  DebriefLoss,
  DetailedDebriefing,
  useGetDetailedDebriefingQuery,
} from "../../api/liberationApi";
import { clockTime, duration } from "../live/words";
import Dialog from "../screens/Dialog";
import { StrengthChart } from "../screens/StatisticsScreen";
import { Tabs } from "../screens/fields";
import "./debrief.css";
import {
  EntryKind,
  SideChoice,
  Tally,
  causeOf,
  countWords,
  crewOf,
  groupBy,
  hitRate,
  isFriendlyFire,
  isOn,
  isOurs,
  lossesOverTime,
  nameOf,
  outcomeOf,
  tally,
  timeline,
  typeOf,
  weaponOf,
} from "./figures";
import { Fragment, ReactNode, useMemo, useState } from "react";

type Data = { data: DetailedDebriefing };

// Long missions have thousands.
const ROWS = 200;

const percent = (share: number) => `${Math.round(share * 100)}%`;

function Who({ data, party }: Data & { party: number | null }) {
  if (party === null) {
    return <span className="who">Unknown</span>;
  }
  const who = data.parties[party];
  const side = isOn(data, party, "ours")
    ? "ours"
    : isOn(data, party, "enemy")
      ? "enemy"
      : "";
  const more = [who.group, who.squadron].filter(Boolean).join(", ");
  return (
    <span
      className={`who ${side}`}
      title={`${who.side ?? "Unknown side"}${more && `: ${more}`}`}
    >
      {nameOf(who)}
    </span>
  );
}

function SideSelect(props: {
  value: SideChoice;
  onChange: (side: SideChoice) => void;
}) {
  return (
    <label>
      Side
      <select
        value={props.value}
        onChange={(e) => props.onChange(e.target.value as SideChoice)}
      >
        <option value="both">Both sides</option>
        <option value="ours">Our side</option>
        <option value="enemy">Enemy</option>
      </select>
    </label>
  );
}

function Tiles(props: { label: string; tiles: [string, ReactNode][] }) {
  return (
    <dl className="tiles" aria-label={props.label}>
      {props.tiles.map(([name, value]) => (
        <div className="tile" key={name}>
          <dt>{name}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  );
}

function Table(props: {
  label: string;
  // Names that start with # are of columns with numbers.
  columns: string[];
  empty: string;
  rows: ReactNode[];
}) {
  const [shown, setShown] = useState(ROWS);
  if (props.rows.length === 0) {
    return <p className="hint">{props.empty}</p>;
  }
  return (
    <>
      <div className="table-scroll">
        <table className="grid-table" aria-label={props.label}>
          <thead>
            <tr>
              {props.columns.map((name) => (
                <th
                  key={name}
                  className={name.startsWith("#") ? "number" : undefined}
                >
                  {name.replace("#", "")}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>{props.rows.slice(0, shown)}</tbody>
        </table>
      </div>
      {props.rows.length > shown && (
        <button className="more" onClick={() => setShown(shown + ROWS)}>
          Show more ({props.rows.length - shown} left)
        </button>
      )}
    </>
  );
}

function HitRate({ tally: t }: { tally: Tally }) {
  const rate = hitRate(t);
  if (rate === null) {
    return <>-</>;
  }
  return (
    <>
      <span className="meter" aria-hidden="true">
        <span style={{ width: percent(rate) }} />
      </span>
      {percent(rate)}
    </>
  );
}

const firedBy = (data: DetailedDebriefing, side: SideChoice) =>
  data.attacks.filter((a) => isOn(data, a.actor, side));

const KINDS: [string, string][] = [
  ["Aircraft lost", "air"],
  ["Ground units lost", "ground"],
  ["Ships lost", "ship"],
  ["Buildings lost", "structure"],
];

function Overview({ data }: Data) {
  const ours = tally(data, firedBy(data, "ours"));
  const enemy = tally(data, firedBy(data, "enemy"));
  const chart = useMemo(() => lossesOverTime(data), [data]);
  const lost = (side: SideChoice, kind: string) =>
    data.losses.filter(
      (l) => isOn(data, l.victim, side) && data.parties[l.victim].kind === kind,
    ).length;
  // What nobody saw isn't the same as nothing.
  const enemyOnly = (value: ReactNode) => (data.complete ? value : "?");
  const atLeast = (n: number, kind: string) =>
    data.complete || kind === "air" ? n : `${n}+`;
  const rate = (t: Tally) => {
    const share = hitRate(t);
    return share === null ? "-" : percent(share);
  };
  const best = [
    ...groupBy(
      firedBy(data, "ours").filter(
        (a) => a.actor !== null && data.parties[a.actor].kind === "air",
      ),
      (a) => a.actor as number,
    ),
  ]
    .map(([party, attacks]) => ({ party, ...tally(data, attacks) }))
    .filter((p) => p.kills > 0)
    .sort((a, b) => b.kills - a.kills)
    .slice(0, 8);
  const rows: [string, ReactNode, ReactNode][] = [
    ["Weapons launched", ours.shots, enemyOnly(enemy.shots)],
    ["Of these hit", rate(ours), enemyOnly(rate(enemy))],
    // DCS only counts those of players.
    ["Cannon rounds fired", ours.rounds || "-", enemyOnly(enemy.rounds || "-")],
    ["Destroyed by them", ours.kills, enemyOnly(enemy.kills)],
    ["Missiles shot down", ours.intercepted, enemyOnly(enemy.intercepted)],
    ["Friendly fire kills", ours.friendlyKills, enemyOnly(enemy.friendlyKills)],
    ...KINDS.map(([name, kind]): [string, ReactNode, ReactNode] => [
      name,
      lost("ours", kind),
      atLeast(lost("enemy", kind), kind),
    ]),
  ];
  return (
    <>
      <Tiles
        label="Mission"
        tiles={[
          ["Length", duration(data.duration)],
          ["Began at", clockTime(data.start_clock)],
          ["We launched", ours.shots],
          ["We destroyed", ours.kills],
          ["We lost", data.losses.filter((l) => isOurs(data, l.victim)).length],
        ]}
      />
      <div className="halves">
        <section>
          <h2>Both sides</h2>
          <table className="grid-table" aria-label="Both sides">
            <thead>
              <tr>
                <th />
                <th className="number">Our side</th>
                <th className="number">Enemy</th>
              </tr>
            </thead>
            <tbody>
              {rows.map(([name, a, b]) => (
                <tr key={name}>
                  <td>{name}</td>
                  <td className="number">{a}</td>
                  <td className="number">{b}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
        <div>
          <StrengthChart
            title="Losses during the mission"
            turns={chart.times}
            lines={[
              { name: "Our side", className: "own", values: chart.ours },
              { name: "Enemy", className: "enemy", values: chart.enemy },
            ]}
            by="time"
            numbers="The timeline lists each of them."
            nameOf={duration}
          />
          <h2>Our most successful crews</h2>
          <Table
            label="Most successful crews"
            columns={["Crew", "#Destroyed"]}
            empty="None of our aircraft destroyed anything."
            rows={best.map((p) => (
              <tr key={p.party}>
                <td>
                  <Who data={data} party={p.party} />
                </td>
                <td className="number">{p.kills}</td>
              </tr>
            ))}
          />
        </div>
      </div>
    </>
  );
}

function resultOf(data: DetailedDebriefing, attack: DebriefAttack): string {
  if (attack.struck.length === 0) {
    return attack.shots > 0 ? "No hit" : "No hits";
  }
  const destroyed = attack.struck.filter((s) => s.destroyed);
  const words = (struck: typeof destroyed) =>
    countWords(
      struck.map(
        (s) =>
          (isFriendlyFire(data, attack.actor, s.target) ? "friendly " : "") +
          nameOf(data.parties[s.target]),
      ),
    );
  const hit = attack.struck.filter((s) => !s.destroyed);
  return [
    destroyed.length > 0 && `Destroyed ${words(destroyed)}`,
    hit.length > 0 && `Hit ${words(hit)}`,
  ]
    .filter(Boolean)
    .join(". ");
}

/** What aircraft did, either to others or to something on the ground. */
function Combat({ data, atAir }: Data & { atAir: boolean }) {
  const [side, setSide] = useState<SideChoice>(data.complete ? "both" : "ours");
  const attacks = data.attacks.filter(
    (a) =>
      a.at_air === atAir &&
      a.actor !== null &&
      data.parties[a.actor].kind === "air" &&
      isOn(data, a.actor, side),
  );
  const all = tally(data, attacks);
  // The shots that missed us aren't known.
  const isPartial = !data.complete && side !== "ours";
  const rate = hitRate(all);
  const shooters = [...groupBy(attacks, (a) => a.actor as number)]
    .map(([party, own]) => ({ party, sum: tally(data, own) }))
    .sort((a, b) => b.sum.kills - a.sum.kills || b.sum.hits - a.sum.hits);
  return (
    <>
      <div className="row filters">
        <SideSelect value={side} onChange={setSide} />
      </div>
      <Tiles
        label="Totals"
        tiles={[
          ["Weapons launched", isPartial ? "?" : all.shots],
          ["Of these hit", rate === null || isPartial ? "-" : percent(rate)],
          ["Cannon rounds", isPartial ? "?" : all.rounds || "-"],
          ["Hits", all.hits],
          ["Destroyed", all.kills],
        ]}
      />
      {isPartial && (
        <p className="hint">
          Of the enemy&apos;s shots we only know those that hit us.
        </p>
      )}
      <h2>By crew</h2>
      <Table
        label="By crew"
        columns={[
          "Crew",
          "Mission",
          "Weapons",
          "#Launched",
          "Hit rate",
          "#Hits",
          "#Destroyed",
        ]}
        empty="Nobody fired at anything."
        rows={shooters.map(({ party, sum }) => (
          <tr key={party}>
            <td>
              <Who data={data} party={party} />
            </td>
            <td>{data.parties[party].task}</td>
            <td>
              {[
                ...new Set(
                  attacks
                    .filter((a) => a.actor === party && a.weapon)
                    .map((a) => a.weapon),
                ),
              ].join(", ")}
            </td>
            <td className="number">
              {!data.complete && !isOurs(data, party) ? "?" : sum.shots}
            </td>
            <td>
              <HitRate tally={sum} />
            </td>
            <td className="number">{sum.hits}</td>
            <td className="number">{sum.kills}</td>
          </tr>
        ))}
      />
      <h2>Each attack</h2>
      <Table
        key={side}
        label="Each attack"
        columns={["Time", "Crew", "Weapon", "Aimed at", "Result"]}
        empty="There were none."
        rows={attacks.map((attack, i) => (
          <tr key={i}>
            <td className="time">{duration(attack.time)}</td>
            <td>
              <Who data={data} party={attack.actor} />
            </td>
            <td>{weaponOf(attack)}</td>
            <td>
              {attack.target !== null && (
                <Who data={data} party={attack.target} />
              )}
            </td>
            <td>{resultOf(data, attack)}</td>
          </tr>
        ))}
      />
    </>
  );
}

function Pilots({ data }: Data) {
  const [side, setSide] = useState<SideChoice>("ours");
  const [wanted, setWanted] = useState("");
  const flights = useMemo(() => {
    const crews = data.parties
      .map((who, party) => ({ who, party }))
      .filter(({ who }) => who.kind === "air" && who.type !== null)
      .map((crew) => {
        const own = data.attacks.filter((a) => a.actor === crew.party);
        return {
          ...crew,
          air: tally(
            data,
            own.filter((a) => a.at_air),
          ),
          ground: tally(
            data,
            own.filter((a) => !a.at_air),
          ),
          outcome: outcomeOf(data, crew.party),
        };
      });
    return [
      ...groupBy(
        crews,
        ({ who }) => who.flight_id ?? `${who.side} ${who.group ?? typeOf(who)}`,
      ),
    ];
  }, [data]);
  const text = wanted.trim().toLowerCase();
  const shown = flights.filter(
    ([, crews]) =>
      isOn(data, crews[0].party, side) &&
      (!text ||
        crews.some(({ who }) =>
          [nameOf(who), who.group, who.squadron, who.task]
            .join(" ")
            .toLowerCase()
            .includes(text),
        )),
  );
  return (
    <>
      <div className="row filters">
        <SideSelect value={side} onChange={setSide} />
        <input
          type="search"
          placeholder="Pilot, flight or squadron"
          aria-label="Find a pilot, flight or squadron"
          value={wanted}
          onChange={(e) => setWanted(e.target.value)}
        />
      </div>
      <Table
        key={side + text}
        label="Pilots and flights"
        columns={[
          "Crew",
          "Aircraft",
          "#Launched",
          "#Hits",
          "#Aircraft destroyed",
          "#Other targets destroyed",
          "How it ended",
        ]}
        empty="Nobody was found."
        rows={shown.map(([key, crews]) => {
          const { who } = crews[0];
          return (
            <Fragment key={key}>
              <tr>
                <th colSpan={7} scope="rowgroup">
                  {who.group ?? `${who.side ?? "Unknown"} ${typeOf(who)}`}
                  {who.squadron && `, ${who.squadron}`}
                </th>
              </tr>
              {crews.map(({ who, party, air, ground, outcome }) => (
                <tr key={party}>
                  <td>{crewOf(who) ?? "-"}</td>
                  <td>{typeOf(who)}</td>
                  <td className="number">
                    {!data.complete && !isOurs(data, party)
                      ? "?"
                      : air.shots + ground.shots}
                  </td>
                  <td className="number">{air.hits + ground.hits}</td>
                  <td className="number">{air.kills}</td>
                  <td className="number">{ground.kills}</td>
                  <td>
                    {outcome && (
                      <span className={outcome.isLoss ? "warn" : undefined}>
                        {outcome.text}{" "}
                        <span className="muted time">
                          {duration(outcome.time)}
                        </span>
                      </span>
                    )}
                  </td>
                </tr>
              ))}
            </Fragment>
          );
        })}
      />
    </>
  );
}

function Weapons({ data }: Data) {
  const [side, setSide] = useState<SideChoice>("ours");
  const weapons = [
    ...groupBy(
      firedBy(data, side),
      (a) =>
        a.weapon ??
        // The enemy's weapons can also be unknown to us.
        (data.complete || isOurs(data, a.actor)
          ? "Not named by DCS"
          : "Unknown weapon"),
    ),
  ]
    .map(([name, attacks]) => ({
      name,
      attacks,
      sum: tally(data, attacks),
    }))
    .sort(
      (a, b) =>
        b.sum.kills - a.sum.kills ||
        b.sum.shots - a.sum.shots ||
        a.name.localeCompare(b.name),
    );
  return (
    <>
      <div className="row filters">
        <SideSelect value={side} onChange={setSide} />
      </div>
      {!data.complete && side !== "ours" && (
        <p className="hint">
          Of the enemy&apos;s shots we only know those that hit us.
        </p>
      )}
      <Table
        key={side}
        label="Weapons"
        columns={[
          "Weapon",
          "Fired by",
          "#Launched",
          "#Rounds",
          "Hit rate",
          "#Hits",
          "#Destroyed",
          "#Missiles shot down",
        ]}
        empty="Nothing was fired."
        rows={weapons.map(({ name, attacks, sum }) => (
          <tr key={name}>
            <td>{name}</td>
            <td>
              {[
                ...new Set(
                  attacks.map((a) =>
                    a.actor === null
                      ? "Unknown"
                      : typeOf(data.parties[a.actor]),
                  ),
                ),
              ].join(", ")}
            </td>
            <td className="number">{sum.shots || "-"}</td>
            <td className="number">{sum.rounds || "-"}</td>
            <td>
              <HitRate tally={sum} />
            </td>
            <td className="number">{sum.hits}</td>
            <td className="number">{sum.kills}</td>
            <td className="number">{sum.intercepted || "-"}</td>
          </tr>
        ))}
      />
    </>
  );
}

const ENTRY_KINDS: Record<EntryKind, string> = {
  shot: "Shots",
  hit: "Hits",
  loss: "Losses",
  other: "Flights and bases",
};

function Timeline({ data }: Data) {
  const [side, setSide] = useState<SideChoice>("both");
  const [hidden, setHidden] = useState<EntryKind[]>([]);
  const [wanted, setWanted] = useState("");
  const entries = useMemo(() => timeline(data), [data]);
  const text = wanted.trim().toLowerCase();
  const shown = entries.filter(
    (e) =>
      !hidden.includes(e.kind) &&
      (isOn(data, e.who, side) || isOn(data, e.target, side)) &&
      (!text || e.text.toLowerCase().includes(text)),
  );
  return (
    <>
      <div className="row filters">
        <SideSelect value={side} onChange={setSide} />
        {(Object.keys(ENTRY_KINDS) as EntryKind[]).map((kind) => (
          <label key={kind}>
            <input
              type="checkbox"
              checked={!hidden.includes(kind)}
              onChange={(e) =>
                setHidden(
                  e.target.checked
                    ? hidden.filter((k) => k !== kind)
                    : [...hidden, kind],
                )
              }
            />
            {ENTRY_KINDS[kind]}
          </label>
        ))}
        <input
          type="search"
          placeholder="Name, type or weapon"
          aria-label="Find a name, type or weapon"
          value={wanted}
          onChange={(e) => setWanted(e.target.value)}
        />
      </div>
      <Table
        key={`${side} ${hidden} ${text}`}
        label="Timeline"
        columns={["Time", "Clock", "What happened"]}
        empty="Nothing was found."
        rows={shown.map((entry, i) => (
          <tr key={i}>
            <td className="time">{duration(entry.time)}</td>
            <td className="time muted">
              {clockTime(data.start_clock + entry.time)}
            </td>
            <td className={entry.kind === "loss" ? "warn" : undefined}>
              {entry.text}
            </td>
          </tr>
        ))}
      />
    </>
  );
}

function Kills({ data }: Data) {
  const [side, setSide] = useState<SideChoice>("both");
  const [by, setBy] = useState<"type" | "unit">("type");
  const known = data.losses.filter((l) => l.killer !== null);
  const label = (party: number) =>
    by === "type" ? typeOf(data.parties[party]) : nameOf(data.parties[party]);
  const killers = [
    ...groupBy(
      known.filter((l) => isOn(data, l.killer, side)),
      (l) => {
        const party = l.killer as number;
        return by === "type"
          ? `${data.parties[party].side} ${label(party)}`
          : party;
      },
    ).values(),
  ].sort((a, b) => b.length - a.length);
  const victims = (losses: DebriefLoss[]) =>
    countWords(
      losses.map(
        (l) =>
          (isFriendlyFire(data, l.killer, l.victim) ? "friendly " : "") +
          (l.killer === l.victim ? "itself" : label(l.victim)) +
          (l.confirmed ? "" : " (probably)"),
      ),
    );
  const unexplained = data.losses.filter(
    (l) => l.killer === null && isOn(data, l.victim, side),
  );
  return (
    <>
      <div className="row filters">
        <SideSelect value={side} onChange={setSide} />
        <label>
          By
          <select
            value={by}
            onChange={(e) => setBy(e.target.value as typeof by)}
          >
            <option value="type">Type</option>
            <option value="unit">Pilot or unit</option>
          </select>
        </label>
      </div>
      <Table
        key={side + by}
        label="Who killed whom"
        columns={["Who", "With", "#Number", "Whom"]}
        empty="Nobody is known to have destroyed anything."
        rows={killers.map((losses, i) => {
          const party = losses[0].killer as number;
          const who = isOurs(data, party)
            ? "ours"
            : isOn(data, party, "enemy")
              ? "enemy"
              : "";
          return (
            <tr key={i}>
              <td>
                <span
                  className={`who ${who}`}
                  title={data.parties[party].side ?? undefined}
                >
                  {label(party)}
                </span>
              </td>
              <td>
                {[...new Set(losses.map((l) => l.weapon).filter(Boolean))].join(
                  ", ",
                )}
              </td>
              <td className="number">{losses.length}</td>
              <td>{victims(losses)}</td>
            </tr>
          );
        })}
      />
      <h2>Cause unknown</h2>
      <Table
        key={`other ${side}`}
        label="Lost without a known cause"
        columns={["Time", "Lost", "How"]}
        empty="There were no such losses."
        rows={unexplained.map((loss, i) => (
          <tr key={i}>
            <td className="time">{duration(loss.time)}</td>
            <td>
              <Who data={data} party={loss.victim} />
            </td>
            <td>
              {loss.was_hit
                ? causeOf(data, loss)
                : "Nobody is known to have hit it"}
            </td>
          </tr>
        ))}
      />
    </>
  );
}

const TABS = {
  overview: "Overview",
  air: "Air to Air",
  ground: "Air to Ground",
  pilots: "Pilots and Flights",
  weapons: "Weapons",
  timeline: "Timeline",
  kills: "Who Killed Whom",
};

function Content({ data }: Data) {
  const [tab, setTab] = useState<keyof typeof TABS>("overview");
  return (
    <div className="debrief">
      <Tabs tabs={TABS} current={tab} onChange={setTab} />
      {!data.complete && (
        <p className="hint">
          Only what our side did, saw or suffered is listed.
        </p>
      )}
      {tab === "overview" && <Overview data={data} />}
      {tab === "air" && <Combat key="air" data={data} atAir />}
      {tab === "ground" && <Combat key="ground" data={data} atAir={false} />}
      {tab === "pilots" && <Pilots data={data} />}
      {tab === "weapons" && <Weapons data={data} />}
      {tab === "timeline" && <Timeline data={data} />}
      {tab === "kills" && <Kills data={data} />}
    </div>
  );
}

/** What DCS's own log tells about the last mission. */
export default function DetailedDebriefingScreen(props: {
  onClose: () => void;
}) {
  const { data, isError } = useGetDetailedDebriefingQuery(undefined, {
    refetchOnMountOrArgChange: true,
  });
  return (
    <Dialog
      title={
        data ? `Detailed debrief of turn ${data.turn}` : "Detailed debrief"
      }
      label="Detailed debrief"
      full
      onClose={props.onClose}
    >
      {data ? (
        <Content data={data} />
      ) : (
        <p>
          {isError
            ? "The detailed debrief can't be shown."
            : data === null
              ? "DCS's own log of the last mission wasn't found."
              : "Loading..."}
        </p>
      )}
    </Dialog>
  );
}
