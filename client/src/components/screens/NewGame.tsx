import { selectHost, selectOverview } from "../../api/campaignSlice";
import {
  AirWingSetup,
  Campaign,
  DraftFaction,
  NewGame as Draft,
  NewGameOptions,
  NewGameRequest,
  Player,
  SquadronPlan,
  useBeginNewGameMutation,
  useChangeNewSettingMutation,
  useChooseNewFactionMutation,
  useDiscardNewGameMutation,
  useEditNewFactionMutation,
  useEditNewGameMutation,
  useGenerateNewGameMutation,
  useGetNewAirWingQuery,
  useGetNewGameQuery,
  useGetNewSettingsQuery,
  useListAirWingFilesQuery,
  useListCampaignsQuery,
  useListSettingsFilesQuery,
  useLoadNewAirWingMutation,
  useLoadNewSettingsMutation,
  useReopenNewGameMutation,
  useResetNewSettingsMutation,
  useSaveNewAirWingMutation,
  useSaveNewFactionMutation,
  useSaveNewSettingsMutation,
} from "../../api/liberationApi";
import { HTTP_URL } from "../../api/backend";
import { useAppSelector } from "../../app/hooks";
import AirWingEditor from "./AirWingEditor";
import Dialog, { Confirm } from "./Dialog";
import { FactionUnitsEditor } from "./FactionEditor";
import SavedFiles from "./SavedFiles";
import SettingsEditor from "./SettingsEditor";
import {
  Check,
  Field,
  NumberInput,
  Select,
  Tabs,
  TextInput,
  same,
} from "./fields";
import { useEffect, useMemo, useState } from "react";

const FRESH = { refetchOnMountOrArgChange: true };
const PERFORMANCE = ["Demanding", "Medium", "Light", "Very light"];

type Edit = (change: NewGameRequest) => void;
type Sort = "name" | "map" | "performance";

export function sortCampaigns(campaigns: Campaign[], sort: Sort): Campaign[] {
  const byName = (a: Campaign, b: Campaign) =>
    a.name.toLowerCase() < b.name.toLowerCase() ? -1 : 1;
  return [...campaigns].sort((a, b) => {
    if (sort === "map" && a.map !== b.map) {
      return a.map < b.map ? -1 : 1;
    }
    if (sort === "performance" && a.performance !== b.performance) {
      return b.performance - a.performance;
    }
    return byName(a, b);
  });
}

