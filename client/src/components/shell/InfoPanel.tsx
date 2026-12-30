import { selectMessages } from "../../api/campaignSlice";
import { useAppSelector } from "../../app/hooks";
import Panel from "./Panel";
import { timestamp } from "./format";

/** What happened, newest first. */
export default function InfoPanel() {
  const messages = useAppSelector(selectMessages);
  return (
    <Panel title="Info Panel" icon="document" className="info">
      <ol className="messages" tabIndex={0} aria-label="Messages">
        {messages.map((message, index) => (
          // Counted from the oldest, so new ones don't change the others' keys.
          <li key={messages.length - index}>
            <span className="muted">
              {message.time && `[${timestamp(message.time)}]`}[{message.turn}]
            </span>{" "}
            {message.title}
            {message.text && <span className="muted"> {message.text}</span>}
          </li>
        ))}
        {messages.length === 0 && <li className="empty">No messages yet.</li>}
      </ol>
    </Panel>
  );
}
