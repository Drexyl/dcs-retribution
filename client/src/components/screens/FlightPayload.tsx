import {
  AircraftProperty,
  CarriedWeapon,
  FlightSupplies,
  useBackUpLoadoutsMutation,
  useSaveLoadoutMutation,
} from "../../api/liberationApi";
import { selectCan } from "../../api/sessionSlice";
import { useAppSelector } from "../../app/hooks";
import Dialog from "./Dialog";
import WeaponSettings from "./WeaponSettings";
import { Check, Field, NumberInput, Select, TextInput, same } from "./fields";
import { FlightTools } from "./useFlightEditor";
import { useState } from "react";

const LBS_PER_KG = 2.20462;
const LOADOUT_HELP =
  "https://github.com/dcs-retribution/dcs-retribution/wiki/Custom-Loadouts";

function Property(props: {
  property: AircraftProperty;
  // Undefined for the default.
  value: any;
  disabled: boolean;
  onChange: (value: any) => void;
}) {
  const { property, disabled, onChange } = props;
  const value = props.value ?? property.default;
  if (property.control === "checkbox") {
    return (
      <Check checked={Boolean(value)} disabled={disabled} onChange={onChange}>
        {property.label}
      </Check>
    );
  }
  let control;
  if (property.control === "comboList") {
    control = (
      <Select
        label={property.label}
        value={String(property.choices.findIndex((c) => c.value === value))}
        options={property.choices.map((c, i) => [String(i), c.label])}
        disabled={disabled}
        onChange={(index) => onChange(property.choices[Number(index)]?.value)}
      />
    );
  } else if (property.control === "editbox") {
    control = (
      <TextInput
        label={property.label}
        value={String(value ?? "")}
        disabled={disabled}
        onCommit={onChange}
      />
    );
  } else {
    control = (
      <NumberInput
        label={property.label}
        value={Number(value ?? 0)}
        min={property.minimum ?? undefined}
        max={property.maximum ?? undefined}
        disabled={disabled}
        onCommit={onChange}
      />
    );
  }
  return (
    <div className="field">
      <span>{property.label}</span>
      {control}
    </div>
  );
}

function Supplies({ supplies: s }: { supplies: FlightSupplies }) {
  const rows = [
    ["Fuel", s.fuel_needed, s.fuel_available, " t"],
    ["Munitions", s.munitions_needed, s.munitions_available, " t"],
    ...s.weapons.map((w) => [w.name, w.needed, w.available, ""] as const),
  ] as const;
  const amount = (n: number, unit: string) =>
    (unit ? n.toFixed(1) : String(n)) + unit;
  return (
    <>
      <h2>Supplies at {s.base}</h2>
      <ul className="item-list">
        {rows
          .filter(([, needed]) => needed > 0)
          .map(([name, needed, available, unit]) => (
            <li key={name}>
              <span>{name}</span>
              <span className={needed > available + 0.01 ? "warn" : "muted"}>
                {amount(needed, unit)} of {amount(available, unit)} left
              </span>
            </li>
          ))}
      </ul>
    </>
  );
}

function SaveLoadout(props: { tools: FlightTools; member: number }) {
  const { flight, edits } = props.tools;
  const [save] = useSaveLoadoutMutation();
  const [backUp] = useBackUpLoadoutsMutation();
  const [name, setName] = useState<string | null>(null);
  const [done, setDone] = useState("");
  return (
    <div className="row">
      <button onClick={() => setName("Retribution " + flight.task)}>
        Save loadout
      </button>
      <button
        onClick={async () => {
          const result = await edits.run((revision) =>
            backUp({ flightId: flight.id, "if-match": revision }),
          );
          if ("data" in result) {
            setDone(
              result.data.path
                ? `Copied to ${result.data.path}`
                : "There are no saved loadouts for this aircraft.",
            );
          }
        }}
      >
        Back up saved loadouts
      </button>
      {done && <span role="status">{done}</span>}
      {name !== null && (
        <Dialog
          title="Save loadout"
          label="Save loadout"
          onClose={() => setName(null)}
          footer={
            <>
              <button onClick={() => setName(null)}>Cancel</button>
              <button
                className="go"
                disabled={!name.trim()}
                onClick={async () => {
                  setName(null);
                  const result = await edits.run((revision) =>
                    save({
                      flightId: flight.id,
                      member: props.member,
                      "if-match": revision,
                      saveLoadoutRequest: { name },
                    }),
                  );
                  if ("data" in result) {
                    setDone(`Saved to ${result.data.path}`);
                  }
                }}
              >
                Save
              </button>
            </>
          }
        >
          <p>
            It is added to the DCS mission editor's loadouts for this aircraft.
            One with the same name is replaced.
          </p>
          <Field label="Name">
            <input value={name} onChange={(e) => setName(e.target.value)} />
          </Field>
        </Dialog>
      )}
    </div>
  );
}

