import {
  selectCampaignChecked,
  selectOverview,
  selectPackages,
  selectSelection,
} from "../../api/campaignSlice";
import { selectSelectedFlightId } from "../../api/flightsSlice";
import { useShowAtoMutation } from "../../api/liberationApi";
import { selectCan, selectControlsDesktop } from "../../api/sessionSlice";
import { opforShown, packageSelected, selectUi } from "../../api/uiSlice";
import { useAppDispatch, useAppSelector } from "../../app/hooks";
import LiberationMap from "../liberationmap";
import { FlightsPanel, OpforToggle, PackagesPanel } from "./AtoPanels";
import Header from "./Header";
import InfoPanel from "./InfoPanel";
import { LayersPanel, ToolStrip } from "./MapPanels";
import CurrentPage from "./Pages";
import Panel from "./Panel";
import StatusBar from "./StatusBar";
import StatusRow from "./StatusRow";
import "./shell.css";
import useDesktop from "./useDesktop";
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

/** The app's dialogs plan for the side whose packages are listed. */
function useTellQtWhichSide() {
  const inAppWindow = useAppSelector(selectControlsDesktop);
  const { showOpfor } = useAppSelector(selectUi);
  const [showAto] = useShowAtoMutation();
  useEffect(() => {
    if (inAppWindow) {
      showAto({ showAtoRequest: { side: showOpfor ? "Red" : "Blue" } });
    }
  }, [showAto, inAppWindow, showOpfor]);
}

function NoCampaign() {
  const desktop = useDesktop();
  return (
    <main className="page no-campaign">
      <h1>No campaign is open</h1>
      {desktop ? (
        <div className="actions">
          <button className="go" onClick={() => desktop.run("new_game")}>
            New game
          </button>
          <button onClick={() => desktop.run("open")}>Open a campaign</button>
        </div>
      ) : (
        <p>It will appear here as soon as the host opens one.</p>
      )}
    </main>
  );
}

export default function Shell() {
  useFollowSelection();
  useTellQtWhichSide();
  const isAdmin = useAppSelector(selectCan("administer"));
  const { page, layersOpen } = useAppSelector(selectUi);
  const checked = useAppSelector(selectCampaignChecked);
  const overview = useAppSelector(selectOverview);
  const noCampaign = checked && overview === null;
  const covered = page !== "mission" || noCampaign;

  return (
    <div className="shell">
      <Header />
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
          </main>
          <LayersPanel />
          <InfoPanel />
        </div>
        {page === "mission" && noCampaign ? <NoCampaign /> : <CurrentPage />}
      </div>
      <StatusBar />
    </div>
  );
}
