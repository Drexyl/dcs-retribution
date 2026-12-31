import {
  CampaignSettings,
  ChangeSettingRequest,
  Setting,
} from "../../api/liberationApi";
import { Check, NumberInput, Select, TextInput, same } from "./fields";
import { ReactNode, useState } from "react";

type Change = (change: ChangeSettingRequest) => void;

function SettingControl(props: {
  setting: Setting;
  onChange: (value: Setting["value"]) => void;
}) {
  const { setting, onChange } = props;
  const { label, value } = setting;
  switch (setting.kind) {
    case "boolean":
      return (
        <input
          type="checkbox"
          aria-label={label}
          checked={value === true}
          onChange={(e) => onChange(e.target.checked)}
        />
      );
    case "choice":
      return (
        <Select
          label={label}
          value={String(value)}
          options={same(setting.choices)}
          onChange={onChange}
        />
      );
    case "text":
      return (
        <TextInput label={label} value={String(value)} onCommit={onChange} />
      );
    default:
      return (
        <span className="row">
          <NumberInput
            label={label}
            value={Number(value)}
            min={setting.min ?? undefined}
            max={setting.max ?? undefined}
            step={setting.step ?? undefined}
            onCommit={(number) =>
              onChange(setting.kind === "decimal" ? number : Math.round(number))
            }
          />
          {setting.kind === "minutes" && "minutes"}
        </span>
      );
  }
}

function SettingRow(props: {
  setting: Setting;
  onChange: (value: Setting["value"]) => void;
}) {
  const { setting } = props;
  return (
    <li title={setting.tooltip ?? undefined}>
      <span>
        {setting.label}
        {setting.detail && <span className="hint block">{setting.detail}</span>}
      </span>
      <SettingControl {...props} />
    </li>
  );
}

const PLUGINS = "Plugins";
const CHEATS = "Cheats";

/** Every setting of a campaign. The caller decides which campaign it is. */
export default function SettingsEditor(props: {
  settings: CampaignSettings;
  busy: boolean;
  onChange: Change;
  // More cheats, for a campaign that is being played.
  cheats?: ReactNode;
}) {
  const { settings, onChange } = props;
  const [page, setPage] = useState(settings.pages[0]?.title ?? CHEATS);
  const [search, setSearch] = useState("");
  const wanted = search.trim().toLowerCase();
  const matches = (s: Setting) =>
    `${s.label} ${s.detail ?? ""}`.toLowerCase().includes(wanted);
  const rows = (items: Setting[], plugin = false) => (
    <ul className="item-list">
      {items.map((setting) => (
        <SettingRow
          key={setting.id}
          setting={setting}
          onChange={(value) => onChange({ id: setting.id, value, plugin })}
        />
      ))}
    </ul>
  );
  const plugins = settings.plugins.filter(
    (p) =>
      wanted === "" ||
      p.name.toLowerCase().includes(wanted) ||
      p.options.some(matches),
  );
  const pages = [...settings.pages.map((p) => p.title), PLUGINS, CHEATS];
  const shows = (title: string) => (wanted === "" ? page === title : true);
  return (
    <div className="settings-editor">
      <nav aria-label="Settings pages">
        <input
          type="search"
          aria-label="Search the settings"
          placeholder="Search"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        <ul className="list">
          {pages.map((title) => (
            <li key={title}>
              <button
                aria-pressed={wanted === "" && page === title}
                onClick={() => {
                  setSearch("");
                  setPage(title);
                }}
              >
                {title}
              </button>
            </li>
          ))}
        </ul>
      </nav>
      <div aria-busy={props.busy}>
        {settings.pages
          .filter((p) => shows(p.title))
          .flatMap((p) =>
            p.sections.map((section) => {
              const shown =
                wanted === ""
                  ? section.settings
                  : section.settings.filter(matches);
              return (
                shown.length > 0 && (
                  <section key={`${p.title} ${section.title}`}>
                    <h2>{section.title}</h2>
                    {rows(shown)}
                  </section>
                )
              );
            }),
          )}
        {shows(PLUGINS) &&
          plugins.map((plugin) => (
            <section key={plugin.id}>
              <h2>
                <Check
                  checked={plugin.enabled}
                  onChange={(value) =>
                    onChange({ id: plugin.id, value, plugin: true })
                  }
                >
                  {plugin.name}
                </Check>
              </h2>
              {plugin.description && (
                <p className="hint">{plugin.description}</p>
              )}
              {plugin.enabled && rows(plugin.options, true)}
            </section>
          ))}
        {shows(CHEATS) && (
          <section>
            {settings.cheats.some((c) => wanted === "" || matches(c)) && (
              <h2>Cheats</h2>
            )}
            {rows(settings.cheats.filter((c) => wanted === "" || matches(c)))}
            {wanted === "" && props.cheats}
          </section>
        )}
      </div>
    </div>
  );
}
