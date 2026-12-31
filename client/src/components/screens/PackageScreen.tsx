import { selectFlight } from "../../api/flightsSlice";
import {
  AtoFlight,
  useCancelFlightMutation,
  useCancelPackageMutation,
  useEditPackageMutation,
  useGetPackageEditorQuery,
} from "../../api/liberationApi";
import { selectCan } from "../../api/sessionSlice";
import { packageSelected, screenOpened } from "../../api/uiSlice";
import { useAppDispatch, useAppSelector } from "../../app/hooks";
import { FlightCard } from "../shell/AtoPanels";
import { campaignTime } from "../shell/format";
import { PLANNING_HELP } from "../shell/links";
import AutoCreate from "./AutoCreate";
import Dialog, { Confirm } from "./Dialog";
import NewFlight from "./NewFlight";
import { FrequencyField } from "./comms";
import { Check, Field, TextInput } from "./fields";
import useEdits from "./useEdits";
import { useState } from "react";

export default function PackageScreen(props: {
  id: string;
  // Made just now, so it goes away again if nothing is added to it.
  isNew: boolean;
  onClose: () => void;
}) {
  const dispatch = useAppDispatch();
  const mayPlan = useAppSelector(selectCan("plan_missions"));
  const query = useGetPackageEditorQuery({ packageId: props.id });
  const edits = useEdits(query.data, query.refetch);
  const [edit] = useEditPackageMutation();
  const [cancelFlight] = useCancelFlightMutation();
  const [cancelPackage] = useCancelPackageMutation();
  const [adding, setAdding] = useState<"flight" | "auto" | null>(null);
  const [removing, setRemoving] = useState<AtoFlight | null>(null);
  const p = query.data;

  if (p === undefined || query.isError) {
    return (
      <Dialog title="Package" label="Package" onClose={props.onClose}>
        <p>{query.isError ? "This package no longer exists." : "Loading..."}</p>
      </Dialog>
    );
  }

  const close = () => {
    if (props.isNew && p.flights.length === 0) {
      edits.run((revision) =>
        cancelPackage({ packageId: p.id, "if-match": revision }),
      );
    } else {
      dispatch(packageSelected(p.id));
      if (p.flights[0]) {
        dispatch(selectFlight(p.flights[0].id));
      }
    }
    props.onClose();
  };
  const change = (
    packageEditRequest: Parameters<typeof edit>[0]["packageEditRequest"],
  ) =>
    edits.run((revision) =>
      edit({ packageId: p.id, "if-match": revision, packageEditRequest }),
    );
  const openFlight = (id: string) =>
    dispatch(screenOpened({ kind: "flight", id }));

  return (
    <Dialog
      title={`${p.task} ${p.target}`}
      label="Package"
      wide
      onClose={close}
      footer={
        <>
          <a href={PLANNING_HELP} target="_blank" rel="noreferrer">
            Help
          </a>
          {mayPlan && (
            <>
              {p.flights.length === 0 && (
                <button onClick={() => setAdding("auto")}>Auto-create</button>
              )}
              <button className="go" onClick={() => setAdding("flight")}>
                Add flight
              </button>
            </>
          )}
          <button onClick={close}>Close</button>
        </>
      }
    >
      <div className="fields">
        <Field label="Name">
          <TextInput
            value={p.custom_name ?? ""}
            placeholder={p.target}
            disabled={!mayPlan}
            onCommit={(name) => change({ custom_name: name || null })}
          />
        </Field>
        <Field label="Time over target">
          <TextInput
            type="datetime-local"
            step={1}
            value={p.time_over_target.slice(0, 19)}
            disabled={!mayPlan || p.auto_asap || !p.can_retime}
            onCommit={(time) => time && change({ time_over_target: time })}
          />
        </Field>
        <div className="field">
          <span>Timing</span>
          <Check
            checked={p.auto_asap}
            disabled={!mayPlan || !p.can_retime}
            onChange={(auto_asap) => change({ auto_asap })}
          >
            As soon as possible
          </Check>
        </div>
        <FrequencyField
          frequency={p.frequency}
          disabled={!mayPlan}
          onChange={(frequency) => change({ frequency })}
        />
      </div>
      <h2>Flights</h2>
      {p.only_escorts && (
        <p className="warn">
          There are only escorts in this package, so they have nobody to
          protect.
        </p>
      )}
      <ul className="item-list">
        {p.flights.map((f) => (
          <li key={f.id}>
            <span className="flight-row">
              <FlightCard flight={f} />
              {f.startup_time && (
                <span className="muted">
                  Starts at {campaignTime(f.startup_time)}
                </span>
              )}
            </span>
            <button onClick={() => openFlight(f.id)}>
              {mayPlan ? "Edit" : "View"}
            </button>
            {mayPlan && (
              <button className="stop" onClick={() => setRemoving(f)}>
                {f.cancelable ? "Delete" : "Abort"}
              </button>
            )}
          </li>
        ))}
      </ul>
      {p.flights.length === 0 && <p>This package has no flights yet.</p>}
      {adding === "flight" && (
        <NewFlight
          packageId={p.id}
          edits={edits}
          onClose={() => setAdding(null)}
          onAdded={openFlight}
        />
      )}
      {adding === "auto" && (
        <AutoCreate
          packageId={p.id}
          edits={edits}
          onClose={() => setAdding(null)}
        />
      )}
      {removing && (
        <Confirm
          title={removing.cancelable ? "Delete flight" : "Abort flight"}
          action={removing.cancelable ? "Delete" : "Abort"}
          onCancel={() => setRemoving(null)}
          onConfirm={() =>
            edits.run(() =>
              cancelFlight({
                flightId: removing.id,
                "if-match": removing.revision,
              }),
            )
          }
        >
          <p>{removing.description}</p>
        </Confirm>
      )}
    </Dialog>
  );
}
