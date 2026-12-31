import {
  BaseSupplies,
  NamedItem,
  useSendSuppliesMutation,
} from "../../api/liberationApi";
import Dialog from "./Dialog";
import { amount } from "./SuppliesTable";
import { Check, Field, NumberInput, Select, named } from "./fields";
import { Edits } from "./useEdits";
import { useState } from "react";

/** What the flights planned for this turn leave. */
const spare = (item: BaseSupplies["items"][number]) =>
  Math.max(0, item.stock - item.planned);

export default function SendSupplies(props: {
  baseId: string;
  supplies: BaseSupplies;
  destinations: NamedItem[];
  edits: Edits;
  onClose: () => void;
}) {
  const { destinations } = props;
  const [destination, setDestination] = useState(destinations[0]?.id ?? "");
  const [airlift, setAirlift] = useState(false);
  const [amounts, setAmounts] = useState<Record<string, number>>({});
  const [send] = useSendSuppliesMutation();
  const here = props.supplies.items.filter((item) => spare(item) >= 1);
  const nothing = !Object.values(amounts).some((n) => n > 0);

  const confirm = async () => {
    const { fuel = 0, munitions = 0, ...weapons } = amounts;
    const result = await props.edits.run((revision) =>
      send({
        cpId: props.baseId,
        "if-match": revision,
        suppliesRequest: {
          destination_id: destination,
          fuel,
          munitions,
          weapons,
          airlift,
        },
      }),
    );
    if (!("error" in result)) {
      props.onClose();
    }
  };

  return (
    <Dialog
      title="Send supplies"
      label="Send supplies"
      onClose={props.onClose}
      footer={
        <>
          <button onClick={props.onClose}>Cancel</button>
          <button
            className="go"
            disabled={nothing || destination === "" || props.edits.busy}
            onClick={confirm}
          >
            Send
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
      <p className="hint">
        By air, up to 96 t go at once. That plans a transport flight, which a
        player can fly.
      </p>
      <h2>Supplies</h2>
      {here.length === 0 && <p>There is nothing here to spare.</p>}
      <ul className="item-list">
        {here.map((item) => (
          <li key={item.id}>
            <span>
              {item.name}
              {item.planned > 0 && (
                <span className="hint block">
                  {amount(item, item.planned)} needed for this turn&apos;s
                  flights
                </span>
              )}
            </span>
            <NumberInput
              label={`How much ${item.name}`}
              min={0}
              max={Math.floor(spare(item))}
              step={1}
              value={amounts[item.id] ?? 0}
              onCommit={(n) =>
                setAmounts((before) => ({
                  ...before,
                  [item.id]: Math.round(n),
                }))
              }
            />
            <span className="muted">of {amount(item, spare(item))}</span>
          </li>
        ))}
      </ul>
    </Dialog>
  );
}
