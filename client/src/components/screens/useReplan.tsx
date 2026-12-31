import {
  FlightType,
  useChangeFlightTaskMutation,
} from "../../api/liberationApi";
import { Confirm } from "./Dialog";
import { FlightTools } from "./useFlightEditor";
import { useState } from "react";

/** Plans the route again after asking, because the waypoints are replaced. */
export default function useReplan({ flight, edits }: FlightTools) {
  const [task, ask] = useState<FlightType | null>(null);
  const [change] = useChangeFlightTaskMutation();
  return {
    ask: (chosen: FlightType) => ask(chosen),
    dialog: task && (
      <Confirm
        title={
          task === flight.task ? "Plan the route again" : `Change to ${task}`
        }
        action="Plan again"
        onCancel={() => ask(null)}
        onConfirm={() =>
          edits.run((revision) =>
            change({
              flightId: flight.id,
              "if-match": revision,
              changeTaskRequest: { task },
            }),
          )
        }
      >
        <p>
          The waypoints are replaced with new ones, so any changes to them are
          lost. Stored loadouts change to the one for the task.
        </p>
      </Confirm>
    ),
  };
}
