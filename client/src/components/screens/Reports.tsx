import { selectShownSide } from "../../api/campaignSlice";
import {
  BaseForces,
  Player,
  useGetSideReportQuery,
} from "../../api/liberationApi";
import { useAppSelector } from "../../app/hooks";
import { income, money } from "../shell/format";
import { useState } from "react";
import { Tabs } from "./fields";

interface ReportProps {
  side: Player;
  asEnemy?: boolean;
}

function Finances(props: ReportProps) {
  const { currentData: report, isError } = useGetSideReportQuery(props);
  if (!report) {
    return (
      <p>{isError ? "We don't know how strong the enemy is." : "Loading..."}</p>
    );
  }
  return (
    <>
      <dl className="facts">
        <dt>Budget</dt>
        <dd>{money(report.budget)}</dd>
        <dt>Income each turn</dt>
        <dd>{income(report.income)}</dd>
        <dt>Income multiplier</dt>
        <dd>{report.multiplier.toFixed(1)}</dd>
      </dl>
      <h2>Where it comes from</h2>
      <table className="grid-table">
        <tbody>
          {report.sources.map((source, i) => (
            <tr key={i}>
              <td>
                {source.name}
                {source.detail && (
                  <span className="hint block">{source.detail}</span>
                )}
              </td>
              <td className="number">{money(source.income)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}

/** The shown side's own money. */
export function OwnFinances() {
  return <Finances side={useAppSelector(selectShownSide)} />;
}

function Forces({ bases }: { bases: BaseForces[] }) {
  if (bases.length === 0) {
    return <p>None</p>;
  }
  return (
    <div className="count-groups">
      {bases.map((base) => (
        <section key={base.base}>
          <h3>
            {base.base} ({base.total})
          </h3>
          <ul className="item-list">
            {base.units.map((unit) => (
              <li key={unit.name}>
                <span>{unit.name}</span>
                <span>{unit.count}</span>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}

function Strength(props: ReportProps) {
  const { currentData: report } = useGetSideReportQuery(props);
  const total = (bases: BaseForces[]) =>
    bases.reduce((sum, b) => sum + b.total, 0);
  return (
    <>
      <Finances {...props} />
      {report && (
        <>
          <h2>Aircraft ({total(report.aircraft)})</h2>
          <Forces bases={report.aircraft} />
          <h2>Ground units ({total(report.ground_units)})</h2>
          <Forces bases={report.ground_units} />
        </>
      )}
    </>
  );
}

/** Compares both sides, as far as the viewer may know. */
export function StrengthReport() {
  const own = useAppSelector(selectShownSide);
  const enemy: Player = own === "Red" ? "Blue" : "Red";
  const [shown, setShown] = useState<"own" | "enemy">("own");
  return (
    <>
      <Tabs
        tabs={{ own: "Our side", enemy: "Enemy" }}
        current={shown}
        onChange={setShown}
      />
      <Strength
        side={shown === "own" ? own : enemy}
        asEnemy={shown === "enemy"}
      />
    </>
  );
}
