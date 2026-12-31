import {
  PilotEditRequest,
  RosterPilot,
  SquadronEditRequest,
  SquadronWindow,
  useEditPilotMutation,
  useEditSquadronMutation,
  useGetSquadronQuery,
  useMoveSquadronMutation,
  useTradeAircraftMutation,
} from "../../api/liberationApi";
import { screenOpened } from "../../api/uiSlice";
import { useAppDispatch } from "../../app/hooks";
import { money } from "../shell/format";
import Dialog from "./Dialog";
import LiverySelect from "./LiverySelect";
import TradeTable from "./TradeTable";
import { Check, Field, Select, Tabs, TextInput, same } from "./fields";
import useEdits from "./useEdits";
import { useState } from "react";

function Pilots(props: {
  squadron: SquadronWindow;
  onEdit: (pilot: RosterPilot, changes: PilotEditRequest) => void;
}) {
  const { can_manage, flyable, pilots } = props.squadron;
  const alive = pilots.filter((p) => p.alive);
  const dead = pilots.filter((p) => !p.alive);
  return (
    <>
      {alive.length === 0 && <p>There are no pilots.</p>}
      <div className="table-scroll">
        <table className="grid-table">
          <thead>
            <tr>
              <th>Pilot</th>
              <th>Skill</th>
              <th className="number">Missions</th>
              <th>Status</th>
              <th>Player</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {alive.map((pilot) => (
              <tr key={pilot.number}>
                <td>
                  {can_manage ? (
                    <TextInput
                      label={`Name of ${pilot.name}`}
                      value={pilot.name}
                      onCommit={(name) => props.onEdit(pilot, { name })}
                    />
                  ) : (
                    pilot.name
                  )}
                </td>
                <td>{pilot.skill}</td>
                <td className="number">{pilot.missions}</td>
                <td>{pilot.status}</td>
                <td>
                  <Check
                    checked={pilot.player}
                    disabled={!can_manage || (!flyable && !pilot.player)}
                    onChange={(player) => props.onEdit(pilot, { player })}
                  >
                    {pilot.player ? "Player" : "AI"}
                  </Check>
                </td>
                <td>
                  {can_manage && (
                    <button
                      disabled={!pilot.can_change_leave}
                      onClick={() =>
                        props.onEdit(pilot, { on_leave: !pilot.on_leave })
                      }
                    >
                      {pilot.on_leave ? "Return from leave" : "Send on leave"}
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {dead.length > 0 && (
        <>
          <h2>Lost</h2>
          <ul className="item-list">
            {dead.map((pilot) => (
              <li key={pilot.number}>
                <span>
                  {pilot.name}
                  {pilot.player && " (player)"}
                </span>
                <span className="muted">
                  {pilot.missions} missions, {pilot.skill}
                </span>
              </li>
            ))}
          </ul>
        </>
      )}
    </>
  );
}

type Tab = "overview" | "pilots" | "tasks";

export default function SquadronScreen(props: {
  id: string;
  onClose: () => void;
}) {
  const dispatch = useAppDispatch();
  const query = useGetSquadronQuery({ squadronId: props.id });
  const edits = useEdits(query.data, query.refetch);
  const [tab, setTab] = useState<Tab>("overview");
  const [editSquadron] = useEditSquadronMutation();
  const [editPilot] = useEditPilotMutation();
  const [moveSquadron] = useMoveSquadronMutation();
  const [trade] = useTradeAircraftMutation();
  const squadron = query.data;

  if (squadron === undefined || query.isError) {
    return (
      <Dialog title="Squadron" label="Squadron" onClose={props.onClose}>
        <p>{query.isError ? "This squadron can't be shown." : "Loading..."}</p>
      </Dialog>
    );
  }

  const squadronId = squadron.id;
  const locked = !squadron.can_manage;
  const edit = (squadronEditRequest: SquadronEditRequest) =>
    edits.run((revision) =>
      editSquadron({ squadronId, "if-match": revision, squadronEditRequest }),
    );
  const auto = squadron.tasks.filter((t) => t.auto).map((t) => t.task);
  const destination = squadron.destinations.find(
    (d) => d.id === squadron.destination_id,
  );

  return (
    <Dialog
      title={squadron.name}
      label="Squadron"
      wide
      onClose={props.onClose}
      footer={
        <>
          <button
            onClick={() =>
              dispatch(screenOpened({ kind: "base", id: squadron.base.id }))
            }
          >
            Open {squadron.base.name}
          </button>
          <button onClick={props.onClose}>Close</button>
        </>
      }
    >
      <Tabs
        tabs={{
          overview: "Overview",
          pilots: "Pilots",
          tasks: "Automatic tasks",
        }}
        current={tab}
        onChange={setTab}
      />
      {tab === "overview" && (
        <>
          <dl className="facts">
            <dt>Aircraft</dt>
            <dd>
              {squadron.owned} × {squadron.aircraft}
              <span className="hint">
                Started with {squadron.initial}, bought {squadron.purchased},
                lost {squadron.destroyed}
              </span>
            </dd>
            <dt>Based at</dt>
            <dd>
              {squadron.base.name}
              <span className="hint">
                {squadron.room_at_base} free parking places
              </span>
            </dd>
          </dl>
          <div className="fields">
            <Field label="Primary task">
              <Select
                value={squadron.primary_task}
                options={same(squadron.tasks.map((t) => t.task))}
                disabled={locked}
                onChange={(task) =>
                  edit({
                    primary_task: task as SquadronWindow["primary_task"],
                  })
                }
              />
            </Field>
            <div className="field">
              <span>Livery</span>
              <LiverySelect
                livery={squadron.livery ?? null}
                useSet={squadron.use_livery_set}
                hasSet={squadron.has_livery_set}
                liveries={squadron.liveries}
                defaultName={
                  squadron.has_livery_overrides ? "By task" : "Default"
                }
                disabled={locked}
                onChange={(livery) => edit({ livery })}
              />
            </div>
            {squadron.can_manage && (
              <Field label="Move to another base">
                <Select
                  value={squadron.destination_id ?? ""}
                  options={[
                    ["", `Stay at ${squadron.base.name}`],
                    ...squadron.destinations.map(
                      (d) =>
                        [
                          d.id,
                          d.possible
                            ? `${d.name} (room for ${d.room})`
                            : `${d.name} (not enough room)`,
                        ] as const,
                    ),
                  ]}
                  onChange={(id) =>
                    edits.run((revision) =>
                      moveSquadron({
                        squadronId,
                        "if-match": revision,
                        moveSquadronRequest: { destination_id: id || null },
                      }),
                    )
                  }
                />
              </Field>
            )}
          </div>
          {destination && (
            <p>The squadron moves to {destination.name} next turn.</p>
          )}
          {squadron.parking_warnings.map((warning) => (
            <p key={warning} className="warn">
              {warning}
            </p>
          ))}
          {squadron.trade && (
            <>
              <h2>Buy and sell</h2>
              <p className="budget">Budget: {money(squadron.budget)}</p>
              <TradeTable
                kind="aircraft"
                items={[squadron.trade]}
                onTrade={(_, quantity) =>
                  // Aircraft are ordered from the base, so its revision counts.
                  edits.run((_, latest) =>
                    trade({
                      cpId: squadron.base.id,
                      squadronId,
                      "if-match": latest?.base_revision ?? "",
                      tradeRequest: { quantity },
                    }),
                  )
                }
              />
            </>
          )}
        </>
      )}
      {tab === "pilots" && (
        <Pilots
          squadron={squadron}
          onEdit={(pilot, pilotEditRequest) =>
            edits.run((revision) =>
              editPilot({
                squadronId,
                pilot: pilot.number,
                "if-match": revision,
                pilotEditRequest,
              }),
            )
          }
        />
      )}
      {tab === "tasks" && (
        <>
          <p>Automatic planning uses the squadron only for these.</p>
          <div className="checks">
            {squadron.tasks.map(({ task, auto: on }) => (
              <Check
                key={task}
                checked={on}
                disabled={locked || edits.busy}
                onChange={(checked) =>
                  edit({
                    auto_tasks: checked
                      ? [...auto, task]
                      : auto.filter((t) => t !== task),
                  })
                }
              >
                {task}
              </Check>
            ))}
          </div>
        </>
      )}
    </Dialog>
  );
}
