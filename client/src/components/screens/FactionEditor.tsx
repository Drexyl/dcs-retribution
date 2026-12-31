import { selectOverview, selectShownSide } from "../../api/campaignSlice";
import {
  Faction,
  FactionEditRequest,
  FactionUnits,
  useEditFactionMutation,
  useGetFactionQuery,
} from "../../api/liberationApi";
import { selectCan } from "../../api/sessionSlice";
import { useAppSelector } from "../../app/hooks";
import { Check, Field, Select, named, same } from "./fields";
import { useState } from "react";

export type FactionChange = Omit<FactionEditRequest, "side">;

function Category(props: {
  units: FactionUnits;
  editable: boolean;
  busy: boolean;
  onChange: (change: FactionChange) => void;
}) {
  const { units, editable } = props;
  const [adding, setAdding] = useState("");
  const { category } = units;
  return (
    <section>
      <h2>
        {units.title} ({units.items.length})
      </h2>
      <ul className="item-list">
        {units.items.map((item) => (
          <li key={item.id}>
            <span>{item.name}</span>
            {editable && (
              <button
                className="small"
                aria-label={`Remove ${item.name}`}
                disabled={props.busy}
                onClick={() =>
                  props.onChange({ remove: { category, id: item.id } })
                }
              >
                Remove
              </button>
            )}
          </li>
        ))}
      </ul>
      {editable && units.addable.length > 0 && (
        <div className="row add-unit">
          <Select
            label={`Add to ${units.title}`}
            value={adding}
            options={[["", "Add"], ...named(units.addable)]}
            onChange={setAdding}
          />
          <button
            className="small"
            disabled={adding === "" || props.busy}
            onClick={() => {
              props.onChange({ add: { category, id: adding } });
              setAdding("");
            }}
          >
            Add
          </button>
        </div>
      )}
    </section>
  );
}

export function FactionUnitsEditor(props: {
  faction: Faction;
  editable: boolean;
  busy: boolean;
  onChange: (change: FactionChange) => void;
}) {
  const { faction, editable, busy } = props;
  return (
    <>
      <p className="description">{faction.description}</p>
      <div className="fields">
        <Field label="Doctrine">
          <Select
            value={faction.doctrine}
            options={same(faction.doctrines)}
            disabled={!editable || busy}
            onChange={(doctrine) => props.onChange({ doctrine })}
          />
        </Field>
        <div className="field">
          <span>Forward air control</span>
          <Check
            checked={faction.has_jtac}
            disabled={!editable || busy}
            onChange={(has_jtac) => props.onChange({ has_jtac })}
          >
            Has JTAC
          </Check>
        </div>
      </div>
      <div className="count-groups">
        {faction.categories.map((units) => (
          <Category
            key={units.category}
            units={units}
            editable={editable}
            busy={busy}
            onChange={props.onChange}
          />
        ))}
      </div>
    </>
  );
}

/** What the shown side can buy. The admin can change it during the campaign. */
export default function FactionEditor() {
  const side = useAppSelector(selectShownSide);
  const turn = useAppSelector(selectOverview)?.turn;
  const editable = useAppSelector(selectCan("administer"));
  const query = useGetFactionQuery({ side });
  const [edit, { isLoading }] = useEditFactionMutation();
  const faction = query.currentData;
  if (!faction) {
    return (
      <p>{query.isError ? "The faction can't be shown." : "Loading..."}</p>
    );
  }
  return (
    <>
      <h2>{faction.name}</h2>
      <FactionUnitsEditor
        faction={faction}
        editable={editable}
        busy={isLoading || query.isFetching}
        onChange={(change) =>
          edit({
            "if-match": String(turn),
            factionEditRequest: { side, ...change },
          })
        }
      />
    </>
  );
}
