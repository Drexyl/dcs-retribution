import {
  BaseManagement,
  useOrderTransferMutation,
} from "../../api/liberationApi";
import Dialog from "./Dialog";
import { Check, Field, NumberInput, Select, named } from "./fields";
import { Edits } from "./useEdits";
import { useState } from "react";

export default function NewTransfer(props: {
  baseId: string;
  management: BaseManagement;
  edits: Edits;
  onClose: () => void;
}) {
  const { transfer_destinations: destinations, ground_units } =
    props.management;
  const [destination, setDestination] = useState(destinations[0]?.id ?? "");
  const [airlift, setAirlift] = useState(false);
  const [units, setUnits] = useState<Record<string, number>>({});
  const [order] = useOrderTransferMutation();
  const present = ground_units.filter((u) => u.present > 0);
  const total = Object.values(units).reduce((sum, n) => sum + n, 0);

  const send = async () => {
    const result = await props.edits.run((revision) =>
      order({
        cpId: props.baseId,
        "if-match": revision,
        transferRequest: { destination_id: destination, airlift, units },
      }),
    );
    if (!("error" in result)) {
      props.onClose();
    }
  };

  return (
    <Dialog
      title="Transfer ground units"
      label="Transfer ground units"
      onClose={props.onClose}
      footer={
        <>
          <button onClick={props.onClose}>Cancel</button>
          <button
            className="go"
            disabled={total === 0 || destination === "" || props.edits.busy}
            onClick={send}
          >
            Transfer {total > 0 && total}
          </button>
        </>
      }
    >
      <div className="fields">
        <Field label="Destination">
          <Select
            value={destination}
            options={named(destinations)}
            onChange={setDestination}
          />
        </Field>
        <div className="field">
          <span>Transport</span>
          <Check checked={airlift} onChange={setAirlift}>
            Only by air
          </Check>
        </div>
      </div>
      <h2>Units</h2>
      {present.length === 0 && <p>There are no units here to move.</p>}
      <ul className="item-list">
        {present.map((unit) => (
          <li key={unit.id}>
            <span>{unit.name}</span>
            <NumberInput
              label={`How many ${unit.name}`}
              min={0}
              max={unit.present}
              step={1}
              value={units[unit.id] ?? 0}
              onCommit={(n) =>
                setUnits((before) => ({ ...before, [unit.id]: Math.round(n) }))
              }
            />
            <span className="muted">of {unit.present}</span>
            <button
              className="small"
              onClick={() =>
                setUnits((before) => ({ ...before, [unit.id]: unit.present }))
              }
            >
              All
            </button>
          </li>
        ))}
      </ul>
    </Dialog>
  );
}