function CampaignStep(props: { draft: Draft; busy: boolean; edit: Edit }) {
  const { draft, edit } = props;
  const { data: campaigns } = useListCampaignsQuery(undefined, FRESH);
  const [map, setMap] = useState("");
  const [sort, setSort] = useState<Sort>("name");
  const [search, setSearch] = useState("");
  const [incompatible, setIncompatible] = useState(false);
  const maps = useMemo(
    () => Array.from(new Set(campaigns?.map((c) => c.map))).sort(),
    [campaigns],
  );
  if (campaigns === undefined) {
    return <p>Loading...</p>;
  }
  const wanted = search.trim().toLowerCase();
  const shown = sortCampaigns(
    campaigns.filter(
      (c) =>
        (incompatible || c.compatible) &&
        (map === "" || c.map === map) &&
        c.name.toLowerCase().includes(wanted),
    ),
    sort,
  );
  const chosen = campaigns.find((c) => c.id === draft.campaign_id);
  const period = draft.periods.find((p) => p.start === draft.start_date);
  return (
    <>
      <div className="row">
        <input
          type="search"
          aria-label="Search the campaigns"
          placeholder="Search"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        <Select
          label="Map"
          value={map}
          options={[["", "All maps"], ...same(maps)]}
          onChange={setMap}
        />
        <Select
          label="Sort by"
          value={sort}
          options={[
            ["name", "By name"],
            ["map", "By map"],
            ["performance", "Lightest first"],
          ]}
          onChange={(value) => setSort(value as Sort)}
        />
        <Check checked={incompatible} onChange={setIncompatible}>
          Show incompatible campaigns
        </Check>
      </div>
      <div className="campaign-step">
        <ul className="list" aria-label="Campaigns">
          {shown.map((c) => (
            <li key={c.id}>
              <button
                aria-pressed={c.id === draft.campaign_id}
                disabled={props.busy}
                onClick={() =>
                  c.id !== draft.campaign_id && edit({ campaign_id: c.id })
                }
              >
                {c.name}
                {!c.compatible && <span className="warn"> (incompatible)</span>}
              </button>
            </li>
          ))}
        </ul>
        {chosen && (
          <div>
            <img
              className="campaign-picture"
              src={`${HTTP_URL}new-game/campaigns/${encodeURIComponent(
                chosen.id,
              )}/picture`}
              alt=""
            />
            <h2>{chosen.name}</h2>
            <p className="hint">By {chosen.authors}</p>
            {!chosen.compatible && (
              <p className="warn">
                This campaign was made for another version of the app (its
                format is {chosen.version}), so it may not work.
              </p>
            )}
            <p className="description">{chosen.description}</p>
            <dl className="facts">
              <dt>Map</dt>
              <dd>{chosen.map}</dd>
              <dt>Performance</dt>
              <dd>{PERFORMANCE[chosen.performance] ?? "Unknown"}</dd>
            </dl>
            <div className="fields">
              <Field label="Time period">
                <Select
                  value={period?.start ?? ""}
                  disabled={props.busy}
                  options={[
                    ["", "Custom"],
                    ...draft.periods.map((p) => [p.start, p.name] as const),
                  ]}
                  onChange={(start) => start && edit({ start_date: start })}
                />
              </Field>
              <Field label="Start date">
                <TextInput
                  type="date"
                  value={draft.start_date}
                  disabled={props.busy}
                  onCommit={(start) => start && edit({ start_date: start })}
                />
              </Field>
            </div>
          </div>
        )}
      </div>
    </>
  );
}

function SaveFaction(props: { draft: DraftFaction; onSaved: () => void }) {
  const { side, faction } = props.draft;
  const [open, setOpen] = useState(false);
  const [name, setName] = useState(faction.name);
  const [authors, setAuthors] = useState(faction.authors);
  const [description, setDescription] = useState(faction.description);
  const [save, { isLoading }] = useSaveNewFactionMutation();
  if (!open) {
    return <button onClick={() => setOpen(true)}>Save this faction</button>;
  }
  return (
    <Dialog
      title="Save the faction"
      label="Save the faction"
      onClose={() => setOpen(false)}
      footer={
        <>
          <button onClick={() => setOpen(false)}>Cancel</button>
          <button
            className="go"
            disabled={isLoading || name.trim() === ""}
            onClick={async () => {
              const result = await save({
                side,
                saveFactionRequest: { name: name.trim(), description, authors },
              });
              if (!("error" in result)) {
                setOpen(false);
                props.onSaved();
              }
            }}
          >
            Save
          </button>
        </>
      }
    >
      <div className="stack">
        <Field label="Name">
          <input value={name} onChange={(e) => setName(e.target.value)} />
        </Field>
        <Field label="Authors">
          <input value={authors} onChange={(e) => setAuthors(e.target.value)} />
        </Field>
        <Field label="Description">
          <textarea
            rows={5}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
          />
        </Field>
        <p className="hint">
          A saved faction with the same name is replaced. It can be chosen for
          any new campaign.
        </p>
      </div>
    </Dialog>
  );
}

