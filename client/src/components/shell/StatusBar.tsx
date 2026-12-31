import {
  selectCampaignChecked,
  selectConnected,
  selectHost,
  selectOverview,
} from "../../api/campaignSlice";
import { useAppSelector } from "../../app/hooks";

export default function StatusBar() {
  const connected = useAppSelector(selectConnected);
  const checked = useAppSelector(selectCampaignChecked);
  const overview = useAppSelector(selectOverview);
  const speed = useAppSelector(selectHost)?.sim_speed ?? 0;

  let state: [string, string];
  if (!connected) {
    state = ["warn", "Connecting…"];
  } else if (!checked) {
    state = ["warn", "Loading…"];
  } else if (overview === null) {
    state = ["idle", "No campaign is open"];
  } else if (overview.in_mission) {
    state = ["warn", "The mission is being flown. Planning is closed."];
  } else if (overview.locked) {
    state = ["warn", overview.locked];
  } else if (speed > 0) {
    state = ["ok", `Simulating at ${speed}x`];
  } else {
    state = ["ok", "Ready"];
  }
  return (
    <footer className="status-bar">
      <span role="status">
        <span className={`dot ${state[0]}`} />
        {state[1]}
      </span>
      <span className="muted">{overview?.campaign}</span>
    </footer>
  );
}
