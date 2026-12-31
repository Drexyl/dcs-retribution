import {
  AirWingSetup,
  FlightType,
  SquadronAircraft,
  SquadronPlan,
} from "../../api/liberationApi";
import { Confirm } from "./Dialog";
import LiverySelect from "./LiverySelect";
import {
  Check,
  Field,
  NumberInput,
  Select,
  TextInput,
  named,
  same,
} from "./fields";
import { useState } from "react";

const FERRY: FlightType = "Ferry";

const presetFields = (
  setup: AirWingSetup,
  aircraft: SquadronAircraft,
  name: string | null,
) => {
  const preset = aircraft.presets.find((p) => p.name === name);
  return {
    preset: preset?.name ?? null,
    name: preset?.name ?? "New squadron",
    nickname: preset ? preset.nickname : randomFrom(setup.nicknames),
    livery: preset?.livery ?? null,
    use_livery_set: preset?.has_livery_set ?? false,
    has_livery_set: preset?.has_livery_set ?? false,
    players: aircraft.can_have_players ? (preset?.players ?? []) : [],
  };
};

const randomFrom = (values: string[]) =>
  values[Math.floor(Math.random() * values.length)] ?? null;

/** How many aircraft the squadrons at a base may have, and what fits there. */
function ParkingHint(props: {
  plan: SquadronPlan;
  plans: SquadronPlan[];
  aircraft: SquadronAircraft;
}) {
  const base = props.aircraft.bases.find((b) => b.id === props.plan.base_id);
  if (base === undefined) {
    return null;
  }
  const wanted = props.plans
    .filter((p) => p.base_id === base.id)
    .reduce((sum, p) => sum + p.max_size, 0);
  const crowded =
    wanted > base.parking ||
    (base.fitting !== null &&
      base.fitting !== undefined &&
      props.plan.max_size > base.fitting);
  return (
    <span className={crowded ? "hint warn" : "hint"}>
      All squadrons here need {wanted} of {base.parking} parking places
      {base.fitting !== null &&
        base.fitting !== undefined &&
        `. ${base.fitting} places are large enough for this aircraft`}
    </span>
  );
}

function SquadronForm(props: {
  setup: AirWingSetup;
  aircraft: SquadronAircraft;
  plan: SquadronPlan;
  plans: SquadronPlan[];
  onChange: (changes: Partial<SquadronPlan>) => void;
  onRemove: () => void;
}) {
  const { setup, aircraft, plan, onChange } = props;
  const taken = new Set(
    props.plans
      .filter((p) => p !== plan && p.aircraft === plan.aircraft)
      .map((p) => p.name),
  );
  const presets = aircraft.presets.filter((p) => !taken.has(p.name));
  return (
    <section className="squadron-form panel">
      <div className="fields">
        <Field label="Name">
          <TextInput
            value={plan.name}
            onCommit={(name) => onChange({ name })}
          />
        </Field>
        <div className="field">
          <span>Nickname</span>
          <span className="joined">
            <TextInput
              label="Nickname"
              value={plan.nickname ?? ""}
              onCommit={(nickname) => onChange({ nickname: nickname || null })}
            />
            <button
              className="small"
              onClick={() =>
                onChange({ nickname: randomFrom(setup.nicknames) })
              }
            >
              Random
            </button>
          </span>
        </div>
        <Field label="Base">
          <Select
            value={plan.base_id}
            options={named(aircraft.bases)}
            onChange={(base_id) => onChange({ base_id })}
          />
          <ParkingHint plan={plan} plans={props.plans} aircraft={aircraft} />
        </Field>
        <Field label="Most aircraft">
          <NumberInput
            value={plan.max_size}
            min={0}
            max={setup.max_size}
            step={1}
            onCommit={(n) => onChange({ max_size: Math.round(n) })}
          />
        </Field>
        <Field label="Primary task">
          <Select
            value={plan.primary_task}
            options={same(aircraft.tasks)}
            onChange={(task) => onChange({ primary_task: task as FlightType })}
          />
        </Field>
        <div className="field">
          <span>Livery</span>
          <LiverySelect
            livery={plan.livery ?? null}
            useSet={plan.use_livery_set}
            hasSet={plan.has_livery_set ?? false}
            liveries={aircraft.liveries}
            defaultName="Default"
            onChange={onChange}
          />
        </div>
        {presets.length > 0 && (
          <Field label="Replace with a real squadron">
            <Select
              value=""
              options={[
                ["", "Choose"],
                ...presets.map(
                  (p) =>
                    [
                      p.name,
                      p.nickname ? `${p.name} "${p.nickname}"` : p.name,
                    ] as const,
                ),
              ]}
              onChange={(name) =>
                name &&
                // Its pilots and radio presets come along, so it is a new squadron.
                onChange({ id: null, ...presetFields(setup, aircraft, name) })
              }
            />
          </Field>
        )}
      </div>
      {aircraft.can_have_players && (
        <label className="field">
          <span>Players, one on each line</span>
          <textarea
            rows={Math.max(2, plan.players.length + 1)}
            value={plan.players.join("\n")}
            onChange={(e) => onChange({ players: e.target.value.split("\n") })}
          />
        </label>
      )}
      <details>
        <summary>
          Automatic tasks (
          {aircraft.tasks.filter((t) => plan.auto_tasks.includes(t)).length} of{" "}
          {aircraft.tasks.length})
        </summary>
        <div className="checks">
          {aircraft.tasks
            .filter((task) => task !== FERRY)
            .map((task) => (
              <Check
                key={task}
                checked={plan.auto_tasks.includes(task)}
                onChange={(on) =>
                  onChange({
                    auto_tasks: on
                      ? [...plan.auto_tasks, task]
                      : plan.auto_tasks.filter((t) => t !== task),
                  })
                }
              >
                {task}
              </Check>
            ))}
        </div>
      </details>
      <button className="stop small" onClick={props.onRemove}>
        Remove squadron
      </button>
    </section>
  );
}

