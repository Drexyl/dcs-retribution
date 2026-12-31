import {
  useAddKnownPlaceMutation,
  useAddReturnToBaseMutation,
  useDeleteWaypointMutation,
  useEditWaypointMutation,
  useInsertNavPointMutation,
  useListKnownPlacesQuery,
  useSetCruiseAltitudeMutation,
} from "../../api/liberationApi";
import Dialog, { Confirm } from "./Dialog";
import { Check, Field, NumberInput, Select, TextInput } from "./fields";
import { FlightTools } from "./useFlightEditor";
import useReplan from "./useReplan";
import { useMemo, useState } from "react";

const MOST_SHOWN = 200;

interface Row {
  place: string;
  // Null for all of them.
  point: number | null;
  name: string;
}

function AddKnownPlace(props: { tools: FlightTools; onClose: () => void }) {
  const { flight, edits } = props.tools;
  const { data } = useListKnownPlacesQuery({ flightId: flight.id });
  const [add] = useAddKnownPlaceMutation();
  const [kind, setKind] = useState("");
  const [search, setSearch] = useState("");
  const [whole, setWhole] = useState(false);
  const kinds = Array.from(new Set(data?.map((p) => p.kind)));

  const rows = useMemo(() => {
    const words = search.toLowerCase();
    return (data ?? [])
      .filter((place) => kind === "" || place.kind === kind)
      .flatMap((place): Row[] =>
        whole
          ? [
              {
                place: place.id,
                point: null,
                name: `${place.name} (${place.points.length})`,
              },
            ]
          : place.points.map((name, point) => ({
              place: place.id,
              point,
              name,
            })),
      )
      .filter((row) => row.name.toLowerCase().includes(words));
  }, [data, kind, search, whole]);

  return (
    <Dialog
      title="Add a known place"
      label="Add a known place"
      onClose={props.onClose}
      footer={<button onClick={props.onClose}>Close</button>}
    >
      <div className="fields">
        <Field label="Search">
          <input
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </Field>
        <Field label="Show">
          <Select
            value={kind}
            options={[["", "Everything"], ...kinds.map((k) => [k, k] as const)]}
            onChange={setKind}
          />
        </Field>
      </div>
      <p>
        <Check checked={whole} onChange={setWhole}>
          Add every target at the same place
        </Check>
      </p>
      {data === undefined && <p>Loading...</p>}
      <ul className="item-list">
        {rows.slice(0, MOST_SHOWN).map((row) => (
          <li key={`${row.place} ${row.point}`}>
            <span>{row.name}</span>
            <button
              className="small"
              disabled={edits.busy}
              onClick={() =>
                edits.run((revision) =>
                  add({
                    flightId: flight.id,
                    "if-match": revision,
                    addPlaceRequest: { place: row.place, point: row.point },
                  }),
                )
              }
            >
              Add
            </button>
          </li>
        ))}
      </ul>
      {rows.length > MOST_SHOWN && (
        <p className="muted">
          {rows.length - MOST_SHOWN} more. Search to narrow them down.
        </p>
      )}
      {data && rows.length === 0 && <p>Nothing was found.</p>}
    </Dialog>
  );
}

