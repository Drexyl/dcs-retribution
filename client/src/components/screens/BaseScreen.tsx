import { selectShownSide } from "../../api/campaignSlice";
import {
  BaseComms,
  BaseCommsRequest,
  BaseDetails,
  BaseFront,
  BaseWindow,
  CombatStance,
  CountGroup,
  Icls,
  Tradeable,
  useCheatCaptureMutation,
  useCheatFrontLineMutation,
  useCheatRunwayMutation,
  useEditBaseCommsMutation,
  useGetBaseQuery,
  useRepairRunwayMutation,
  useSetStanceMutation,
  useTradeAircraftMutation,
  useTradeGroundUnitsMutation,
} from "../../api/liberationApi";
import { planPackage } from "../../api/planPackage";
import { selectCan } from "../../api/sessionSlice";
import { useAppDispatch, useAppSelector } from "../../app/hooks";
import { campaignTime, money } from "../shell/format";
import Dialog, { Confirm } from "./Dialog";
import NewTransfer from "./NewTransfer";
import SendSupplies from "./SendSupplies";
import SuppliesTable from "./SuppliesTable";
import TradeTable from "./TradeTable";
import { FrequencyField, TacanField } from "./comms";
import { Select, Tabs, TextInput } from "./fields";
import useEdits from "./useEdits";
import { useState } from "react";

const STANCES: [CombatStance, string, string][] = [
  [0, "Defensive", "Hold the line with a medium group of units."],
  [1, "Aggressive", "Try to make progress with a medium group of units."],
  [2, "Retreat", "Fall back."],
  [3, "Breakthrough", "Rush forward with a big group of armour."],
  [4, "Elimination", "Advance on the enemy's units to destroy them."],
  [5, "Ambush", "Hold, with anti-tank teams beside the armour."],
];

const stanceName = (stance: CombatStance) =>
  STANCES.find(([value]) => value === stance)?.[1] ?? "Unknown";

