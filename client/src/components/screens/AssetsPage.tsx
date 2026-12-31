import { selectOverview, selectShownSide } from "../../api/campaignSlice";
import { useSetAutomaticPlanningMutation } from "../../api/liberationApi";
import { selectCan } from "../../api/sessionSlice";
import { AssetsTab, assetsOpened, selectUi } from "../../api/uiSlice";
import { useAppDispatch, useAppSelector } from "../../app/hooks";
import { OpforToggle } from "../shell/AtoPanels";
import AirWing from "./AirWing";
import FactionEditor from "./FactionEditor";
import { OwnFinances } from "./Reports";
import Transfers from "./Transfers";
import { Check, Tabs } from "./fields";

const TABS: Record<AssetsTab, string> = {
  squadrons: "Squadrons",
  airframes: "Aircraft",
  transfers: "Transfers",
  finances: "Finances",
  faction: "Faction",
};

/** Lets a commander do all of the side's planning. */
function AutomaticPlanning() {
  const overview = useAppSelector(selectOverview);
  const side = useAppSelector(selectShownSide);
  const mayCommand = useAppSelector(selectCan("command_side"));
  const [set, { isLoading }] = useSetAutomaticPlanningMutation();
  const shown = overview?.ready.find((r) => r.side === side);
  if (!mayCommand || overview === null || shown === undefined) {
    return null;
  }
  return (
    <p>
      <Check
        checked={shown.plans_automatically}
        disabled={isLoading || overview.locked !== null}
        onChange={(automatic) =>
          set({
            side,
            "if-match": String(overview.turn),
            automaticPlanningRequest: { automatic },
          })
        }
      >
        The AI plans {side}&apos;s missions each turn
      </Check>
      <span className="hint">
        When this is off, {side}&apos;s commander plans everything. It applies
        from the next turn.
      </span>
    </p>
  );
}

export default function AssetsPage() {
  const dispatch = useAppDispatch();
  const { assetsTab: tab } = useAppSelector(selectUi);
  const loaded = useAppSelector(selectOverview) !== null;
  return (
    <>
      <h1>Assets</h1>
      {loaded && (
        <>
          <OpforToggle />
          <AutomaticPlanning />
          <Tabs
            tabs={TABS}
            current={tab}
            onChange={(chosen) => dispatch(assetsOpened(chosen))}
          />
          {(tab === "squadrons" || tab === "airframes") && (
            <AirWing view={tab} />
          )}
          {tab === "transfers" && <Transfers />}
          {tab === "finances" && <OwnFinances />}
          {tab === "faction" && <FactionEditor />}
        </>
      )}
    </>
  );
}
