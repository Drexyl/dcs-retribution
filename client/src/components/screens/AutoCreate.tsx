import {
  AutoTask,
  FlightType,
  useAutoCreatePackageMutation,
  useGetAutoPackageOptionsQuery,
} from "../../api/liberationApi";
import Dialog from "./Dialog";
import { Check, Field, Select, same } from "./fields";
import { Edits } from "./useEdits";
import { useState } from "react";

interface Choice {
  on?: boolean;
  size?: number;
  aircraft?: string;
}

const SIZES = same(["1", "2", "3", "4"]);

export default function AutoCreate(props: {
  packageId: string;
  edits: Edits;
  onClose: () => void;
}) {
  const { data } = useGetAutoPackageOptionsQuery({
    packageId: props.packageId,
  });
  const [create] = useAutoCreatePackageMutation();
  const [chosen, setChosen] = useState<FlightType | null>(null);
  const [choices, setChoices] = useState<Record<string, Choice>>({});

  const primary =
    data?.primary.find((t) => t.task === chosen) ?? data?.primary[0];
  const possible = (task: AutoTask) =>
    task.aircraft.length > 0 && (task.with_cas || primary?.task !== "CAS");
  const change = (key: string, choice: Choice) =>
    setChoices((all) => ({ ...all, [key]: { ...all[key], ...choice } }));
  const request = (key: string, task: AutoTask) => ({
    task: task.task,
    size: choices[key]?.size ?? task.default_size,
    aircraft: choices[key]?.aircraft || null,
  });

  const submit = async () => {
    if (!data || !primary) {
      return;
    }
    const flights = [
      request("primary", primary),
      ...data.support
        .filter((t) => choices[t.task]?.on && possible(t))
        .map((t) => request(t.task, t)),
    ];
    const result = await props.edits.run((revision) =>
      create({
        packageId: props.packageId,
        "if-match": revision,
        autoPackageRequest: { flights },
      }),
    );
    if (!("error" in result)) {
      props.onClose();
    }
  };

  const details = (key: string, task: AutoTask, disabled = false) => (
    <span className="joined">
      <Select
        label={`Number of aircraft for ${task.task}`}
        value={String(choices[key]?.size ?? task.default_size)}
        options={SIZES}
        disabled={disabled}
        onChange={(size) => change(key, { size: Number(size) })}
      />
      <Select
        label={`Aircraft for ${task.task}`}
        value={choices[key]?.aircraft ?? ""}
        options={[["", "Any aircraft"], ...same(task.aircraft)]}
        disabled={disabled}
        onChange={(aircraft) => change(key, { aircraft })}
      />
    </span>
  );

  return (
    <Dialog
      title="Auto-create package"
      label="Auto-create package"
      onClose={props.onClose}
      footer={
        <>
          <button onClick={props.onClose}>Cancel</button>
          <button
            className="go"
            disabled={!primary || props.edits.busy}
            onClick={submit}
          >
            Create
          </button>
        </>
      }
    >
      {data && !primary && <p>Nothing can be planned automatically here.</p>}
      {data && primary && (
        <>
          <Field label="Main task">
            <Select
              value={primary.task}
              options={same(data.primary.map((t) => t.task))}
              onChange={(task) => {
                setChosen(task as FlightType);
                // Those choices were for another task's aircraft and targets.
                setChoices(({ primary: _, ...rest }) => rest);
              }}
            />
          </Field>
          {details("primary", primary)}
          <h2>Support</h2>
          <ul className="item-list">
            {data.support.map((t) => (
              <li key={t.task}>
                <Check
                  checked={(choices[t.task]?.on ?? false) && possible(t)}
                  disabled={!possible(t)}
                  onChange={(on) => change(t.task, { on })}
                >
                  {t.task}
                </Check>
                {details(t.task, t, !choices[t.task]?.on || !possible(t))}
              </li>
            ))}
          </ul>
        </>
      )}
    </Dialog>
  );
}
