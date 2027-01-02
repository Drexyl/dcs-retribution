// First, so that what is inside the shell can change its look.
import "./shell.css";
import {
  selectCampaignChecked,
  selectHost,
  selectOverview,
  selectPackages,
  selectSelection,
} from "../../api/campaignSlice";
import { selectSelectedFlightId } from "../../api/flightsSlice";
import { selectCan, selectIsRedSide } from "../../api/sessionSlice";
import { opforShown, packageSelected, selectUi } from "../../api/uiSlice";
import { useAppDispatch, useAppSelector } from "../../app/hooks";
import LiberationMap from "../liberationmap";
import LiveBar from "../live/LiveBar";
import LossesPanel from "../live/LossesPanel";
import { useIsLive } from "../live/useLive";
import { useFollowMission } from "../screens/Mission";
import NewGame from "../screens/NewGame";
import Screens from "../screens/Screens";
import { FlightsPanel, OpforToggle, PackagesPanel } from "./AtoPanels";
import Header from "./Header";
import HostNotice from "./HostNotice";
import InfoPanel from "./InfoPanel";
import { LayersPanel, ToolStrip } from "./MapPanels";
import CurrentPage from "./Pages";
import Panel from "./Panel";
import StatusBar from "./StatusBar";
import StatusRow from "./StatusRow";
import useHost, { useOpenScreen, useShortcuts } from "./useHost";
import { useEffect } from "react";

/** Lists the packages of the side whose flight was selected on the map. */
function useFollowSelection() {
  const dispatch = useAppDispatch();
  const flightId = useAppSelector(selectSelectedFlightId);
  const { showOpfor } = useAppSelector(selectUi);
  const isAdmin = useAppSelector(selectCan("administer"));
  const others = useAppSelector(selectPackages(showOpfor ? "Blue" : "Red"));
  const isOthers = others.some((p) => p.flights.some((f) => f.id === flightId));
  useEffect(() => {
    if (isAdmin && isOthers) {
      dispatch(opforShown(!showOpfor));
    }
  }, [dispatch, isAdmin, isOthers, showOpfor]);

  // Otherwise the package chosen before it would be selected again, ready to be
  // cancelled, when the flight goes away.
  const { selectedPackage } = useAppSelector(selectUi);
  const selection = useAppSelector(selectSelection);
  const owner = selection.flight && selection.package?.id;
  useEffect(() => {
    if (owner && owner !== selectedPackage) {
      dispatch(packageSelected(owner));
    }
  }, [dispatch, owner, selectedPackage]);
}

function NoCampaign() {
  const host = useHost();
  const open = useOpenScreen();
  const state = useAppSelector(selectHost);
  const isRed = useAppSelector(selectIsRedSide);
  const ending = state?.ending ?? null;
  // It is told from Blue's side.
  const won = (ending === "win") !== isRed;
  return (
    <main className="page no-campaign">
      {ending !== null && (
        <>
          <h1>{won ? "Victory!" : "Defeat"}</h1>
          <p>
            {won ? "You have won the campaign." : "You have lost the campaign."}
          </p>
          <div className="actions">
            <button onClick={() => open("debriefing")}>Last debriefing</button>
          </div>
        </>
      )}
      {ending === null && <h1>No campaign is open</h1>}
      {host ? (
        <div className="actions">
          <button className="go" disabled={host.busy} onClick={host.newGame}>
            New game
          </button>
          <button onClick={host.open}>Open a campaign</button>
        </div>
      ) : (
        <p>The next one will appear here as soon as the host opens it.</p>
      )}
    </main>
  );
}

export default function Shell() {
  useFollowSelection();
  useFollowMission();
  useShortcuts();
  const isAdmin = useAppSelector(selectCan("administer"));
  const { page, layersOpen } = useAppSelector(selectUi);
  const checked = useAppSelector(selectCampaignChecked);
  const overview = useAppSelector(selectOverview);
  const isLive = useIsLive();
  const noCampaign = checked && overview === null;
  const covered = page !== "mission" || noCampaign;

  return (
    <div className="shell">
      <Header />
      <HostNotice />
      <StatusRow />
      <div className="shell-body">
        <div
          className={`work ${layersOpen ? "" : "no-layers"} ${
            covered ? "covered" : ""
          }`}
        >
          <div className="ato-column">
            {isAdmin && (
              <Panel title="ATO" icon="aircraft" className="ato">
                <OpforToggle />
              </Panel>
            )}
            <PackagesPanel />
            <FlightsPanel />
          </div>
          <main className="map-frame">
            <LiberationMap />
            <ToolStrip />
            <LiveBar />
          </main>
          <LayersPanel />
          {isLive ? <LossesPanel /> : <InfoPanel />}
        </div>
        {page === "mission" && noCampaign ? <NoCampaign /> : <CurrentPage />}
      </div>
      <StatusBar />
      <Screens />
      <NewGame />
    </div>
  );
}
