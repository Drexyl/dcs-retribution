import {
  FlightType,
  StartType,
  useChangeFlightSquadronMutation,
} from "../../api/liberationApi";
import { screenReplaced } from "../../api/uiSlice";
import { useAppDispatch } from "../../app/hooks";
import { CallsignField, FrequencyField, TacanField } from "./comms";
import {
  Check,
  Field,
  NumberInput,
  Select,
  TextInput,
  named,
  same,
} from "./fields";
import { FlightTools } from "./useFlightEditor";
import useReplan from "./useReplan";
import { useState } from "react";

function TotOffset({ flight, locked, edit }: FlightTools) {
  const seconds = Math.abs(flight.tot_offset_seconds);
  // Kept here too, because an offset of nothing is neither early nor late.
  const [early, setEarly] = useState(flight.tot_offset_seconds < 0);
  const isEarly = seconds === 0 ? early : flight.tot_offset_seconds < 0;
  const send = (minutes: number, rest: number, before: boolean) =>
    edit({
      tot_offset_seconds: (minutes * 60 + rest) * (before ? -1 : 1) || 0,
    });
  const minutes = Math.floor(seconds / 60);
  const disabled = locked || flight.custom_plan;
  return (
    <div className="field">
      <span>Offset from package TOT (minutes, seconds)</span>
      <span className="joined">
        <NumberInput
          label="Offset minutes"
          min={0}
          max={59}
          step={1}
          disabled={disabled}
          value={minutes}
          onCommit={(value) => send(Math.round(value), seconds % 60, isEarly)}
        />
        <NumberInput
          label="Offset seconds"
          min={0}
          max={59}
          step={1}
          disabled={disabled}
          value={seconds % 60}
          onCommit={(value) => send(minutes, Math.round(value), isEarly)}
        />
        <Select
          label="Offset direction"
          value={isEarly ? "early" : "late"}
          disabled={disabled}
          options={[
            ["early", "early"],
            ["late", "late"],
          ]}
          onChange={(value) => {
            setEarly(value === "early");
            if (seconds > 0) {
              send(minutes, seconds % 60, value === "early");
            }
          }}
        />
      </span>
    </div>
  );
}

function Crew({ flight, locked, editMember }: FlightTools) {
  return (
    <>
      <h2>Crew</h2>
      <ul className="item-list">
        {flight.members.map((member, index) => {
          const pilots = member.pilot
            ? [member.pilot, ...flight.pilots]
            : flight.pilots;
          return (
            <li key={index}>
              <Select
                label={`Pilot ${index + 1}`}
                value={member.pilot ? String(member.pilot.number) : ""}
                disabled={locked}
                options={[
                  ["", "No pilot"],
                  ...pilots.map(
                    (p) =>
                      [
                        String(p.number),
                        p.player ? `${p.name} (player)` : p.name,
                      ] as const,
                  ),
                ]}
                onChange={(value) =>
                  editMember(index, {
                    pilot: value === "" ? null : Number(value),
                  })
                }
              />
              <Check
                checked={member.pilot?.player ?? false}
                disabled={locked || !member.pilot || !flight.flyable}
                onChange={(is_player) => editMember(index, { is_player })}
              >
                Player
              </Check>
            </li>
          );
        })}
      </ul>
      {flight.members.some((m) => m.pilot === null) && (
        <p className="warn">Aircraft without a pilot won't fly.</p>
      )}
    </>
  );
}

export default function FlightGeneral(tools: FlightTools) {
  const { flight, options, locked, edits, edit } = tools;
  const dispatch = useAppDispatch();
  const [changeSquadron] = useChangeFlightSquadronMutation();
  const replan = useReplan(tools);

  return (
    <>
      <div className="fields">
        <Field label="Name">
          <TextInput
            value={flight.custom_name ?? ""}
            placeholder="Automatic"
            disabled={locked}
            onCommit={(name) => edit({ custom_name: name || null })}
          />
        </Field>
        <Field label="Task">
          <Select
            value={flight.task}
            options={same(options.tasks)}
            disabled={locked}
            onChange={(task) => replan.ask(task as FlightType)}
          />
        </Field>
        <Field label="Squadron">
          <Select
            value=""
            options={[["", flight.squadron], ...named(options.squadrons)]}
            disabled={locked || options.squadrons.length === 0}
            onChange={async (squadron_id) => {
              const result = await edits.run((revision) =>
                changeSquadron({
                  flightId: flight.id,
                  "if-match": revision,
                  changeSquadronRequest: { squadron_id },
                }),
              );
              if ("data" in result && result.data.flight_id) {
                dispatch(
                  screenReplaced({
                    from: flight.id,
                    to: { kind: "flight", id: result.data.flight_id },
                  }),
                );
              }
            }}
          />
        </Field>
        <Field label="Aircraft in flight">
          <Select
            value={String(flight.members.length)}
            options={same(
              Array.from({ length: flight.max_size }, (_, i) => String(i + 1)),
            )}
            disabled={locked}
            onChange={(size) => edit({ size: Number(size) })}
          />
        </Field>
        <Field
          label="Start"
          hint={
            flight.start_type !== "Cold" &&
            "Only aircraft that start cold can be attacked on the ground."
          }
        >
          <Select
            value={flight.start_type}
            options={same(options.start_types)}
            disabled={locked || flight.start_type_fixed}
            onChange={(value) => edit({ start_type: value as StartType })}
          />
        </Field>
        <Field label="Divert field">
          <Select
            value={flight.divert_id ?? ""}
            options={[["", "None"], ...named(options.divert_fields)]}
            disabled={locked}
            onChange={(id) => edit({ divert_id: id || null })}
          />
        </Field>
        <TotOffset {...tools} />
        <FrequencyField
          frequency={flight.frequency}
          ranges={options.radio_ranges}
          disabled={locked}
          onChange={(frequency) => edit({ frequency })}
        />
        <CallsignField
          callsign={flight.callsign}
          names={options.callsigns}
          disabled={locked}
          onChange={(callsign) => edit({ callsign })}
        />
        {flight.has_tacan && (
          <TacanField
            tacan={flight.tacan}
            disabled={locked}
            onChange={(tacan) => edit({ tacan })}
          />
        )}
      </div>
      <Crew {...tools} />
      {replan.dialog}
    </>
  );
}
