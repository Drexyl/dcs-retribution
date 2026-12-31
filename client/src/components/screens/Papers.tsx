import { selectOverview } from "../../api/campaignSlice";
import {
  useClearLogsMutation,
  useGetAboutQuery,
  useGetLogsQuery,
  useGetNotesQuery,
  useSetNotesMutation,
} from "../../api/liberationApi";
import { useAppSelector } from "../../app/hooks";
import Dialog from "./Dialog";
import { useState } from "react";

const FRESH = { refetchOnMountOrArgChange: true };

export function NotesScreen(props: { onClose: () => void }) {
  const turn = useAppSelector(selectOverview)?.turn;
  const { data, isFetching } = useGetNotesQuery(undefined, FRESH);
  const [draft, setDraft] = useState<string | null>(null);
  const [save, { isLoading }] = useSetNotesMutation();
  return (
    <Dialog
      title="Notes"
      label="Notes"
      onClose={props.onClose}
      footer={
        <>
          <button onClick={props.onClose}>Cancel</button>
          <button
            className="go"
            disabled={draft === null || isLoading}
            onClick={async () => {
              const result = await save({
                "if-match": String(turn),
                setNotesRequest: {
                  notes: draft ?? "",
                  before: data?.notes ?? "",
                },
              });
              if (!("error" in result)) {
                props.onClose();
              }
            }}
          >
            Save
          </button>
        </>
      }
    >
      <p className="hint">These are printed on the kneeboards.</p>
      <textarea
        aria-label="Notes"
        className="tall"
        disabled={isFetching}
        value={draft ?? data?.notes ?? ""}
        onChange={(e) => setDraft(e.target.value)}
      />
    </Dialog>
  );
}

export function LogsScreen(props: { onClose: () => void }) {
  const { data, isFetching, refetch } = useGetLogsQuery(undefined, FRESH);
  const [clear, { isLoading }] = useClearLogsMutation();
  return (
    <Dialog
      title="Logs"
      label="Logs"
      wide
      onClose={props.onClose}
      footer={
        <>
          <button
            disabled={isLoading}
            onClick={async () => {
              await clear();
              refetch();
            }}
          >
            Clear
          </button>
          <button disabled={isFetching} onClick={() => refetch()}>
            Refresh
          </button>
          <button onClick={props.onClose}>Close</button>
        </>
      }
    >
      <textarea
        aria-label="Logs"
        className="tall log"
        readOnly
        value={data ?? ""}
      />
    </Dialog>
  );
}

export function AboutScreen(props: { onClose: () => void }) {
  const { data: about } = useGetAboutQuery();
  return (
    <Dialog
      title={about ? `${about.app_name} ${about.version}` : "About"}
      label="About"
      onClose={props.onClose}
    >
      {about && (
        <>
          <p>{about.history}</p>
          <p>
            <a href={about.repository} target="_blank" rel="noreferrer">
              Source code
            </a>
          </p>
          <h2>Contributors</h2>
          <p>{about.contributors.join(", ")}</p>
          <h2>Special thanks</h2>
          <ul>
            {about.credits.map((credit) => (
              <li key={`${credit.name} ${credit.reason}`}>
                {credit.url ? (
                  <a href={credit.url} target="_blank" rel="noreferrer">
                    {credit.name}
                  </a>
                ) : (
                  credit.name
                )}
                : {credit.reason}
              </li>
            ))}
          </ul>
        </>
      )}
    </Dialog>
  );
}
