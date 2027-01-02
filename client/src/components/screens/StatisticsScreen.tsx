import { TurnStrength, useGetStatisticsQuery } from "../../api/liberationApi";
import Dialog from "./Dialog";
import { KeyboardEvent, PointerEvent, useState } from "react";

const WIDTH = 520;
const HEIGHT = 200;
const LEFT = 48;
const RIGHT = 12;
const TOP = 12;
const BOTTOM = 26;

/** A round number that is at least this large. */
export function niceCeiling(value: number): number {
  if (value <= 4) {
    return 4;
  }
  const power = 10 ** Math.floor(Math.log10(value));
  const step = [1, 2, 4, 5, 10].find((s) => s * power >= value) ?? 10;
  return step * power;
}

interface Line {
  name: string;
  className: string;
  values: (number | null)[];
}

/** Two lines over turns, or whatever else `turns` counts. */
export function StrengthChart(props: {
  title: string;
  turns: number[];
  lines: Line[];
  by?: string;
  // Where to read them, for those who can't see the chart.
  numbers?: string;
  nameOf?: (turn: number) => string;
}) {
  const { turns, title, by = "turn", nameOf } = props;
  const numbers = props.numbers ?? "The table below has the numbers.";
  // Fog of war hides the enemy's line for the whole campaign.
  const lines = props.lines.filter((l) => l.values.some((v) => v !== null));
  const [at, setAt] = useState<number | null>(null);
  const top = niceCeiling(
    Math.max(0, ...lines.flatMap((l) => l.values.map((v) => v ?? 0))),
  );
  const x = (i: number) =>
    LEFT + (i * (WIDTH - LEFT - RIGHT)) / Math.max(1, turns.length - 1);
  const y = (value: number) =>
    HEIGHT - BOTTOM - (value / top) * (HEIGHT - TOP - BOTTOM);
  const every = Math.ceil(turns.length / 10);
  const point = (e: PointerEvent<SVGSVGElement>) => {
    const box = e.currentTarget.getBoundingClientRect();
    const inside = ((e.clientX - box.left) / box.width) * WIDTH - LEFT;
    const index = Math.round(
      (inside / (WIDTH - LEFT - RIGHT)) * (turns.length - 1),
    );
    setAt(Math.min(turns.length - 1, Math.max(0, index)));
  };
  const step = (e: KeyboardEvent) => {
    const move = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
    if (move) {
      e.preventDefault();
      setAt(Math.min(turns.length - 1, Math.max(0, (at ?? -move) + move)));
    }
  };
  return (
    <section className="strength-chart" aria-label={title}>
      <h2>{title}</h2>
      <div className="legend">
        {at !== null && (
          <strong>{nameOf ? nameOf(turns[at]) : `Turn ${turns[at]}`}</strong>
        )}
        {lines.map((line) => (
          <span key={line.name}>
            <span className={`key ${line.className}`} />
            {at !== null && <strong>{line.values[at] ?? "?"}</strong>}{" "}
            {line.name}
          </span>
        ))}
      </div>
      <svg
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        role="img"
        aria-label={`${title} by ${by}. ${numbers}`}
        tabIndex={0}
        onPointerMove={point}
        onPointerLeave={() => setAt(null)}
        onBlur={() => setAt(null)}
        onKeyDown={step}
      >
        {[0, 0.25, 0.5, 0.75, 1].map((part) => (
          <g key={part}>
            <line
              className="grid"
              x1={LEFT}
              x2={WIDTH - RIGHT}
              y1={y(top * part)}
              y2={y(top * part)}
            />
            <text x={LEFT - 8} y={y(top * part) + 4} textAnchor="end">
              {Math.round(top * part)}
            </text>
          </g>
        ))}
        {turns.map(
          (turn, i) =>
            i % every === 0 && (
              <text key={turn} x={x(i)} y={HEIGHT - 6} textAnchor="middle">
                {nameOf ? nameOf(turn) : turn}
              </text>
            ),
        )}
        {at !== null && (
          <line
            className="hair"
            x1={x(at)}
            x2={x(at)}
            y1={TOP}
            y2={HEIGHT - BOTTOM}
          />
        )}
        {lines.map((line) => (
          <g key={line.name} className={line.className}>
            <polyline
              points={line.values
                .map((v, i) => `${x(i)},${y(v ?? 0)}`)
                .join(" ")}
            />
            {(at ?? (turns.length === 1 ? 0 : null)) !== null && (
              <circle cx={x(at ?? 0)} cy={y(line.values[at ?? 0] ?? 0)} r={4} />
            )}
          </g>
        ))}
      </svg>
    </section>
  );
}

export default function StatisticsScreen(props: { onClose: () => void }) {
  const { data, isError } = useGetStatisticsQuery(undefined, {
    refetchOnMountOrArgChange: true,
  });
  const turns = data?.map((t) => t.turn) ?? [];
  const lines = (
    own: keyof TurnStrength,
    enemy: keyof TurnStrength,
  ): Line[] => [
    {
      name: "Our side",
      className: "own",
      values: data?.map((t) => t[own]) ?? [],
    },
    {
      name: "Enemy",
      className: "enemy",
      values: data?.map((t) => t[enemy]) ?? [],
    },
  ];
  return (
    <Dialog title="Statistics" label="Statistics" wide onClose={props.onClose}>
      {data === undefined || data.length === 0 ? (
        <p>
          {isError
            ? "The statistics can't be shown."
            : data
              ? "They start with the first turn."
              : "Loading..."}
        </p>
      ) : (
        <>
          <div className="charts">
            <StrengthChart
              title="Aircraft"
              turns={turns}
              lines={lines("aircraft", "enemy_aircraft")}
            />
            <StrengthChart
              title="Front line vehicles"
              turns={turns}
              lines={lines("vehicles", "enemy_vehicles")}
            />
          </div>
          {data[0].enemy_aircraft === null && (
            <p className="hint">We don&apos;t know how strong the enemy is.</p>
          )}
          <div className="table-scroll">
            <table className="grid-table">
              <thead>
                <tr>
                  <th className="number">Turn</th>
                  <th className="number">Our aircraft</th>
                  <th className="number">Enemy aircraft</th>
                  <th className="number">Our vehicles</th>
                  <th className="number">Enemy vehicles</th>
                </tr>
              </thead>
              <tbody>
                {data.map((t) => (
                  <tr key={t.turn}>
                    <td className="number">{t.turn}</td>
                    <td className="number">{t.aircraft}</td>
                    <td className="number">{t.enemy_aircraft ?? "?"}</td>
                    <td className="number">{t.vehicles}</td>
                    <td className="number">{t.enemy_vehicles ?? "?"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </Dialog>
  );
}
