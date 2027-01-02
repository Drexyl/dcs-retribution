import { selectHost, selectOverview } from "../../api/campaignSlice";
import {
  LateStarts,
  Loss,
  MissionReport,
  PilotNews,
  SideResults,
  TakeOffProblems,
  useAbortMissionMutation,
  useAcceptResultsMutation,
  useGetDebriefingQuery,
  useSubmitResultsMutation,
  useTakeOffMutation,
} from "../../api/liberationApi";
import { noticeShown, selectCan } from "../../api/sessionSlice";
import { liveMapOpened, screenOpened } from "../../api/uiSlice";
import { useAppDispatch, useAppSelector } from "../../app/hooks";
import ServerCard from "../shell/ServerCard";
import { Icon } from "../shell/icons";
import { PLANNING_HELP, SERVER_HELP } from "../shell/links";
import Dialog, { Confirm } from "./Dialog";
import { useEffect, useRef, useState } from "react";

function Losses(props: { title: string; losses: Loss[] }) {
  return (
    <table className="grid-table">
      <thead>
        <tr>
          <th>{props.title}</th>
          <th className="number">Number</th>
        </tr>
      </thead>
      <tbody>
        {props.losses.map((loss) => (
          <tr key={loss.name}>
            <td>{loss.name}</td>
            <td className="number">{loss.count}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Pilots(props: { title: string; pilots: PilotNews[] }) {
  if (props.pilots.length === 0) {
    return null;
  }
  return (
    <>
      <h3>{props.title}</h3>
      <ul>
        {props.pilots.map((p, i) => (
          <li key={i}>
            {p.name}, {p.squadron} ({p.aircraft})
            {p.held_at && `, held at ${p.held_at}`}
          </li>
        ))}
      </ul>
    </>
  );
}

function Side({ results }: { results: SideResults }) {
  return (
    <section aria-label={`${results.side} results`}>
      <h2>
        {results.side}: {results.country}
      </h2>
      <Losses title="Total" losses={results.totals} />
      {results.losses.length > 0 && (
        <Losses title="Lost" losses={results.losses} />
      )}
      <Pilots title="Rescued pilots" pilots={results.rescued} />
      <Pilots title="Captured pilots" pilots={results.captured} />
      {!results.complete && (
        <p className="hint">Only what our side saw is listed.</p>
      )}
    </section>
  );
}

function Report({ report }: { report: MissionReport }) {
  return (
    <div className="report-sides">
      {report.sides.map((side) => (
        <Side key={side.side} results={side} />
      ))}
    </div>
  );
}

/** What happened in the last mission. */
export function DebriefingScreen(props: { onClose: () => void }) {
  const dispatch = useAppDispatch();
  const host = useAppSelector(selectHost);
  const { data, isError } = useGetDebriefingQuery(undefined, {
    refetchOnMountOrArgChange: true,
  });
  return (
    <Dialog
      title={data ? `Debriefing of turn ${data.turn}` : "Debriefing"}
      label="Debriefing"
      wide
      onClose={props.onClose}
    >
      {data ? (
        <>
          {host?.has_details && (
            <div className="row">
              <button
                onClick={() =>
                  dispatch(screenOpened({ kind: "detailed-debriefing" }))
                }
              >
                Detailed debrief
              </button>
              <span className="hint">
                Who shot what, from DCS&apos;s own log
              </span>
            </div>
          )}
          <Report report={data} />
        </>
      ) : (
        <p>
          {isError
            ? "The debriefing can't be shown."
            : data === null
              ? "No mission has been flown yet."
              : "Loading..."}
        </p>
      )}
    </Dialog>
  );
}

function Instructions() {
  return (
    <>
      <p>
        Some player flights may start later. You can&apos;t enter such a cockpit
        until the time in the flight&apos;s information. Earlier times over
        target shorten the wait. The setting &quot;Never delay player
        flights&quot; lets you wait in the cockpit instead.{" "}
        <a href={PLANNING_HELP} target="_blank" rel="noreferrer">
          More about planning
        </a>
      </p>
      <h2>Flying it</h2>
      <p>
        Start the mission <code>retribution_nextturn</code> in DCS, in single
        player or multiplayer, or press Start above to run it on your DCS
        server. A dedicated server, even on the same PC, can improve frame rates
        a lot, but AI wingmen may taxi strangely.{" "}
        <a href={SERVER_HELP} target="_blank" rel="noreferrer">
          More about dedicated servers
        </a>
      </p>
      <h2>Finishing</h2>
      <p>
        Results appear here by themselves. You can accept them once the mission
        has ended. If they don&apos;t appear, choose the file{" "}
        <code>state.json</code> yourself.
      </p>
    </>
  );
}

/** The mission being flown, and its results. */
export function MissionScreen(props: { onClose: () => void }) {
  const dispatch = useAppDispatch();
  const host = useAppSelector(selectHost);
  const isAdmin = useAppSelector(selectCan("administer"));
  const [submit, submitting] = useSubmitResultsMutation();
  const [accept, accepting] = useAcceptResultsMutation();
  const [abort, aborting] = useAbortMissionMutation();
  const [givingUp, setGivingUp] = useState(false);
  const picker = useRef<HTMLInputElement>(null);
  const phase = host?.phase ?? "planning";
  const { onClose } = props;
  useEffect(() => {
    if (phase === "planning") {
      onClose();
    }
  }, [phase, onClose]);
  if (host === null || phase === "planning") {
    return null;
  }
  const waiting = phase === "flying" || phase === "over";
  const busy =
    submitting.isLoading || accepting.isLoading || aborting.isLoading;

  const read = async (file: File) => {
    let state: unknown;
    try {
      state = JSON.parse(await file.text());
    } catch {
      state = null;
    }
    if (typeof state !== "object" || state === null || Array.isArray(state)) {
      dispatch(noticeShown("That file doesn't hold a mission's results."));
      return;
    }
    submit({ resultsRequest: { state: state as { [key: string]: any } } });
  };

  return (
    <Dialog
      title={phase === "over" ? "The mission is over" : "Mission"}
      label="Mission"
      wide={host.results !== null}
      onClose={onClose}
      footer={
        waiting && (
          <>
            <button onClick={() => dispatch(liveMapOpened())}>Go live</button>
            <button
              className="stop"
              disabled={busy}
              onClick={() => setGivingUp(true)}
            >
              Give up the mission
            </button>
            <button disabled={busy} onClick={() => picker.current?.click()}>
              Choose results file
            </button>
            <button
              className="go"
              disabled={busy || phase !== "over"}
              onClick={async () => {
                const result = await accept({
                  turnRequest: { turn: host.turn ?? -1 },
                });
                if (!("error" in result)) {
                  dispatch(screenOpened({ kind: "debriefing" }));
                }
              }}
            >
              Accept results
            </button>
          </>
        )
      }
    >
      {phase === "preparing" && <p>The mission is being made...</p>}
      {phase === "processing" && <p>The results are being worked out...</p>}
      {waiting && isAdmin && <ServerCard strip />}
      {waiting && !host.results && <Instructions />}
      {host.results && (
        <>
          {phase === "flying" && (
            <p>
              The mission is still running in DCS. These are its results so far.
            </p>
          )}
          <Report report={host.results} />
        </>
      )}
      <input
        ref={picker}
        type="file"
        accept=".json"
        hidden
        aria-label="Results file"
        onChange={(e) => {
          const file = e.target.files?.[0];
          // Choosing the same file again must count as a change.
          e.target.value = "";
          if (file) {
            read(file);
          }
        }}
      />
      {givingUp && (
        <Confirm
          title="Give up the mission"
          action="Give up"
          onCancel={() => setGivingUp(false)}
          onConfirm={() => abort()}
        >
          <p>Its results are ignored, and you can go on planning this turn.</p>
        </Confirm>
      )}
    </Dialog>
  );
}

function Names({ names }: { names: string[] }) {
  return (
    <ul>
      {names.map((name, i) => (
        <li key={i}>{name}</li>
      ))}
    </ul>
  );
}

/** Makes the mission, after asking about anything wrong with the plan. */
export function TakeOffButton(props: {
  turn: number;
  disabled: boolean;
  /** The sides that are still planning. */
  unready: string[];
}) {
  const dispatch = useAppDispatch();
  const starting = useAppSelector(selectHost)?.phase === "preparing";
  const [takeOff, { isLoading }] = useTakeOffMutation();
  const [problems, setProblems] = useState<TakeOffProblems | null>(null);
  const [withoutPlayers, setWithoutPlayers] = useState(false);

  const attempt = async (without: boolean, late?: LateStarts) => {
    setProblems(null);
    setWithoutPlayers(without);
    const result = await takeOff({
      takeOffRequest: {
        turn: props.turn,
        without_players: without,
        late_starts: late,
      },
    });
    if (!("data" in result)) {
      return;
    }
    const found = result.data;
    if (
      found.no_players ||
      found.missing_pilots.length ||
      found.late_packages.length
    ) {
      setProblems(found);
    } else {
      dispatch(screenOpened({ kind: "mission" }));
    }
  };
  const cancel = () => setProblems(null);

  return (
    <>
      <button
        className="go"
        disabled={props.disabled || isLoading || props.unready.length > 0}
        title={
          props.unready.length > 0
            ? `Still planning: ${props.unready.join(" and ")}. Mark both sides as ready first.`
            : undefined
        }
        onClick={() => attempt(false)}
      >
        <Icon name="aircraft" />
        {isLoading || starting ? "PREPARING..." : "TAKE OFF"}
      </button>
      {problems &&
        (problems.missing_pilots.length > 0 ? (
          <Dialog
            title="Some flights have no pilots"
            label="Some flights have no pilots"
            onClose={cancel}
            footer={<button onClick={cancel}>Close</button>}
          >
            <p>Assign pilots to them, or cancel them, before taking off.</p>
            <Names names={problems.missing_pilots} />
          </Dialog>
        ) : problems.no_players ? (
          <Confirm
            title="No player flights"
            action="Take off without players"
            onCancel={cancel}
            onConfirm={() => attempt(true)}
          >
            <p>
              No flight has a player, so nobody could fly in this mission. To
              add one, edit a flight and give it player slots.
            </p>
          </Confirm>
        ) : (
          <Dialog
            title="Some packages start too late"
            label="Some packages start too late"
            onClose={cancel}
            footer={
              <>
                <button onClick={cancel}>Cancel</button>
                <button onClick={() => attempt(withoutPlayers, "keep")}>
                  Take off anyway
                </button>
                <button
                  className="go"
                  onClick={() => attempt(withoutPlayers, "fix")}
                >
                  Give them new times
                </button>
              </>
            }
          >
            <p>
              Flights in these packages should have started already, so they
              would begin in the air or arrive late.
            </p>
            <Names names={problems.late_packages} />
          </Dialog>
        ))}
    </>
  );
}

/** Shows the mission when it starts, and again when its results are complete. */
export function useFollowMission() {
  const dispatch = useAppDispatch();
  const phase = useAppSelector(selectHost)?.phase;
  const hasCampaign = useAppSelector(selectOverview) !== null;
  const isAdmin = useAppSelector((state) =>
    state.session.session?.permissions.includes("administer"),
  );
  const show =
    isAdmin && hasCampaign && (phase === "flying" || phase === "over");
  useEffect(() => {
    if (show) {
      dispatch(screenOpened({ kind: "mission" }));
    }
  }, [dispatch, show, phase]);
}
