import {
  Callsign,
  Frequency,
  RadioRange,
  Tacan,
} from "../../api/liberationApi";
import { NumberInput, Select, TextInput, same } from "./fields";

export function FrequencyField(props: {
  frequency: Frequency | null;
  label?: string;
  // Everything if left out.
  ranges?: RadioRange[];
  disabled?: boolean;
  onChange: (frequency: Frequency | null) => void;
}) {
  const { frequency, ranges } = props;
  const modulations = ranges
    ? Array.from(new Set(ranges.map((r) => r.modulation)))
    : ["AM", "FM"];
  const modulation = frequency?.modulation ?? modulations[0] ?? "AM";
  return (
    <div className="field">
      <span>{props.label ?? "Frequency (MHz)"}</span>
      <span className="joined">
        <TextInput
          label="Frequency in megahertz"
          placeholder="Automatic"
          disabled={props.disabled}
          value={frequency ? frequency.mhz.toFixed(3) : ""}
          onCommit={(text) => {
            const mhz = Number(text);
            if (text.trim() === "") {
              props.onChange(null);
            } else if (Number.isFinite(mhz)) {
              props.onChange({ mhz, modulation });
            }
          }}
        />
        <Select
          label="Modulation"
          value={modulation}
          disabled={props.disabled || frequency === null}
          options={same(modulations)}
          onChange={(value) =>
            frequency &&
            props.onChange({ mhz: frequency.mhz, modulation: value })
          }
        />
      </span>
      {ranges && (
        <span className="hint">
          Radio:{" "}
          {ranges
            .map((r) => `${r.min_mhz} to ${r.max_mhz} ${r.modulation}`)
            .join(", ")}
        </span>
      )}
      {frequency?.warning && <span className="warn">{frequency.warning}</span>}
    </div>
  );
}

export function CallsignField(props: {
  callsign: Callsign | null;
  names: string[];
  disabled?: boolean;
  onChange: (callsign: Callsign | null) => void;
}) {
  const { callsign, names } = props;
  if (names.length === 0) {
    return null;
  }
  return (
    <div className="field">
      <span>Callsign</span>
      <span className="joined">
        <Select
          label="Callsign"
          value={callsign?.name ?? ""}
          disabled={props.disabled}
          options={[["", "Automatic"], ...same(names)]}
          onChange={(name) =>
            props.onChange(
              name === "" ? null : { name, number: callsign?.number ?? 1 },
            )
          }
        />
        <NumberInput
          label="Callsign number"
          min={1}
          max={9}
          disabled={props.disabled || callsign === null}
          value={callsign?.number ?? 1}
          onCommit={(number) =>
            callsign && props.onChange({ name: callsign.name, number })
          }
        />
      </span>
    </div>
  );
}

export function TacanField(props: {
  tacan: Tacan | null;
  disabled?: boolean;
  onChange: (tacan: Tacan | null) => void;
}) {
  const { tacan } = props;
  const change = (changes: Partial<Tacan>) =>
    props.onChange({
      channel: tacan?.channel ?? 1,
      band: tacan?.band ?? "Y",
      name: tacan?.name,
      ...changes,
    });
  return (
    <div className="field">
      <span>TACAN</span>
      <span className="joined">
        <TextInput
          label="TACAN channel"
          placeholder="Automatic"
          disabled={props.disabled}
          value={tacan ? String(tacan.channel) : ""}
          onCommit={(text) => {
            if (text.trim() === "") {
              props.onChange(null);
            } else if (Number.isInteger(Number(text))) {
              change({ channel: Number(text) });
            }
          }}
        />
        <Select
          label="TACAN band"
          value={tacan?.band ?? "Y"}
          disabled={props.disabled || tacan === null}
          options={same(["X", "Y"])}
          onChange={(band) => change({ band })}
        />
        <TextInput
          label="TACAN name"
          placeholder="Name"
          disabled={props.disabled || tacan === null}
          value={tacan?.name ?? ""}
          onCommit={(name) => change({ name })}
        />
      </span>
      {tacan?.warning && <span className="warn">{tacan.warning}</span>}
    </div>
  );
}
