import {
  FlightEditRequest,
  FlightEditor,
  FlightOptions,
  MemberEditRequest,
  useEditFlightMemberMutation,
  useEditFlightMutation,
  useGetFlightEditorQuery,
  useGetFlightOptionsQuery,
} from "../../api/liberationApi";
import { selectCan } from "../../api/sessionSlice";
import { useAppSelector } from "../../app/hooks";
import useEdits, { Edits } from "./useEdits";

export interface FlightTools {
  flight: FlightEditor;
  options: FlightOptions;
  // Nothing can be changed by those who may only look, or once it has started.
  locked: boolean;
  edits: Edits;
  edit: (changes: FlightEditRequest) => void;
  editMember: (index: number, changes: MemberEditRequest) => void;
}

export default function useFlightEditor(flightId: string): {
  tools: FlightTools | null;
  gone: boolean;
} {
  const mayPlan = useAppSelector(selectCan("plan_missions"));
  const query = useGetFlightEditorQuery({ flightId });
  const options = useGetFlightOptionsQuery({ flightId });
  const edits = useEdits(query.data, query.refetch);
  const [editFlight] = useEditFlightMutation();
  const [editMember] = useEditFlightMemberMutation();
  if (query.isError || options.isError) {
    return { tools: null, gone: true };
  }
  if (!query.data || !options.data) {
    return { tools: null, gone: false };
  }
  return {
    gone: false,
    tools: {
      flight: query.data,
      options: options.data,
      locked: !mayPlan || !query.data.editable,
      edits,
      edit: (flightEditRequest) => {
        edits.run((revision) =>
          editFlight({ flightId, "if-match": revision, flightEditRequest }),
        );
      },
      editMember: (member, memberEditRequest) => {
        edits.run((revision) =>
          editMember({
            flightId,
            member,
            "if-match": revision,
            memberEditRequest,
          }),
        );
      },
    },
  };
}
