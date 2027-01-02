import Panel from "../shell/Panel";
import useLive from "./useLive";
import { duration, nameOf } from "./words";

// Long missions lose hundreds.
const MAX_SHOWN = 200;

/** What was lost in the mission so far, newest first. */
export default function LossesPanel() {
  const live = useLive();
  const losses = live?.losses ?? [];
  return (
    <Panel title="Losses in this mission" icon="document" className="info">
      <ol className="messages" tabIndex={0} aria-label="Losses">
        {losses
          .slice(-MAX_SHOWN)
          .reverse()
          .map((loss) => (
            <li key={loss.id}>
              <span className="muted">[{duration(loss.time)}]</span>{" "}
              <span className={`side ${loss.side}`}>{loss.side}</span>{" "}
              {nameOf(loss)}
              {loss.label && loss.label !== loss.type && (
                <span className="muted"> {loss.label}</span>
              )}
              {loss.killer && ` destroyed by ${loss.killer}`}
            </li>
          ))}
        {losses.length === 0 && (
          <li className="empty">
            {live
              ? "Nothing has been lost yet, as far as we know."
              : "There is no live data."}
          </li>
        )}
      </ol>
    </Panel>
  );
}