export default function FlightWaypoints(tools: FlightTools) {
  const { flight, options, locked, edits } = tools;
  const [editWaypoint] = useEditWaypointMutation();
  const [insert] = useInsertNavPointMutation();
  const [remove] = useDeleteWaypointMutation();
  const [setCruise] = useSetCruiseAltitudeMutation();
  const [addLanding] = useAddReturnToBaseMutation();
  const [confirming, setConfirming] = useState<{
    waypoint: number;
    revision: string;
  } | null>(null);
  const [adding, setAdding] = useState(false);
  const replan = useReplan(tools);
  const flightId = flight.id;
  const cruise = Math.max(
    0,
    ...flight.waypoints.filter((w) => w.cruise).map((w) => w.altitude_ft),
  );

  const change = (
    waypoint: number,
    waypointEditRequest: { name?: string | null; altitude_ft?: number },
  ) =>
    edits.run((revision) =>
      editWaypoint({
        flightId,
        waypoint,
        "if-match": revision,
        waypointEditRequest,
      }),
    );
  const deleteWaypoint = async (waypoint: number) => {
    const asked = { waypoint, revision: "" };
    const result = await edits.run((revision) => {
      asked.revision = revision;
      return remove({
        flightId,
        waypoint,
        allowCustom: false,
        "if-match": revision,
      });
    });
    if ("data" in result && !result.data.deleted) {
      setConfirming(asked);
    }
  };

  return (
    <>
      <div className="row spread">
        <Field label="Cruise altitude (ft)">
          <NumberInput
            value={cruise}
            min={0}
            max={options.max_altitude_ft}
            step={1000}
            // The waypoints may have different altitudes. This is the highest.
            commitsSame
            disabled={locked}
            onCommit={(altitude_ft) =>
              edits.run((revision) =>
                setCruise({
                  flightId,
                  "if-match": revision,
                  cruiseAltitudeRequest: { altitude_ft },
                }),
              )
            }
          />
        </Field>
        {!locked && (
          <span className="row">
            <button onClick={() => replan.ask(flight.task)}>
              Plan route again
            </button>
            <button onClick={() => setAdding(true)}>Add known place</button>
            <button
              onClick={() =>
                edits.run((revision) =>
                  addLanding({ flightId, "if-match": revision }),
                )
              }
            >
              Add landing at base
            </button>
          </span>
        )}
      </div>
      {flight.custom_plan && (
        <p className="warn">
          This is a custom plan, so it doesn't follow the package's timing. Plan
          the route again to undo that.
        </p>
      )}
      <p className="hint">
        Waypoints can be moved by dragging them on the map.
      </p>
      <div className="table-scroll">
        <table className="grid-table">
          <thead>
            <tr>
              <th>#</th>
              <th>Name</th>
              <th>Altitude (ft)</th>
              <th>Time</th>
              {!locked && <th aria-label="Actions" />}
            </tr>
          </thead>
          <tbody>
            {flight.waypoints.map((w, index) => (
              // What is being typed mustn't move on to another waypoint.
              <tr key={`${flight.waypoints.length}.${index}`}>
                <td>{index}</td>
                <td title={w.description}>
                  <TextInput
                    label={`Name of waypoint ${index}`}
                    value={w.name}
                    disabled={locked}
                    onCommit={(name) => change(index, { name: name || null })}
                  />
                </td>
                <td>
                  <span className="joined">
                    <NumberInput
                      label={`Altitude of waypoint ${index}`}
                      value={w.altitude_ft}
                      min={0}
                      max={options.max_altitude_ft}
                      step={500}
                      disabled={locked}
                      onCommit={(altitude_ft) => change(index, { altitude_ft })}
                    />
                    <span className="muted">{w.altitude_reference}</span>
                  </span>
                </td>
                <td>{w.timing}</td>
                {!locked && (
                  <td>
                    <span className="row">
                      {index < flight.waypoints.length - 1 && (
                        <button
                          disabled={edits.busy}
                          aria-label={`Insert after waypoint ${index}`}
                          onClick={() =>
                            edits.run((revision) =>
                              insert({
                                flightId,
                                waypoint: index,
                                "if-match": revision,
                              }),
                            )
                          }
                        >
                          Insert after
                        </button>
                      )}
                      {index > 0 && (
                        <button
                          disabled={edits.busy}
                          aria-label={`Delete waypoint ${index}`}
                          onClick={() => deleteWaypoint(index)}
                        >
                          Delete
                        </button>
                      )}
                    </span>
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {confirming !== null && (
        <Confirm
          title="Make this a custom plan?"
          action="Delete waypoint"
          onCancel={() => setConfirming(null)}
          onConfirm={() =>
            // With the revision that was asked about, because the numbers of the
            // waypoints may have changed since.
            edits.run(() =>
              remove({
                flightId,
                waypoint: confirming.waypoint,
                allowCustom: true,
                "if-match": confirming.revision,
              }),
            )
          }
        >
          <p>
            The {flight.task} task needs this waypoint. Without it the flight
            gets a custom plan, which no longer follows the package's timing.
          </p>
        </Confirm>
      )}
      {adding && (
        <AddKnownPlace tools={tools} onClose={() => setAdding(false)} />
      )}
      {replan.dialog}
    </>
  );
}
