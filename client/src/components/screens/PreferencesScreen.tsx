import {
  Preferences,
  useGetPreferencesQuery,
  usePickFolderMutation,
  useSetPreferencesMutation,
} from "../../api/liberationApi";
import Dialog from "./Dialog";
import { Check, Field, NumberInput, TextInput } from "./fields";
import { useState } from "react";

function Folder(props: {
  label: string;
  value: string;
  hint: string;
  onChange: (folder: string) => void;
}) {
  const [pick, { isLoading }] = usePickFolderMutation();
  return (
    <div className="field">
      <span>{props.label}</span>
      <span className="joined">
        <TextInput
          label={props.label}
          value={props.value}
          onCommit={props.onChange}
        />
        <button
          disabled={isLoading}
          onClick={async () => {
            const result = await pick({
              pickFolderRequest: { title: props.label, current: props.value },
            });
            if ("data" in result && result.data) {
              props.onChange(result.data);
            }
          }}
        >
          Browse
        </button>
      </span>
      <span className="hint">{props.hint}</span>
    </div>
  );
}

/** How the app is set up on this PC. Only its own window can change it. */
export default function PreferencesScreen(props: { onClose: () => void }) {
  const { data, isFetching, isError } = useGetPreferencesQuery(undefined, {
    refetchOnMountOrArgChange: true,
  });
  const [changes, setChanges] = useState<Partial<Preferences>>({});
  const [withoutDcs, setWithoutDcs] = useState(false);
  const [save, { isLoading }] = useSetPreferencesMutation();
  const change = (changed: Partial<Preferences>) =>
    setChanges((before) => ({ ...before, ...changed }));
  const shown = data && !isFetching ? { ...data, ...changes } : undefined;
  return (
    <Dialog
      title="Preferences"
      label="Preferences"
      onClose={props.onClose}
      footer={
        <>
          <button onClick={props.onClose}>Cancel</button>
          <button
            className="go"
            disabled={shown === undefined || isLoading}
            onClick={async () => {
              if (shown === undefined) {
                return;
              }
              const result = await save({
                preferencesRequest: { ...shown, without_dcs: withoutDcs },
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
      {shown === undefined ? (
        <p>{isError ? "The preferences can't be shown." : "Loading..."}</p>
      ) : (
        <div className="stack">
          <Folder
            label="DCS saved games folder"
            value={shown.saved_game_dir}
            hint="Missions, saves and custom loadouts are kept here."
            onChange={(saved_game_dir) => change({ saved_game_dir })}
          />
          <Folder
            label="DCS installation folder"
            value={shown.install_dir}
            hint="Its MissionScripting.lua is changed while the app is open, so that missions can report their results."
            onChange={(install_dir) => change({ install_dir })}
          />
          <Check checked={withoutDcs} onChange={setWithoutDcs}>
            DCS isn&apos;t installed on this PC
          </Check>
          <Check
            checked={shown.prefer_liberation_payloads}
            onChange={(prefer_liberation_payloads) =>
              change({ prefer_liberation_payloads })
            }
          >
            Prefer the app&apos;s loadouts to my own
          </Check>
          <Check
            checked={shown.setup_on_every_start}
            onChange={(setup_on_every_start) =>
              change({ setup_on_every_start })
            }
          >
            Show the first start window every time
          </Check>
          <Field label="Port of the web interface">
            <NumberInput
              value={shown.server_port}
              min={1}
              max={65535}
              onCommit={(port) => change({ server_port: Math.round(port) })}
            />
          </Field>
          <p className="hint">Changes are used after the next start.</p>
        </div>
      )}
    </Dialog>
  );
}