function FactionsStep(props: {
  draft: Draft;
  busy: boolean;
  refetch: () => void;
}) {
  const { draft, refetch } = props;
  const [side, setSide] = useState<Player>("Blue");
  const [choose, choosing] = useChooseNewFactionMutation();
  const [edit, editing] = useEditNewFactionMutation();
  const busy = props.busy || choosing.isLoading || editing.isLoading;
  const shown = draft.factions.find((f) => f.side === side);
  if (shown === undefined) {
    return null;
  }
  const { faction } = shown;
  return (
    <>
      <Tabs
        tabs={{ Blue: "Blue (players)", Red: "Red (OPFOR)" }}
        current={side as "Blue" | "Red"}
        onChange={setSide}
      />
      <div className="row">
        <Select
          label={`${side} faction`}
          value={faction.name}
          disabled={busy}
          options={same(draft.faction_names)}
          onChange={async (name) => {
            await choose({ side, chooseFactionRequest: { name } });
            refetch();
          }}
        />
        <SaveFaction
          key={`${side} ${faction.name}`}
          draft={shown}
          onSaved={refetch}
        />
      </div>
      <FactionUnitsEditor
        key={side}
        faction={faction}
        editable
        busy={busy}
        onChange={async (factionChangesRequest) => {
          await edit({ side, factionChangesRequest });
          refetch();
        }}
      />
      {Object.keys(faction.requirements).length > 0 && (
        <>
          <h2>Needs these mods</h2>
          <ul>
            {Object.entries(faction.requirements).map(([mod, url]) => (
              <li key={mod}>
                {/^https?:\/\//.test(url) ? (
                  <a href={url} target="_blank" rel="noreferrer">
                    {mod}
                  </a>
                ) : (
                  mod
                )}
              </li>
            ))}
          </ul>
        </>
      )}
    </>
  );
}

const CHOICES: Partial<Record<keyof NewGameOptions, string>> = {
  inverted: "Swap the sides: play from where the enemy starts",
  advanced_iads: "Use the campaign's own air defence network",
  squadrons_start_full: "Squadrons start with all their aircraft",
  no_carrier: "No aircraft carriers",
  no_lha: "No helicopter carriers",
  no_player_navy: "No navy for Blue",
  no_enemy_navy: "No navy for Red",
};

function OptionsStep(props: { draft: Draft; busy: boolean; edit: Edit }) {
  const { draft, busy, edit } = props;
  const { options } = draft;
  const money = (label: string, key: "player_money" | "enemy_money") => (
    <Field label={label} hint={`Up to $${draft.max_money}M`}>
      <NumberInput
        value={options[key]}
        min={0}
        max={draft.max_money}
        disabled={busy}
        onCommit={(value) => edit({ options: { [key]: Math.round(value) } })}
      />
    </Field>
  );
  return (
    <>
      <div className="fields">
        {money("Blue's budget (millions)", "player_money")}
        {money("Red's budget (millions)", "enemy_money")}
      </div>
      <h2>Campaign</h2>
      <div className="checks wide">
        {(Object.entries(CHOICES) as [keyof NewGameOptions, string][]).map(
          ([key, label]) => (
            <Check
              key={key}
              checked={options[key] === true}
              disabled={
                busy ||
                (key === "advanced_iads" && !draft.can_use_advanced_iads)
              }
              onChange={(on) => edit({ options: { [key]: on } })}
            >
              {label}
            </Check>
          ),
        )}
      </div>
      <h2>Mods</h2>
      <p className="hint">
        Everyone who flies in the campaign needs the mods that are chosen here.
      </p>
      <div className="checks wide">
        {draft.mods.map((mod) => (
          <Check
            key={mod.id}
            checked={mod.used}
            disabled={busy}
            onChange={(use_mod) => edit({ mod: mod.id, use_mod })}
          >
            {mod.name}
          </Check>
        ))}
      </div>
    </>
  );
}

