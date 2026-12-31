import {
  useArrangeSiteMutation,
  useDisbandSiteMutation,
  useGetSiteQuery,
  useRepairUnitMutation,
} from "../../api/liberationApi";
import { planPackage } from "../../api/planPackage";
import { selectCan } from "../../api/sessionSlice";
import { useAppDispatch, useAppSelector } from "../../app/hooks";
import { money } from "../shell/format";
import BuySite from "./BuySite";
import Dialog, { Confirm } from "./Dialog";
import { Check, Field, NumberInput } from "./fields";
import useEdits from "./useEdits";
import { useState } from "react";

export default function SiteScreen(props: { id: string; onClose: () => void }) {
  const dispatch = useAppDispatch();
  const mayPlan = useAppSelector(selectCan("plan_missions"));
  const mayCommand = useAppSelector(selectCan("command_side"));
  const query = useGetSiteQuery({ tgoId: props.id });
  const edits = useEdits(query.data, query.refetch);
  const [dialog, setDialog] = useState<"buy" | "disband" | null>(null);
  const [repair] = useRepairUnitMutation();
  const [disband] = useDisbandSiteMutation();
  const [arrangeSite] = useArrangeSiteMutation();
  const site = query.data;

  if (site === undefined || query.isError) {
    return (
      <Dialog title="Site" label="Site" onClose={props.onClose}>
        <p>{query.isError ? "This site can't be shown." : "Loading..."}</p>
      </Dialog>
    );
  }

  const { arrangement, income, management } = site;
  const tgoId = site.id;
  const value = management?.value ?? null;
  const arrange = (
    arrangeSiteRequest: Parameters<typeof arrangeSite>[0]["arrangeSiteRequest"],
  ) =>
    edits.run((revision) =>
      arrangeSite({ tgoId, "if-match": revision, arrangeSiteRequest }),
    );

  return (
    <Dialog
      title={site.name}
      label="Site"
      onClose={props.onClose}
      footer={
        <>
          {value !== null && (
            <>
              {site.units.length > 0 && (
                <button className="stop" onClick={() => setDialog("disband")}>
                  Disband for {money(value)}
                </button>
              )}
              <button onClick={() => setDialog("buy")}>
                {site.units.length > 0 ? "Replace" : "Buy"}
              </button>
            </>
          )}
          {mayPlan && (
            <button
              className="go"
              onClick={() => dispatch(planPackage("tgo", tgoId))}
            >
              Plan a package
            </button>
          )}
          <button onClick={props.onClose}>Close</button>
        </>
      }
    >
      <p>
        {site.base && `Belongs to ${site.base}. `}
        {site.is_iads && "Part of the air defence network. "}
        {site.intel}
      </p>
      {management && <p>Budget: {money(management.budget)}</p>}
      {arrangement && (
        <div className="fields">
          <Field label="Heading">
            <span className="joined">
              <NumberInput
                label="Heading"
                min={0}
                max={359}
                step={1}
                disabled={!mayCommand}
                value={arrangement.heading}
                onCommit={(heading) =>
                  arrange({ heading: Math.round(heading) })
                }
              />
              {mayCommand && (
                <button
                  className="small"
                  disabled={
                    arrangement.heading === arrangement.heading_to_conflict
                  }
                  onClick={() =>
                    arrange({ heading: arrangement.heading_to_conflict })
                  }
                >
                  Face the enemy
                </button>
              )}
            </span>
          </Field>
          <div className="field">
            <span>Cockpit displays</span>
            <Check
              checked={arrangement.hide_on_mfd}
              disabled={!mayCommand}
              onChange={(hide_on_mfd) => arrange({ hide_on_mfd })}
            >
              Hide on MFDs
            </Check>
          </div>
        </div>
      )}
      {income && (
        <p>
          Income each turn: {money(income.received)} of {money(income.possible)}
        </p>
      )}
      <h2>{site.is_building ? "Buildings" : "Units"}</h2>
      {site.units.length === 0 && (
        <p>{site.intel ? "What is there isn't known." : "Nothing is here."}</p>
      )}
      <ul className={site.is_building ? "buildings" : "item-list"}>
        {site.units.map((unit) => (
          <li key={unit.id}>
            {unit.picture && (
              <img
                src={`/api/units/buildings/${encodeURIComponent(
                  unit.picture,
                )}/picture`}
                alt=""
              />
            )}
            <span className={unit.alive ? "" : "destroyed"}>{unit.name}</span>
            {!unit.alive && <span className="warn">Destroyed</span>}
            {unit.repair_cost !== null && management && (
              <button
                className="go small"
                disabled={management.budget < unit.repair_cost || edits.busy}
                onClick={() =>
                  edits.run((revision) =>
                    repair({ tgoId, unitId: unit.id, "if-match": revision }),
                  )
                }
              >
                Repair for {money(unit.repair_cost)}
              </button>
            )}
          </li>
        ))}
      </ul>
      {dialog === "buy" && (
        <BuySite tgoId={tgoId} edits={edits} onClose={() => setDialog(null)} />
      )}
      {dialog === "disband" && value !== null && (
        <Confirm
          title={`Disband ${site.name}`}
          action="Disband"
          onCancel={() => setDialog(null)}
          onConfirm={() =>
            edits.run((revision) => disband({ tgoId, "if-match": revision }))
          }
        >
          <p>All of its units are sold for {money(value)}.</p>
        </Confirm>
      )}
    </Dialog>
  );
}
