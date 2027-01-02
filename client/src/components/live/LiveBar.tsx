import { selectHost } from "../../api/campaignSlice";
import type { LiveMission, Player } from "../../api/liberationApi";
import { selectCan } from "../../api/sessionSlice";
import { isFlown, liveMapClosed, liveMapOpened } from "../../api/uiSlice";
import { useAppDispatch, useAppSelector } from "../../app/hooks";
import { useOpenScreen } from "../shell/useHost";
import useLive, { useIsLive } from "./useLive";
import { clockTime, duration } from "./words";

const lost = (live: LiveMission, side: Player) =>
  live.losses.filter((loss) => loss.side === side).length;

/** What is out of the ordinary, if anything. */
function newsOf(live: LiveMission | null, isOver: boolean): string {
  if (isOver || live?.ended) {
    return "The mission has ended";
  }
  if (live === null) {
    return "Waiting for DCS...";
  }
  return live.silent ? "No news from DCS" : "";
}

const WAITING_HELP =
  "DCS must run on the same PC as this app, with live data switched on in the plugin settings.";

function Numbers({ live }: { live: LiveMission }) {
  return (
    <>
      <span className="clock" title="The time of day in the mission">
        {clockTime(live.clock)}
      </span>
      <span className="muted" title="How long the mission has run">
        {duration(live.time)}
      </span>
      <span>
        Losses: Blue {lost(live, "Blue")}, Red {lost(live, "Red")}
      </span>
    </>
  );
}

/** Lies on the map while a mission is flown, and switches it between plan and mission. */
export default function LiveBar() {
  const dispatch = useAppDispatch();
  const open = useOpenScreen();
  const phase = useAppSelector(selectHost)?.phase;
  const isAdmin = useAppSelector(selectCan("administer"));
  const isLive = useIsLive();
  const live = useLive();
  if (!isFlown(phase)) {
    return null;
  }
  const isOver = phase === "over";
  const news = newsOf(live, isOver);
  return (
    <div
      className={`live-bar ${isLive ? "is-live" : ""}`}
      role="region"
      aria-label="Live mission"
    >
      {isLive ? (
        <>
          <span className={`dot ${news ? "warn" : "ok"}`} />
          {live && <Numbers live={live} />}
          {/* Always there, so that screen readers announce what appears in it. */}
          <strong
            role="status"
            title={live || isOver ? undefined : WAITING_HELP}
          >
            {news}
          </strong>
          <button onClick={() => dispatch(liveMapClosed())}>
            Planning map
          </button>
        </>
      ) : (
        <>
          <span>
            {isOver ? "The mission has ended" : "The mission is being flown"}
          </span>
          <button className="go" onClick={() => dispatch(liveMapOpened())}>
            Go live
          </button>
        </>
      )}
      {isAdmin && (
        <button onClick={() => open("mission")}>Mission status</button>
      )}
    </div>
  );
}