export default function FlightPayload(tools: FlightTools) {
  const { flight, options, locked, edit, editMember } = tools;
  const isAdmin = useAppSelector(selectCan("administer"));
  const [chosen, setChosen] = useState(0);
  const [configuring, setConfiguring] = useState<CarriedWeapon | null>(null);
  // Counted, so that the slider goes back if the change is refused.
  const [fuelEdits, setFuelEdits] = useState(0);
  const index = Math.min(chosen, flight.members.length - 1);
  const member = flight.members[index];
  if (!member) {
    return null;
  }
  // The rest of the flight follows the first aircraft.
  const loadoutLocked = locked || (flight.same_loadout && index > 0);
  const liveryLocked = locked || (flight.same_livery && index > 0);
  const isPlayer = member.pilot?.player ?? false;
  const mixed =
    !flight.same_loadout && flight.members.some((m) => !m.pilot?.player);
  const pounds = Math.round(flight.fuel_kg * LBS_PER_KG);
  const maxPounds = Math.floor(options.max_fuel_kg * LBS_PER_KG);
  const setFuel = async (lbs: number) => {
    await edit({ fuel_kg: Math.min(options.max_fuel_kg, lbs / LBS_PER_KG) });
    setFuelEdits((n) => n + 1);
  };
  const livery = member.use_livery_set ? "set" : `id:${member.livery ?? ""}`;

  return (
    <>
      <div className="row">
        <Field label="Aircraft">
          <Select
            value={String(index)}
            options={flight.members.map((m, i) => [
              String(i),
              `${i + 1}: ${m.pilot?.name ?? "No pilot"}`,
            ])}
            onChange={(value) => setChosen(Number(value))}
          />
        </Field>
        <Check
          checked={flight.same_loadout}
          disabled={locked}
          onChange={(same_loadout) => edit({ same_loadout })}
        >
          Same loadout for all
        </Check>
        <Check
          checked={flight.same_livery}
          disabled={locked}
          onChange={(same_livery) => edit({ same_livery })}
        >
          Same livery for all
        </Check>
      </div>
      {mixed && (
        <p className="warn">
          AI aircraft in one flight should carry the same loadout, or they may
          not attack properly.
        </p>
      )}

      {flight.supplies && <Supplies supplies={flight.supplies} />}

      <h2>Loadout</h2>
      <div className="fields">
        <Field label="Stored loadout">
          <Select
            value={member.custom_loadout ? "" : member.loadout}
            options={[
              ...(member.custom_loadout ? [["", "Custom"] as const] : []),
              ...same(options.loadouts.map((l) => l.name)),
            ]}
            disabled={loadoutLocked || options.loadouts.length === 0}
            onChange={(loadout) => loadout && editMember(index, { loadout })}
          />
        </Field>
        <div className="field">
          <span>Weapons</span>
          <Check
            checked={member.custom_loadout}
            disabled={loadoutLocked}
            onChange={(custom_loadout) => editMember(index, { custom_loadout })}
          >
            Custom loadout
          </Check>
        </div>
      </div>
      <div className="pylons">
        {member.weapons.map((carried) => {
          const weapons =
            options.pylons.find((p) => p.number === carried.pylon)?.weapons ??
            [];
          const known = weapons.some((w) => w.clsid === carried.clsid);
          return (
            <div key={carried.pylon} className="pylon">
              <span className="muted">{carried.pylon}</span>
              <Select
                label={`Pylon ${carried.pylon}`}
                value={carried.clsid ?? ""}
                options={[
                  ["", "Empty"],
                  ...(carried.clsid && !known
                    ? [[carried.clsid, carried.name] as const]
                    : []),
                  ...weapons.map((w) => [w.clsid, w.name] as const),
                ]}
                disabled={loadoutLocked}
                onChange={(clsid) =>
                  editMember(index, {
                    pylons: { [carried.pylon]: clsid || null },
                  })
                }
              />
              {carried.configurable && (
                <button
                  className="small"
                  onClick={() => setConfiguring(carried)}
                  aria-label={`Settings for pylon ${carried.pylon}`}
                >
                  Settings
                </button>
              )}
            </div>
          );
        })}
      </div>
      <p className="row">
        <a href={LOADOUT_HELP} target="_blank" rel="noreferrer">
          How to create your own default loadout
        </a>
      </p>
      {isAdmin && <SaveLoadout tools={tools} member={index} />}

      <h2>Fuel</h2>
      <div className="row">
        <input
          type="range"
          aria-label="Fuel"
          key={`${pounds}.${fuelEdits}`}
          min={0}
          max={maxPounds}
          defaultValue={pounds}
          disabled={locked}
          onMouseUp={(e) => setFuel(Number(e.currentTarget.value))}
          onTouchEnd={(e) => setFuel(Number(e.currentTarget.value))}
          onKeyUp={(e) => {
            const lbs = Number(e.currentTarget.value);
            if (lbs !== pounds) {
              setFuel(lbs);
            }
          }}
        />
        <NumberInput
          label="Fuel in pounds"
          value={pounds}
          min={0}
          max={maxPounds}
          disabled={locked}
          onCommit={setFuel}
        />
        <span className="muted">lbs of {maxPounds} for each aircraft</span>
      </div>

      {(options.liveries.length > 0 || options.has_livery_set) && (
        <>
          <h2>Livery</h2>
          <Select
            label="Livery"
            value={livery}
            options={[
              ["id:", "Squadron's own"],
              ...(options.has_livery_set
                ? [["set", "Squadron's set"] as const]
                : []),
              ...options.liveries.map((l) => [`id:${l.id}`, l.name] as const),
            ]}
            disabled={liveryLocked}
            onChange={(value) =>
              editMember(index, {
                livery: {
                  livery: value === "set" ? null : value.slice(3) || null,
                  use_livery_set: value === "set",
                },
              })
            }
          />
          {options.has_livery_overrides && (
            <p className="hint">
              Liveries set for certain tasks take the place of the squadron's
              own.
            </p>
          )}
        </>
      )}

      {isPlayer && (
        <>
          <h2>Laser codes</h2>
          <div className="fields">
            <Check
              checked={member.own_laser_code !== null}
              disabled={locked}
              onChange={(own_laser_code) =>
                editMember(index, { own_laser_code })
              }
            >
              Own code for the targeting pod
              {member.own_laser_code !== null && ` (${member.own_laser_code})`}
            </Check>
            <Field label="Weapons' code">
              <Select
                value={String(member.weapon_laser_code ?? "")}
                options={[
                  ["", "Default (1688)"],
                  ...member.laser_codes.map(
                    (c) => [String(c.code), c.label] as const,
                  ),
                ]}
                disabled={locked}
                onChange={(code) =>
                  editMember(index, {
                    weapon_laser_code: code === "" ? null : Number(code),
                  })
                }
              />
            </Field>
          </div>
        </>
      )}

      {options.properties.length > 0 && (
        <>
          <h2>Aircraft options</h2>
          <div className="fields">
            {options.properties.map((property) => (
              <Property
                key={property.id}
                property={property}
                value={member.properties[property.id]}
                disabled={locked}
                onChange={(value) =>
                  editMember(index, { properties: { [property.id]: value } })
                }
              />
            ))}
          </div>
        </>
      )}
      {configuring && (
        <WeaponSettings
          tools={tools}
          member={index}
          pylon={configuring.pylon}
          weapon={configuring.name}
          locked={loadoutLocked}
          onClose={() => setConfiguring(null)}
        />
      )}
    </>
  );
}
