import {
  FlightType,
  StartType,
  useAddFlightMutation,
  useGetNewFlightOptionsQuery,
} from "../../api/liberationApi";
import Dialog from "./Dialog";
import { Field, Select, TextInput, named, same } from "./fields";
import { Edits } from "./useEdits";
import { useState } from "react";

const START_TYPES = ["Cold", "Warm", "Runway", "In Flight"];

export default function NewFlight(props: {
  packageId: string;
  edits: Edits;
  onClose: () => void;
  onAdded: (flightId: string) => void;
}) {
  const [task, setTask] = useState<FlightType | undefined>();
  const [aircraftName, setAircraft] = useState("");
  const [squadronId, setSquadron] = useState("");
  const [size, setSize] = useState<number | null>(null);
  const [startType, setStartType] = useState("");
  const [divert, setDivert] = useState("");
  const [loadout, setLoadout] = useState<string | null>(null);
  const [name, setName] = useState("");
  const { data, isError, isFetching } = useGetNewFlightOptionsQuery({
    packageId: props.packageId,
    task,
  });
  const [add] = useAddFlightMutation();

  // Whatever was chosen gives way to the first choice once it isn't offered.
  const aircraft =
    data?.aircraft.find((a) => a.name === aircraftName) ?? data?.aircraft[0];
  const squadron =
    aircraft?.squadrons.find((s) => s.id === squadronId) ??
    aircraft?.squadrons.find((s) => s.max_size > 0);
  const most = squadron?.max_size ?? 0;
  const count = Math.min(size ?? most, most);
  const loadoutName =
    aircraft?.loadouts.find((l) => l.name === loadout)?.name ??
    aircraft?.default_loadout ??
    "";
  const contents = aircraft?.loadouts.find((l) => l.name === loadoutName);

  const submit = async () => {
    if (!data?.task || !squadron) {
      return;
    }
    const request = {
      task: data.task,
      squadron_id: squadron.id,
      size: count,
      start_type: (squadron.start_type ??
        (startType || null)) as StartType | null,
      divert_id: aircraft?.divert_fields.some((d) => d.id === divert)
        ? divert
        : null,
      loadout: loadoutName || null,
      custom_name: name || null,
    };
    const result = await props.edits.run((revision) =>
      add({
        packageId: props.packageId,
        "if-match": revision,
        newFlightRequest: request,
      }),
    );
    if ("data" in result && result.data.flight_id) {
      props.onClose();
      props.onAdded(result.data.flight_id);
    }
  };

  return (
    <Dialog
      title="Add flight"
      label="Add flight"
      onClose={props.onClose}
      footer={
        <>
          <button onClick={props.onClose}>Cancel</button>
          <button
            className="go"
            disabled={count < 1 || isFetching || props.edits.busy}
            onClick={submit}
          >
            Add flight
          </button>
        </>
      }
    >
      {isError && <p>This package no longer exists.</p>}
      {data && (
        <div className="fields">
          <Field label="Task">
            <Select
              value={data.task ?? ""}
              options={same(data.tasks)}
              onChange={(value) => setTask(value as FlightType)}
            />
          </Field>
          <Field label="Aircraft">
            <Select
              value={aircraft?.name ?? ""}
              options={same(data.aircraft.map((a) => a.name))}
              disabled={!aircraft}
              onChange={setAircraft}
            />
          </Field>
          <Field label="Squadron">
            <Select
              value={squadron?.id ?? ""}
              options={(aircraft?.squadrons ?? []).map((s) => [
                s.id,
                `${s.name}, ${s.base} (${s.available} available` +
                  (s.fuel_for !== null && s.fuel_for < s.available
                    ? `, fuel for ${s.fuel_for})`
                    : ")"),
              ])}
              disabled={!aircraft}
              onChange={(id) => {
                setSquadron(id);
                setSize(null);
              }}
            />
          </Field>
          <Field label="Aircraft in flight">
            <Select
              value={String(count)}
              options={same(
                Array.from({ length: most }, (_, i) => String(i + 1)),
              )}
              disabled={most === 0}
              onChange={(value) => setSize(Number(value))}
            />
          </Field>
          <Field label="Start">
            <Select
              value={
                squadron?.start_type ?? (startType || data.default_start_type)
              }
              options={same(START_TYPES)}
              disabled={!squadron || squadron.start_type !== null}
              onChange={setStartType}
            />
          </Field>
          <Field label="Divert field">
            <Select
              value={divert}
              options={[["", "None"], ...named(aircraft?.divert_fields ?? [])]}
              onChange={setDivert}
            />
          </Field>
          <Field label="Loadout" hint={contents?.contents.join(", ")}>
            <Select
              value={loadoutName}
              options={[
                ...(aircraft?.default_loadout ? [] : [["", "Empty"] as const]),
                ...same(aircraft?.loadouts.map((l) => l.name) ?? []),
              ]}
              onChange={setLoadout}
            />
          </Field>
          <Field label="Name">
            <TextInput
              value={name}
              placeholder="Automatic"
              onCommit={setName}
            />
          </Field>
        </div>
      )}
      {data && data.aircraft.length === 0 && (
        <p className="warn">No squadron can do this.</p>
      )}
      {aircraft && most === 0 && (
        <p className="warn">None of these aircraft are available this turn.</p>
      )}
    </Dialog>
  );
}
