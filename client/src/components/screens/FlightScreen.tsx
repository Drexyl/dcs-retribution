import { selectCan } from "../../api/sessionSlice";
import { useAppSelector } from "../../app/hooks";
import { HTTP_URL } from "../../api/backend";
import { campaignTime } from "../shell/format";
import Dialog from "./Dialog";
import FlightGeneral from "./FlightGeneral";
import FlightPayload from "./FlightPayload";
import FlightWaypoints from "./FlightWaypoints";
import { Tabs } from "./fields";
import useFlightEditor from "./useFlightEditor";
import { useState } from "react";

const TABS = { general: "General", payload: "Payload", waypoints: "Waypoints" };

export default function FlightScreen(props: {
  id: string;
  onClose: () => void;
}) {
  const [tab, setTab] = useState<keyof typeof TABS>("general");
  const mayPlan = useAppSelector(selectCan("plan_missions"));
  const { tools, gone } = useFlightEditor(props.id);

  if (tools === null) {
    return (
      <Dialog title="Flight" label="Flight" onClose={props.onClose}>
        <p>{gone ? "This flight no longer exists." : "Loading..."}</p>
      </Dialog>
    );
  }
  const { flight } = tools;
  return (
    <Dialog
      title={`${flight.custom_name ?? flight.task}: ${flight.members.length} x ${flight.aircraft}`}
      label="Flight"
      wide
      onClose={props.onClose}
      footer={<button onClick={props.onClose}>Close</button>}
    >
      <div className="flight-row flight-summary">
        {flight.thumbnail && (
          <span className="thumbnail">
            <img
              src={`${HTTP_URL}units/aircraft/${encodeURIComponent(
                flight.thumbnail,
              )}/thumbnail`}
              alt=""
            />
          </span>
        )}
        <span>
          {flight.package}, {flight.squadron}
          <br />
          <span className="muted">
            From {flight.departure} to {flight.arrival}
            {flight.startup_time &&
              `, starts at ${campaignTime(flight.startup_time)}`}
          </span>
        </span>
      </div>
      {mayPlan && !flight.editable && (
        <p className="warn">
          This flight has already started, so it can't be changed.
        </p>
      )}
      <Tabs tabs={TABS} current={tab} onChange={setTab} />
      {tab === "general" && <FlightGeneral {...tools} />}
      {tab === "payload" && <FlightPayload {...tools} />}
      {tab === "waypoints" && <FlightWaypoints {...tools} />}
    </Dialog>
  );
}