function SettingsStep() {
  const { data, refetch } = useGetNewSettingsQuery(undefined, FRESH);
  const files = useListSettingsFilesQuery(undefined, FRESH);
  const [change, changing] = useChangeNewSettingMutation();
  const [load, loading] = useLoadNewSettingsMutation();
  const [save, saving] = useSaveNewSettingsMutation();
  const [reset, resetting] = useResetNewSettingsMutation();
  const busy =
    changing.isLoading ||
    loading.isLoading ||
    saving.isLoading ||
    resetting.isLoading;
  if (data === undefined) {
    return <p>Loading...</p>;
  }
  return (
    <>
      <div className="row">
        <SavedFiles
          noun="settings"
          files={files.data ?? []}
          busy={busy}
          onLoad={async (name) => {
            await load({ settingsFileRequest: { name } });
            refetch();
          }}
          onSave={async (name) => {
            await save({ settingsFileRequest: { name } });
            files.refetch();
          }}
        />
        <button
          disabled={busy}
          onClick={async () => {
            await reset();
            refetch();
          }}
        >
          Use my defaults
        </button>
      </div>
      <SettingsEditor
        settings={data}
        busy={busy}
        onChange={async (changeSettingRequest) => {
          await change({ changeSettingRequest });
          refetch();
        }}
      />
    </>
  );
}

const STEPS = {
  campaign: "Campaign",
  factions: "Factions",
  options: "Options and mods",
  settings: "Settings",
};
type Step = keyof typeof STEPS;
const ORDER = Object.keys(STEPS) as Step[];

function Choosing(props: {
  draft: Draft;
  refetch: () => void;
  onDiscard: () => void;
}) {
  const { draft, refetch } = props;
  const [step, setStep] = useState<Step>("campaign");
  const [edit, editing] = useEditNewGameMutation();
  const [generate, generating] = useGenerateNewGameMutation();
  const busy = editing.isLoading || generating.isLoading;
  const index = ORDER.indexOf(step);
  const change: Edit = async (newGameRequest) => {
    await edit({ newGameRequest });
    refetch();
  };
  return (
    <Dialog
      title="New campaign"
      label="New campaign"
      wide
      onClose={props.onDiscard}
      footer={
        <>
          <button onClick={props.onDiscard}>Cancel</button>
          <button
            disabled={index === 0 || busy}
            onClick={() => setStep(ORDER[index - 1])}
          >
            Back
          </button>
          {index < ORDER.length - 1 && (
            <button disabled={busy} onClick={() => setStep(ORDER[index + 1])}>
              Next
            </button>
          )}
          <button
            className="go"
            disabled={busy}
            onClick={async () => {
              await generate();
              refetch();
            }}
          >
            {generating.isLoading ? "Generating..." : "Generate"}
          </button>
        </>
      }
    >
      <Tabs tabs={STEPS} current={step} onChange={setStep} />
      {step === "campaign" && (
        <CampaignStep draft={draft} busy={busy} edit={change} />
      )}
      {step === "factions" && (
        <FactionsStep draft={draft} busy={busy} refetch={refetch} />
      )}
      {step === "options" && (
        <OptionsStep draft={draft} busy={busy} edit={change} />
      )}
      {step === "settings" && <SettingsStep />}
    </Dialog>
  );
}

