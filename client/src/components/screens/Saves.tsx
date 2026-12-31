import { selectOverview } from "../../api/campaignSlice";
import {
  useListSavesQuery,
  useOpenElsewhereMutation,
  useOpenSaveMutation,
  useSaveCampaignMutation,
  useSaveElsewhereMutation,
} from "../../api/liberationApi";
import { selectControlsDesktop } from "../../api/sessionSlice";
import { useAppSelector } from "../../app/hooks";
import { timestamp } from "../shell/format";
import Dialog, { Confirm } from "./Dialog";
import { Field, TextInput } from "./fields";
import { useState } from "react";

const EXTENSION = /\.(retribution|liberation)$/;

export function OpenScreen(props: { onClose: () => void }) {
  const hasCampaign = useAppSelector(selectOverview) !== null;
  const inAppWindow = useAppSelector(selectControlsDesktop);
  const { data: saves, isError } = useListSavesQuery(undefined, {
    refetchOnMountOrArgChange: true,
  });
  const [open, opening] = useOpenSaveMutation();
  const [openElsewhere, choosing] = useOpenElsewhereMutation();
  const busy = opening.isLoading || choosing.isLoading;
  return (
    <Dialog
      title="Open a campaign"
      label="Open a campaign"
      onClose={props.onClose}
      footer={
        <>
          {inAppWindow && (
            <button
              disabled={busy}
              onClick={async () => {
                const result = await openElsewhere();
                if ("data" in result && result.data) {
                  props.onClose();
                }
              }}
            >
              Look in another folder
            </button>
          )}
          <button onClick={props.onClose}>Cancel</button>
        </>
      }
    >
      {hasCampaign && (
        <p className="warn">
          Anything that isn&apos;t saved in the campaign that is open now will
          be lost.
        </p>
      )}
      {saves === undefined && (
        <p>{isError ? "The saves can't be listed." : "Loading..."}</p>
      )}
      {saves?.length === 0 && <p>There are no saves yet.</p>}
      <ul className="item-list">
        {saves?.map((save) => (
          <li key={save.name}>
            <span>
              {save.name.replace(EXTENSION, "")}
              <span className="hint block">{timestamp(save.modified)}</span>
            </span>
            <button
              className="small"
              aria-label={`Open ${save.name}`}
              disabled={busy}
              onClick={async () => {
                const result = await open({
                  openSaveRequest: { name: save.name },
                });
                if (!("error" in result)) {
                  props.onClose();
                }
              }}
            >
              Open
            </button>
          </li>
        ))}
      </ul>
    </Dialog>
  );
}

export function SaveAsScreen(props: { onClose: () => void }) {
  const inAppWindow = useAppSelector(selectControlsDesktop);
  const { data: saves } = useListSavesQuery(undefined, {
    refetchOnMountOrArgChange: true,
  });
  const [save, saving] = useSaveCampaignMutation();
  const [saveElsewhere, choosing] = useSaveElsewhereMutation();
  const [name, setName] = useState("");
  const [replacing, setReplacing] = useState(false);
  const busy = saving.isLoading || choosing.isLoading;
  const taken = saves?.some(
    (s) => s.name.toLowerCase() === `${name}.retribution`.toLowerCase(),
  );
  const write = async (overwrite: boolean) => {
    const result = await save({ saveRequest: { name, overwrite } });
    if (!("error" in result)) {
      props.onClose();
    }
  };
  return (
    <Dialog
      title="Save as"
      label="Save as"
      onClose={props.onClose}
      footer={
        <>
          {inAppWindow && (
            <button
              disabled={busy}
              onClick={async () => {
                const result = await saveElsewhere();
                if ("data" in result && result.data) {
                  props.onClose();
                }
              }}
            >
              Save in another folder
            </button>
          )}
          <button onClick={props.onClose}>Cancel</button>
          <button
            className="go"
            disabled={busy || name === ""}
            onClick={() => (taken ? setReplacing(true) : write(false))}
          >
            Save
          </button>
        </>
      }
    >
      <Field label="Name">
        <TextInput value={name} onCommit={(text) => setName(text.trim())} />
      </Field>
      {replacing && (
        <Confirm
          title={`Replace ${name}`}
          action="Replace"
          onCancel={() => setReplacing(false)}
          onConfirm={() => write(true)}
        >
          <p>There is already a save with this name.</p>
        </Confirm>
      )}
    </Dialog>
  );
}