function AddSquadron(props: {
  setup: AirWingSetup;
  aircraft: SquadronAircraft;
  plans: SquadronPlan[];
  onAdd: (plan: SquadronPlan) => void;
}) {
  const { setup, aircraft } = props;
  const [preset, setPreset] = useState("");
  const [baseId, setBaseId] = useState("");
  const [task, setTask] = useState("");
  const base = aircraft.bases.find((b) => b.id === baseId) ?? aircraft.bases[0];
  const primary = aircraft.tasks.find((t) => t === task) ?? aircraft.tasks[0];
  const taken = new Set(
    props.plans.filter((p) => p.aircraft === aircraft.id).map((p) => p.name),
  );
  if (!aircraft.can_be_added || !base || !primary) {
    return null;
  }
  return (
    <div className="row add-squadron">
      <Select
        label="Squadron"
        value={preset}
        options={[
          ["", "New squadron"],
          ...same(
            aircraft.presets.map((p) => p.name).filter((n) => !taken.has(n)),
          ),
        ]}
        onChange={setPreset}
      />
      <Select
        label="Primary task"
        value={primary}
        options={same(aircraft.tasks)}
        onChange={setTask}
      />
      <Select
        label="Base"
        value={base.id}
        options={named(aircraft.bases)}
        onChange={setBaseId}
      />
      <button
        className="go"
        onClick={() => {
          props.onAdd({
            id: null,
            aircraft: aircraft.id,
            max_size: setup.default_size,
            primary_task: primary,
            auto_tasks: aircraft.tasks,
            base_id: base.id,
            ...presetFields(setup, aircraft, preset || null),
          });
          setPreset("");
        }}
      >
        Add squadron
      </button>
    </div>
  );
}

/** Puts a side's squadrons together. The caller decides what to do with them. */
export default function AirWingEditor(props: {
  setup: AirWingSetup;
  plans: SquadronPlan[];
  onChange: (change: (plans: SquadronPlan[]) => SquadronPlan[]) => void;
}) {
  const { setup, plans, onChange } = props;
  const [chosen, setChosen] = useState<string | null>(null);
  const [removing, setRemoving] = useState<SquadronPlan | null>(null);
  const shown =
    setup.aircraft.find((a) => a.id === chosen) ??
    setup.aircraft.find((a) => plans.some((p) => p.aircraft === a.id)) ??
    setup.aircraft[0];
  if (shown === undefined) {
    return <p>This faction has no aircraft that can use its bases.</p>;
  }
  const remove = (plan: SquadronPlan) =>
    onChange((all) => all.filter((p) => p !== plan));
  const count = (a: SquadronAircraft) =>
    plans.filter((p) => p.aircraft === a.id).length;
  return (
    <div className="air-wing-editor">
      <ul className="list">
        {setup.aircraft.map((a) => (
          <li key={a.id}>
            <button aria-pressed={a === shown} onClick={() => setChosen(a.id)}>
              {a.name} <span className="muted">{count(a) || ""}</span>
            </button>
          </li>
        ))}
      </ul>
      <div>
        <AddSquadron
          key={shown.id}
          setup={setup}
          aircraft={shown}
          plans={plans}
          onAdd={(plan) => onChange((all) => [...all, plan])}
        />
        {plans.map(
          (plan, index) =>
            plan.aircraft === shown.id && (
              <SquadronForm
                key={plan.id ?? `new-${index}`}
                setup={setup}
                aircraft={shown}
                plan={plan}
                plans={plans}
                onChange={(changes) =>
                  onChange((all) =>
                    all.map((p, i) => (i === index ? { ...p, ...changes } : p)),
                  )
                }
                onRemove={() =>
                  // Aircraft and pilots go with it.
                  setup.in_campaign && plan.id !== null
                    ? setRemoving(plan)
                    : remove(plan)
                }
              />
            ),
        )}
      </div>
      {removing && (
        <Confirm
          title={`Remove ${removing.name}`}
          action="Remove"
          onCancel={() => setRemoving(null)}
          onConfirm={() => remove(removing)}
        >
          <p>Its aircraft and pilots leave the campaign with it.</p>
        </Confirm>
      )}
    </div>
  );
}