function AirWings(props: {
  blue: AirWingSetup;
  red: AirWingSetup;
  refetch: () => void;
  onDiscard: () => void;
}) {
  const setups = { Blue: props.blue, Red: props.red };
  const [side, setSide] = useState<"Blue" | "Red">("Blue");
  const [plans, setPlans] = useState({
    Blue: props.blue.squadrons,
    Red: props.red.squadrons,
  });
  const files = useListAirWingFilesQuery(undefined, FRESH);
  const [load, loading] = useLoadNewAirWingMutation();
  const [save, saving] = useSaveNewAirWingMutation();
  const [reopen, reopening] = useReopenNewGameMutation();
  const [begin, beginning] = useBeginNewGameMutation();
  const busy =
    loading.isLoading ||
    saving.isLoading ||
    reopening.isLoading ||
    beginning.isLoading;
  const hasCampaign = useAppSelector(selectOverview) !== null;
  const [confirming, setConfirming] = useState(false);
  const change = (
    of: "Blue" | "Red",
    edit: (squadrons: SquadronPlan[]) => SquadronPlan[],
  ) => setPlans((all) => ({ ...all, [of]: edit(all[of]) }));
  const start = () =>
    begin({
      beginRequest: {
        air_wings: [
          { side: "Blue", squadrons: plans.Blue },
          { side: "Red", squadrons: plans.Red },
        ],
      },
      // It is generated again if something went wrong halfway.
    }).then(props.refetch);
  return (
    <Dialog
      title="Check the air wings"
      label="Check the air wings"
      wide
      onClose={props.onDiscard}
      footer={
        <>
          <button onClick={props.onDiscard}>Cancel</button>
          <button
            disabled={busy}
            onClick={async () => {
              await reopen();
              props.refetch();
            }}
          >
            Back to the choices
          </button>
          <button
            disabled={busy}
            onClick={() => change(side, () => setups[side].squadrons)}
          >
            Reset {side}
          </button>
          <button
            className="go"
            disabled={busy}
            onClick={() => (hasCampaign ? setConfirming(true) : start())}
          >
            Begin
          </button>
        </>
      }
    >
      <Tabs
        tabs={{ Blue: "Blue (players)", Red: "Red (OPFOR)" }}
        current={side}
        onChange={setSide}
      />
      <SavedFiles
        noun="air wing"
        files={files.data ?? []}
        busy={busy}
        onLoad={async (name) => {
          const result = await load({ newAirWingFileRequest: { side, name } });
          if ("data" in result) {
            change(side, () => result.data);
          }
        }}
        onSave={async (name) => {
          await save({
            saveNewAirWingRequest: { side, squadrons: plans[side], name },
          });
          files.refetch();
        }}
      />
      <AirWingEditor
        key={side}
        setup={setups[side]}
        plans={plans[side]}
        onChange={(edit) => change(side, edit)}
      />
      {confirming && (
        <Confirm
          title="Begin the new campaign"
          action="Begin"
          onCancel={() => setConfirming(false)}
          onConfirm={start}
        >
          <p>
            It takes the place of the campaign that is open now. Anything in
            that one that isn&apos;t saved will be lost.
          </p>
        </Confirm>
      )}
    </Dialog>
  );
}

function Generated(props: { refetch: () => void; onDiscard: () => void }) {
  const blue = useGetNewAirWingQuery({ side: "Blue" }, FRESH);
  const red = useGetNewAirWingQuery({ side: "Red" }, FRESH);
  // What an earlier attempt generated must not be shown first.
  if (blue.data && red.data && !blue.isFetching && !red.isFetching) {
    return <AirWings {...props} blue={blue.data} red={red.data} />;
  }
  return (
    <Dialog
      title="Check the air wings"
      label="Check the air wings"
      onClose={props.onDiscard}
    >
      <p>Loading...</p>
    </Dialog>
  );
}

/** Setting up another campaign. The open one stays until the new one begins. */
export default function NewGame() {
  const state = useAppSelector(selectHost)?.new_game ?? "none";
  const { data, refetch, isError } = useGetNewGameQuery(undefined, {
    skip: state === "none",
    refetchOnMountOrArgChange: true,
  });
  const [discard] = useDiscardNewGameMutation();
  const [giving, setGiving] = useState(false);
  useEffect(() => {
    if (state !== "none") {
      refetch();
    } else {
      setGiving(false);
    }
  }, [state, refetch]);
  if (state === "none") {
    return null;
  }
  const onDiscard = () => setGiving(true);
  return (
    <>
      {data === undefined ? (
        <Dialog
          title="New campaign"
          label="New campaign"
          onClose={() => discard()}
        >
          <p>{isError ? "The new campaign can't be shown." : "Loading..."}</p>
        </Dialog>
      ) : data.generated ? (
        <Generated refetch={refetch} onDiscard={onDiscard} />
      ) : (
        <Choosing draft={data} refetch={refetch} onDiscard={onDiscard} />
      )}
      {giving && (
        <Confirm
          title="Stop setting up this campaign"
          action="Stop"
          onCancel={() => setGiving(false)}
          onConfirm={() => discard()}
        >
          <p>Everything that you chose for it is forgotten.</p>
        </Confirm>
      )}
    </>
  );
}
