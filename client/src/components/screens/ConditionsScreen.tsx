import { selectOverview } from "../../api/campaignSlice";
import {
  Conditions,
  Limits,
  WeatherChoice,
  WeatherKind,
  useGetConditionsQuery,
  useSetConditionsMutation,
} from "../../api/liberationApi";
import { useAppSelector } from "../../app/hooks";
import Dialog, { Confirm } from "./Dialog";
import { Field, NumberInput, Select, named, same } from "./fields";
import { useState } from "react";

const within = (value: number, limits: Limits) =>
  Math.min(limits.max, Math.max(limits.min, value));

function Editor(props: { conditions: Conditions; onClose: () => void }) {
  const { conditions } = props;
  const turn = useAppSelector(selectOverview)?.turn ?? 0;
  const [day, setDay] = useState(conditions.start.slice(0, 10));
  const [time, setTime] = useState(conditions.start.slice(11, 19));
  const [weather, setWeather] = useState(conditions.weather);
  const [apply, { isLoading }] = useSetConditionsMutation();
  const [confirming, setConfirming] = useState(false);
  const clock = time.length === 5 ? `${time}:00` : time;
  const start = `${day}T${clock}`;
  const send = async () => {
    const result = await apply({ conditionsRequest: { turn, start, weather } });
    if (!("error" in result)) {
      props.onClose();
    }
  };
  const change = (changes: Partial<WeatherChoice>) =>
    setWeather({ ...weather, ...changes });
  const preset = conditions.presets.find((p) => p.id === weather.preset);
  const base = preset?.base ?? conditions.base;
  const presetsFit = conditions.kinds_with_presets.includes(weather.kind);
  const number = (
    label: string,
    key: "base" | "thickness" | "density",
    limits: Limits,
  ) => (
    <Field label={label} hint={`${limits.min} to ${limits.max}`}>
      <NumberInput
        value={weather[key]}
        min={limits.min}
        max={limits.max}
        onCommit={(value) => change({ [key]: Math.round(value) })}
      />
    </Field>
  );
  return (
    <Dialog
      title="Time and weather"
      label="Time and weather"
      onClose={props.onClose}
      footer={
        <>
          <button onClick={props.onClose}>Cancel</button>
          <button
            className="go"
            disabled={isLoading || day === "" || time === ""}
            onClick={() =>
              start === conditions.start.slice(0, 19)
                ? send()
                : setConfirming(true)
            }
          >
            Apply
          </button>
        </>
      }
    >
      <div className="fields">
        <Field label="Date">
          <input
            type="date"
            value={day}
            onChange={(e) => setDay(e.target.value)}
          />
        </Field>
        <Field label="Local time">
          <input
            type="time"
            step={1}
            value={time}
            onChange={(e) => setTime(e.target.value)}
          />
        </Field>
        <Field label="Weather">
          <Select
            value={weather.kind}
            options={same(conditions.kinds)}
            onChange={(value) => {
              const kind = value as WeatherKind;
              if (conditions.kinds_with_presets.includes(kind)) {
                change({ kind });
              } else {
                change({
                  kind,
                  preset: null,
                  base: within(weather.base, conditions.base),
                });
              }
            }}
          />
        </Field>
        {presetsFit && (
          <Field label="Clouds">
            <Select
              value={weather.preset ?? ""}
              options={[["", "Custom"], ...named(conditions.presets)]}
              onChange={(id) => {
                const chosen = conditions.presets.find((p) => p.id === id);
                change({
                  preset: chosen?.id ?? null,
                  base: within(weather.base, chosen?.base ?? conditions.base),
                  thickness: within(weather.thickness, conditions.thickness),
                });
              }}
            />
          </Field>
        )}
        {number("Cloud base (m)", "base", base)}
        {!preset && (
          <>
            {number("Cloud thickness (m)", "thickness", conditions.thickness)}
            {number("Cloud density", "density", conditions.density)}
            <Field label="Precipitation">
              <Select
                value={weather.precipitation}
                options={same(conditions.precipitations)}
                onChange={(precipitation) => change({ precipitation })}
              />
            </Field>
          </>
        )}
      </div>
      {confirming && (
        <Confirm
          title="Change the time?"
          action="Change the time"
          onCancel={() => setConfirming(false)}
          onConfirm={send}
        >
          <p>
            This turn is prepared again for the new time. All packages of both
            sides are deleted, and then planned again for the sides that the AI
            plans for.
          </p>
        </Confirm>
      )}
    </Dialog>
  );
}

export default function ConditionsScreen(props: { onClose: () => void }) {
  const { data, isFetching, isError } = useGetConditionsQuery(undefined, {
    refetchOnMountOrArgChange: true,
  });
  // What is being edited must not change under the user.
  const [opened, setOpened] = useState<Conditions | null>(null);
  if (opened === null) {
    if (data !== undefined && !isFetching) {
      setOpened(data);
    }
    return (
      <Dialog
        title="Time and weather"
        label="Time and weather"
        onClose={props.onClose}
      >
        <p>{isError ? "The weather can't be shown." : "Loading..."}</p>
      </Dialog>
    );
  }
  return <Editor conditions={opened} onClose={props.onClose} />;
}
