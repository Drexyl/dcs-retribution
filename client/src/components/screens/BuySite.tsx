import {
  SiteLayout,
  SiteOffers,
  useBuySiteMutation,
  useGetSiteOffersQuery,
} from "../../api/liberationApi";
import { money } from "../shell/format";
import Dialog from "./Dialog";
import { Check, Field, NumberInput, Select, same } from "./fields";
import { Edits } from "./useEdits";
import { useState } from "react";

type Placed = { unit: number; amount: number };

const placedByDefault = (layout: SiteLayout | undefined): Placed[] =>
  (layout?.places ?? []).map((p) => ({ unit: 0, amount: p.default_amount }));

function Order(props: {
  tgoId: string;
  offers: SiteOffers;
  edits: Edits;
  onClose: () => void;
}) {
  const { offers } = props;
  const [groupName, setGroupName] = useState(offers.groups[0]?.name ?? "");
  const group = offers.groups.find((g) => g.name === groupName);
  const [layoutName, setLayoutName] = useState(group?.layouts[0]?.name ?? "");
  const layout = group?.layouts.find((l) => l.name === layoutName);
  const [placed, setPlaced] = useState(() => placedByDefault(layout));
  const [buy] = useBuySiteMutation();

  const chooseLayout = (next: SiteLayout | undefined) => {
    setLayoutName(next?.name ?? "");
    setPlaced(placedByDefault(next));
  };
  const place = (index: number, changes: Partial<Placed>) =>
    setPlaced((before) =>
      before.map((p, i) => (i === index ? { ...p, ...changes } : p)),
    );
  const price = (layout?.places ?? []).reduce((sum, p, i) => {
    const chosen = placed[i];
    return sum + (chosen ? p.choices[chosen.unit].price * chosen.amount : 0);
  }, 0);
  const cost = offers.free ? 0 : price - offers.trade_in;
  const isEmpty = placed.every((p) => p.amount === 0);

  const send = async () => {
    const result = await props.edits.run((revision) =>
      buy({
        tgoId: props.tgoId,
        "if-match": revision,
        buySiteRequest: {
          group: groupName,
          layout: layoutName,
          places: placed,
        },
      }),
    );
    if (!("error" in result)) {
      props.onClose();
    }
  };

  return (
    <Dialog
      title="Buy ground units"
      label="Buy ground units"
      onClose={props.onClose}
      footer={
        <>
          <span>
            {offers.free
              ? "Free before the first turn"
              : cost < 0
                ? `Pays back ${money(-cost)}`
                : `Costs ${money(cost)} of ${money(offers.budget)}`}
          </span>
          <button onClick={props.onClose}>Cancel</button>
          <button
            className="go"
            disabled={
              isEmpty || !layout || cost > offers.budget || props.edits.busy
            }
            onClick={send}
          >
            Buy
          </button>
        </>
      }
    >
      <div className="fields">
        <Field label="Group">
          <Select
            value={groupName}
            options={same(offers.groups.map((g) => g.name))}
            onChange={(name) => {
              setGroupName(name);
              chooseLayout(
                offers.groups.find((g) => g.name === name)?.layouts[0],
              );
            }}
          />
        </Field>
        <Field label="Layout">
          <Select
            value={layoutName}
            options={same((group?.layouts ?? []).map((l) => l.name))}
            onChange={(name) =>
              chooseLayout(group?.layouts.find((l) => l.name === name))
            }
          />
        </Field>
      </div>
      <h2>Units</h2>
      <ul className="item-list">
        {layout?.places.map((p, i) => (
          <li key={i}>
            <Select
              label={`Unit for ${p.name}`}
              value={String(placed[i].unit)}
              options={p.choices.map((c, n) => [
                String(n),
                `${c.name} (${money(c.price)})`,
              ])}
              onChange={(unit) => place(i, { unit: Number(unit) })}
            />
            <NumberInput
              label={`Amount for ${p.name}`}
              min={p.optional ? 0 : 1}
              max={p.max_amount}
              step={1}
              value={placed[i].amount}
              onCommit={(n) => place(i, { amount: Math.round(n) })}
            />
            {p.optional && (
              <Check
                checked={placed[i].amount > 0}
                onChange={(on) =>
                  place(i, { amount: on ? p.default_amount || 1 : 0 })
                }
              >
                Include
              </Check>
            )}
          </li>
        ))}
      </ul>
      {!offers.free && offers.trade_in > 0 && (
        <p className="hint">
          What is here now is traded in for {money(offers.trade_in)}.
        </p>
      )}
    </Dialog>
  );
}

export default function BuySite(props: {
  tgoId: string;
  edits: Edits;
  onClose: () => void;
}) {
  const { data, isError } = useGetSiteOffersQuery({ tgoId: props.tgoId });
  if (data === undefined || data.groups.length === 0) {
    return (
      <Dialog
        title="Buy ground units"
        label="Buy ground units"
        onClose={props.onClose}
      >
        <p>
          {data || isError
            ? "Nothing can be bought for this site."
            : "Loading..."}
        </p>
      </Dialog>
    );
  }
  return <Order {...props} offers={data} />;
}
