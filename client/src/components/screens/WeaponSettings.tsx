import {
  WeaponSetting,
  useEditWeaponSettingsMutation,
  useGetWeaponSettingsQuery,
} from "../../api/liberationApi";
import Dialog from "./Dialog";
import { NumberInput, Select } from "./fields";
import { FlightTools } from "./useFlightEditor";

export default function WeaponSettings(props: {
  tools: FlightTools;
  member: number;
  pylon: number;
  weapon: string;
  locked: boolean;
  onClose: () => void;
}) {
  const { member, pylon } = props;
  const flightId = props.tools.flight.id;
  const { data } = useGetWeaponSettingsQuery({ flightId, member, pylon });
  const [edit] = useEditWeaponSettingsMutation();
  const change = (values: Record<string, unknown> | null) =>
    props.tools.edits.run((revision) =>
      edit({
        flightId,
        member,
        pylon,
        "if-match": revision,
        weaponSettingsRequest: { values },
      }),
    );
  const control = (setting: WeaponSetting) => {
    const disabled = props.locked || setting.read_only;
    if (setting.control === "comboList") {
      return (
        <Select
          label={setting.label}
          value={String(
            setting.choices.findIndex((c) => c.value === setting.value),
          )}
          options={setting.choices.map((c, i) => [String(i), c.label])}
          disabled={disabled}
          onChange={(index) =>
            change({ [setting.id]: setting.choices[Number(index)]?.value })
          }
        />
      );
    }
    return (
      <NumberInput
        label={setting.label}
        value={setting.value}
        min={setting.minimum ?? undefined}
        max={setting.maximum ?? undefined}
        disabled={disabled}
        onCommit={(value) => change({ [setting.id]: value })}
      />
    );
  };
  return (
    <Dialog
      title={`Pylon ${pylon}: ${props.weapon}`}
      label="Weapon settings"
      onClose={props.onClose}
      footer={
        <>
          {!props.locked && (
            <button onClick={() => change(null)}>Reset to defaults</button>
          )}
          <button onClick={props.onClose}>Close</button>
        </>
      }
    >
      <div className="fields">
        {data?.map((setting) => (
          <div className="field" key={setting.id}>
            <span>
              {setting.label}
              {setting.unit && ` (${setting.unit})`}
            </span>
            {control(setting)}
          </div>
        ))}
      </div>
      {data?.length === 0 && <p>This weapon has no settings.</p>}
    </Dialog>
  );
}
