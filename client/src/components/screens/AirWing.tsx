import { selectShownSide } from "../../api/campaignSlice";
import {
  AirframeUse,
  SquadronSummary,
  useGetAirWingQuery,
} from "../../api/liberationApi";
import { screenOpened } from "../../api/uiSlice";
import { useAppDispatch, useAppSelector } from "../../app/hooks";
import AirWingSetup from "./AirWingSetup";
import { Check } from "./fields";
import { useState } from "react";

function Squadrons({ squadrons }: { squadrons: SquadronSummary[] }) {
  const dispatch = useAppDispatch();
  return (
    <div className="table-scroll">
      <table className="grid-table">
        <thead>
          <tr>
            <th>Squadron</th>
            <th>Aircraft</th>
            <th>Base</th>
            <th className="number">Pilots</th>
            <th className="number">Aircraft</th>
            <th className="number">Unassigned</th>
          </tr>
        </thead>
        <tbody>
          {squadrons.map((s) => (
            <tr key={s.id}>
              <td>
                <button
                  className="link"
                  onClick={() =>
                    dispatch(screenOpened({ kind: "squadron", id: s.id }))
                  }
                >
                  {s.name}
                </button>
              </td>
              <td>{s.aircraft}</td>
              <td>
                {s.base}
                {s.destination && (
                  <span className="hint block">Moving to {s.destination}</span>
                )}
              </td>
              <td className="number">{s.pilots}</td>
              <td className="number">{s.owned}</td>
              <td className="number">{s.available}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Airframes({ airframes }: { airframes: AirframeUse[] }) {
  const [idleOnly, setIdleOnly] = useState(false);
  const shown = airframes.filter((a) => !idleOnly || a.task === "Idle");
  return (
    <>
      <Check checked={idleOnly} onChange={setIdleOnly}>
        Only those without a mission
      </Check>
      <div className="table-scroll">
        <table className="grid-table">
          <thead>
            <tr>
              <th>Base</th>
              <th>Aircraft</th>
              <th>Task</th>
              <th>Target</th>
              <th>Pilot</th>
            </tr>
          </thead>
          <tbody>
            {shown.map((a, i) => (
              <tr key={i}>
                <td>{a.base}</td>
                <td>{a.aircraft}</td>
                <td>{a.task}</td>
                <td>{a.target}</td>
                <td>
                  {a.pilot}
                  {a.player && " (player)"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

export default function AirWing({ view }: { view: "squadrons" | "airframes" }) {
  const side = useAppSelector(selectShownSide);
  const { currentData: wing, isError } = useGetAirWingQuery({ side });
  const [configuring, setConfiguring] = useState(false);
  if (!wing) {
    return <p>{isError ? "The air wing can't be shown." : "Loading..."}</p>;
  }
  return (
    <>
      {view === "squadrons" ? (
        <Squadrons squadrons={wing.squadrons} />
      ) : (
        <Airframes airframes={wing.airframes} />
      )}
      {wing.can_configure && (
        <p>
          <button onClick={() => setConfiguring(true)}>
            Cheat: configure the air wing
          </button>
        </p>
      )}
      {configuring && (
        <AirWingSetup side={side} onClose={() => setConfiguring(false)} />
      )}
    </>
  );
}