function Counts(props: { groups: CountGroup[] }) {
  return (
    <div className="count-groups">
      {props.groups.map((group) => (
        <section key={group.title}>
          <h2>{group.title}</h2>
          {group.items.length === 0 && <p className="muted">None</p>}
          <ul className="item-list">
            {group.items.map((item) => (
              <li key={item.name}>
                <span>{item.name}</span>
                <span>{item.count}</span>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}

function Facts({ details: d }: { details: BaseDetails }) {
  const coming = [
    d.ground_units_en_route && `${d.ground_units_en_route} on the way`,
    d.ground_units_ordered && `${d.ground_units_ordered} ordered`,
  ].filter(Boolean);
  const reserve =
    d.deployable_limit === null
      ? 0
      : Math.max(0, d.ground_units - d.deployable_limit);
  return (
    <dl className="facts">
      <dt>Aircraft</dt>
      <dd>
        {d.aircraft} of {d.parking} parking places
        <span className="hint">{d.parking_details}</span>
      </dd>
      <dt>Ground units</dt>
      <dd>
        {d.ground_units}
        {coming.length > 0 && ` (${coming.join(", ")})`}
        {d.deployable_limit !== null && (
          <span className="hint">
            Up to {d.deployable_limit} can be at the front (
            {d.deployable_reason}
            ), so {reserve} stay in reserve
          </span>
        )}
      </dd>
      <dt>Runway</dt>
      <dd>{d.runway}</dd>
      <dt>Ammo depots</dt>
      <dd>
        {d.ammo_depots} of {d.ammo_depots_total}
      </dd>
      <dt>Factory</dt>
      <dd>{d.has_factory ? "Yes" : "No"}</dd>
    </dl>
  );
}

function IclsField(props: {
  icls: Icls | null;
  disabled: boolean;
  onChange: (icls: Icls | null) => void;
}) {
  const { icls, disabled } = props;
  return (
    <div className="field">
      <span>ICLS</span>
      <span className="joined">
        <TextInput
          label="ICLS channel"
          placeholder="Automatic"
          disabled={disabled}
          value={icls ? String(icls.channel) : ""}
          onCommit={(text) => {
            if (text.trim() === "") {
              props.onChange(null);
            } else if (Number.isInteger(Number(text))) {
              props.onChange({ channel: Number(text), name: icls?.name });
            }
          }}
        />
        <TextInput
          label="ICLS name"
          placeholder="Name"
          disabled={disabled || icls === null}
          value={icls?.name ?? ""}
          onCommit={(name) =>
            icls && props.onChange({ channel: icls.channel, name })
          }
        />
      </span>
      {icls?.warning && <span className="warn">{icls.warning}</span>}
    </div>
  );
}

function Comms(props: {
  comms: BaseComms;
  disabled: boolean;
  onChange: (changes: BaseCommsRequest) => void;
}) {
  const { comms, disabled, onChange } = props;
  return (
    <div className="fields">
      {comms.has_frequency && (
        <FrequencyField
          frequency={comms.frequency}
          disabled={disabled}
          onChange={(frequency) => onChange({ frequency })}
        />
      )}
      {comms.has_tacan && (
        <TacanField
          tacan={comms.tacan}
          disabled={disabled}
          onChange={(tacan) => onChange({ tacan })}
        />
      )}
      {comms.has_icls && (
        <IclsField
          icls={comms.icls}
          disabled={disabled}
          onChange={(icls) => onChange({ icls })}
        />
      )}
      {comms.has_link4 && (
        <FrequencyField
          label="Link 4 (MHz)"
          frequency={comms.link4}
          disabled={disabled}
          onChange={(link4) => onChange({ link4 })}
        />
      )}
    </div>
  );
}

function Fronts(props: {
  base: BaseWindow;
  fronts: BaseFront[];
  onStance: (front: BaseFront, stance: CombatStance) => void;
  onMove: (front: BaseFront, advance: boolean) => void;
}) {
  const { base } = props;
  return (
    <>
      <h2>Front lines</h2>
      <ul className="item-list">
        {props.fronts.map((front) => (
          <li key={front.enemy_id}>
            <span>
              Against {front.enemy}
              {front.stance !== null && (
                <span className="hint block">
                  {STANCES.find(([value]) => value === front.stance)?.[2]}
                </span>
              )}
            </span>
            {front.stance !== null &&
              (base.management ? (
                <Select
                  label={`Stance against ${front.enemy}`}
                  value={String(front.stance)}
                  options={STANCES.map(([value, name]) => [
                    String(value),
                    name,
                  ])}
                  onChange={(value) =>
                    props.onStance(front, Number(value) as CombatStance)
                  }
                />
              ) : (
                <span>{stanceName(front.stance)}</span>
              ))}
            {base.cheats?.front_line && (
              <>
                <button
                  className="small"
                  onClick={() => props.onMove(front, true)}
                >
                  Cheat: advance
                </button>
                <button
                  className="small"
                  onClick={() => props.onMove(front, false)}
                >
                  Cheat: retreat
                </button>
              </>
            )}
          </li>
        ))}
      </ul>
    </>
  );
}

type Tab = "overview" | "aircraft" | "ground" | "supplies" | "departures";

export default function BaseScreen(props: { id: string; onClose: () => void }) {
  const dispatch = useAppDispatch();
  const mayPlan = useAppSelector(selectCan("plan_missions"));
  const shownSide = useAppSelector(selectShownSide);
  const query = useGetBaseQuery({ cpId: props.id });
  const edits = useEdits(query.data, query.refetch);
  const [tab, setTab] = useState<Tab>("overview");
  const [dialog, setDialog] = useState<
    "transfer" | "supplies" | "capture" | null
  >(null);
  const [tradeAircraft] = useTradeAircraftMutation();
  const [tradeGroundUnits] = useTradeGroundUnitsMutation();
  const [repairRunway] = useRepairRunwayMutation();
  const [editComms] = useEditBaseCommsMutation();
  const [setStance] = useSetStanceMutation();
  const [cheatRunway] = useCheatRunwayMutation();
  const [cheatCapture] = useCheatCaptureMutation();
  const [cheatFrontLine] = useCheatFrontLineMutation();
  const base = query.data;

  if (base === undefined || query.isError) {
    return (
      <Dialog title="Base" label="Base" onClose={props.onClose}>
        <p>{query.isError ? "This base can't be shown." : "Loading..."}</p>
      </Dialog>
    );
  }

  const { details, management, cheats } = base;
  const cpId = base.id;
  const tabs = {
    overview: "Overview",
    ...(management?.has_hangar && { aircraft: "Aircraft" }),
    ...(management?.has_ground_forces && { ground: "Ground forces" }),
    ...(base.supplies && { supplies: "Supplies" }),
    ...(details && { departures: "Convoys and ships" }),
  } as Record<Tab, string>;
  const shown = tab in tabs ? tab : "overview";
  const repairCost = management?.runway_repair_cost ?? null;

  const tradeUnits = (item: Tradeable, quantity: number) =>
    edits.run((revision) =>
      tradeGroundUnits({
        cpId,
        "if-match": revision,
        groundUnitTradeRequest: { unit_type: item.id, quantity },
      }),
    );

  return (
    <Dialog
      title={base.name}
      label="Base"
      wide
      onClose={props.onClose}
      footer={
        <>
          {cheats?.runway && (
            <button
              onClick={() =>
                edits.run((revision) =>
                  cheatRunway({ cpId, "if-match": revision }),
                )
              }
            >
              Cheat: damage or repair the runway
            </button>
          )}
          {cheats?.capture && base.side !== "Neutral" && (
            <button onClick={() => setDialog("capture")}>
              Cheat: capture or sink
            </button>
          )}
          {management && management.transfer_destinations.length > 0 && (
            <button onClick={() => setDialog("transfer")}>
              Transfer units
            </button>
          )}
          {base.supplies && !!management?.supply_destinations.length && (
            <button onClick={() => setDialog("supplies")}>Send supplies</button>
          )}
          {mayPlan && (
            <button
              className="go"
              onClick={() => dispatch(planPackage("control-point", cpId))}
            >
              Plan a package
            </button>
          )}
          <button onClick={props.onClose}>Close</button>
        </>
      }
    >
      {Object.keys(tabs).length > 1 && (
        <Tabs tabs={tabs} current={shown} onChange={setTab} />
      )}
      {management && (
        <p className="budget">Budget: {money(management.budget)}</p>
      )}
      {shown === "overview" && (
        <>
          {details && <Facts details={details} />}
          {repairCost !== null && management && (
            <button
              className="go"
              disabled={management.budget < repairCost || edits.busy}
              onClick={() =>
                edits.run((revision) =>
                  repairRunway({ cpId, "if-match": revision }),
                )
              }
            >
              Repair the runway for {money(repairCost)}
            </button>
          )}
          {base.comms && (
            <>
              <h2>Radio</h2>
              <Comms
                comms={base.comms}
                disabled={!base.can_edit_comms}
                onChange={(baseCommsRequest) =>
                  edits.run((revision) =>
                    editComms({ cpId, "if-match": revision, baseCommsRequest }),
                  )
                }
              />
            </>
          )}
          {details && details.fronts.length > 0 && (
            <Fronts
              base={base}
              fronts={details.fronts}
              onStance={(front, stance) =>
                edits.run((revision) =>
                  setStance({
                    cpId,
                    "if-match": revision,
                    stanceRequest: { enemy_id: front.enemy_id, stance },
                  }),
                )
              }
              onMove={(front, advance) =>
                edits.run((revision) =>
                  cheatFrontLine({
                    cpId,
                    "if-match": revision,
                    frontLineCheatRequest: {
                      enemy_id: front.enemy_id,
                      advance,
                    },
                  }),
                )
              }
            />
          )}
          {base.report && <p>{base.report.summary}</p>}
          <Counts groups={details?.present ?? base.report?.groups ?? []} />
          {base.flights.length > 0 && (
            <>
              <h2>Planned flights</h2>
              <ul className="item-list">
                {base.flights.map((flight) => (
                  <li key={flight.id}>
                    <span>{flight.description}</span>
                    <span className="muted">
                      {flight.startup_time === null
                        ? "Time unknown"
                        : `Starts ${campaignTime(flight.startup_time)}`}
                    </span>
                  </li>
                ))}
              </ul>
            </>
          )}
        </>
      )}
      {shown === "aircraft" && management && (
        <>
          <p>Hangar: {management.hangar}</p>
          <TradeTable
            kind="aircraft"
            items={management.aircraft}
            onTrade={(item, quantity) =>
              edits.run((revision) =>
                tradeAircraft({
                  cpId,
                  squadronId: item.id,
                  "if-match": revision,
                  tradeRequest: { quantity },
                }),
              )
            }
          />
          {management.aircraft.length === 0 && (
            <p>No squadrons are based here.</p>
          )}
          {management.arriving.length > 0 && (
            <>
              <h2>Arriving squadrons</h2>
              <ul>
                {management.arriving.map((squadron) => (
                  <li key={squadron}>{squadron}</li>
                ))}
              </ul>
            </>
          )}
        </>
      )}
      {shown === "ground" && management && (
        <TradeTable
          kind="ground-unit"
          items={management.ground_units}
          onTrade={tradeUnits}
        />
      )}
      {shown === "supplies" && base.supplies && (
        <SuppliesTable supplies={base.supplies} />
      )}
      {shown === "departures" && details && (
        <>
          {details.departures.length === 0 && (
            <p>Nothing leaves here this turn.</p>
          )}
          <ul className="item-list">
            {details.departures.map((transport) => (
              <li key={transport.id}>
                <span>
                  {transport.name} to {transport.destination}
                  <span className="hint block">
                    {transport.units
                      .map((u) => `${u.count} × ${u.name}`)
                      .join(", ")}
                  </span>
                </span>
                {mayPlan && base.side !== shownSide && (
                  <button
                    onClick={() =>
                      dispatch(planPackage("transport", transport.id))
                    }
                  >
                    Attack
                  </button>
                )}
              </li>
            ))}
          </ul>
        </>
      )}
      {dialog === "transfer" && management && (
        <NewTransfer
          baseId={cpId}
          management={management}
          edits={edits}
          onClose={() => setDialog(null)}
        />
      )}
      {dialog === "supplies" && management && base.supplies && (
        <SendSupplies
          baseId={cpId}
          supplies={base.supplies}
          destinations={management.supply_destinations}
          edits={edits}
          onClose={() => setDialog(null)}
        />
      )}
      {dialog === "capture" && (
        <Confirm
          title={`Capture ${base.name}`}
          action="Go ahead"
          onCancel={() => setDialog(null)}
          onConfirm={() =>
            edits.run((revision) =>
              cheatCapture({ cpId, "if-match": revision }),
            )
          }
        >
          <p>
            This gives the base to the other side, or sinks or raises a fleet.
            Both sides' missions for this turn are planned again from the start.
          </p>
        </Confirm>
      )}
    </Dialog>
  );
}
