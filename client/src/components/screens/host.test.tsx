import {
  atosLoaded,
  connectionChanged,
  hostLoaded,
  overviewLoaded,
} from "../../api/campaignSlice";
import {
  CampaignSettings,
  HostState,
  MissionReport,
  NewGame as Draft,
  Overview,
  Setting,
} from "../../api/liberationApi";
import { sessionStarted } from "../../api/sessionSlice";
import { PlainScreen, screenOpened } from "../../api/uiSlice";
import { setupStore } from "../../app/store";
import { TakeOffButton } from "./Mission";
import NewGame, { sortCampaigns } from "./NewGame";
import Screens from "./Screens";
import SettingsEditor from "./SettingsEditor";
import { niceCeiling } from "./StatisticsScreen";
import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { Provider } from "react-redux";

let answers: Record<string, unknown>;
let requests: { method: string; path: string; body: any }[];

const HOST = {
  turn: 3,
  phase: "planning",
  results: null,
  ending: null,
  file_name: null,
  new_game: "none",
} as Partial<HostState> as HostState;

function start(host: Partial<HostState>, content = <Screens />) {
  requests = [];
  jest.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const request = input as Request;
    const text = await request.clone().text();
    const { pathname, search } = new URL(request.url);
    const path = pathname.replace("/api", "") + search;
    requests.push({
      method: request.method,
      path,
      body: text ? JSON.parse(text) : undefined,
    });
    const answer = answers[`${request.method} ${path}`];
    return new Response(JSON.stringify(answer ?? null), {
      headers: { "Content-Type": "application/json" },
    });
  });
  const store = setupStore();
  store.dispatch(
    sessionStarted({
      side: null,
      desktop: true,
      permissions: ["view", "administer"],
    } as any),
  );
  store.dispatch(connectionChanged(true));
  store.dispatch(overviewLoaded({ turn: 3, side: "Blue" } as Overview));
  store.dispatch(atosLoaded([]));
  store.dispatch(hostLoaded({ ...HOST, ...host }));
  render(<Provider store={store}>{content}</Provider>);
  const open = (kind: PlainScreen) =>
    act(() => {
      store.dispatch(screenOpened({ kind }));
    });
  return { store, open };
}

const click = (name: string | RegExp) =>
  fireEvent.click(screen.getByRole("button", { name }));
const sent = (method: string, path: string) =>
  requests.filter((r) => r.method === method && r.path === path);

beforeEach(() => {
  answers = {};
});
afterEach(() => jest.restoreAllMocks());

const setting = (changes: Partial<Setting>): Setting => ({
  id: "x",
  label: "X",
  kind: "boolean",
  value: false,
  detail: null,
  tooltip: null,
  choices: [],
  min: null,
  max: null,
  step: null,
  ...changes,
});

const SETTINGS: CampaignSettings = {
  pages: [
    {
      title: "Difficulty",
      sections: [
        {
          title: "AI",
          settings: [
            setting({
              id: "skill",
              label: "AI skill",
              kind: "choice",
              value: "Good",
              choices: ["Good", "High"],
            }),
            setting({
              id: "income",
              label: "Income",
              kind: "decimal",
              value: 1,
              min: 0,
              max: 5,
            }),
          ],
        },
      ],
    },
    {
      title: "Mission",
      sections: [
        {
          title: "Length",
          settings: [
            setting({
              id: "length",
              label: "Duration",
              kind: "minutes",
              value: 60,
              min: 30,
              max: 150,
            }),
          ],
        },
      ],
    },
  ],
  cheats: [setting({ id: "cheat", label: "Show everything" })],
  plugins: [
    {
      id: "ctld",
      name: "CTLD",
      description: "",
      enabled: true,
      options: [setting({ id: "ctld.smoke", label: "Smoke", value: true })],
    },
  ],
};

test("settings are changed one at a time, within their limits", () => {
  const onChange = jest.fn();
  render(
    <SettingsEditor settings={SETTINGS} busy={false} onChange={onChange} />,
  );
  fireEvent.change(screen.getByLabelText("AI skill"), {
    target: { value: "High" },
  });
  expect(onChange).toHaveBeenLastCalledWith({
    id: "skill",
    value: "High",
    plugin: false,
  });
  const income = screen.getByLabelText("Income");
  fireEvent.change(income, { target: { value: "9.5" } });
  fireEvent.blur(income);
  expect(onChange).toHaveBeenLastCalledWith({
    id: "income",
    value: 5,
    plugin: false,
  });
  fireEvent.click(screen.getByRole("button", { name: "Plugins" }));
  fireEvent.click(screen.getByLabelText("Smoke"));
  expect(onChange).toHaveBeenLastCalledWith({
    id: "ctld.smoke",
    value: false,
    plugin: true,
  });
  // A search looks through every page.
  fireEvent.change(screen.getByLabelText("Search the settings"), {
    target: { value: "dur" },
  });
  expect(screen.getByLabelText("Duration")).toBeVisible();
  expect(screen.queryByLabelText("Income")).toBeNull();
});

const problems = {
  no_players: false,
  missing_pilots: [] as string[],
  late_packages: [] as string[],
};

test("taking off asks about each problem in turn", async () => {
  answers["POST /host/take-off"] = {
    ...problems,
    no_players: true,
    late_packages: ["CAS Homs"],
  };
  const { store } = start(
    {},
    <TakeOffButton turn={3} disabled={false} unready={[]} />,
  );
  click("TAKE OFF");
  await screen.findByText("No player flights");
  answers["POST /host/take-off"] = { ...problems, late_packages: ["CAS Homs"] };
  click("Take off without players");
  await screen.findByText("CAS Homs");
  answers["POST /host/take-off"] = problems;
  click("Give them new times");
  await waitFor(() =>
    expect(store.getState().ui.screens).toEqual([{ kind: "mission" }]),
  );
  expect(requests.map((r) => r.body)).toEqual([
    { turn: 3, without_players: false },
    { turn: 3, without_players: true },
    { turn: 3, without_players: true, late_starts: "fix" },
  ]);
});

test("flights without pilots can't take off", async () => {
  answers["POST /host/take-off"] = { ...problems, missing_pilots: ["Two CAS"] };
  start({}, <TakeOffButton turn={3} disabled={false} unready={[]} />);
  click("TAKE OFF");
  await screen.findByText("Two CAS");
  expect(screen.queryByRole("button", { name: /anyway|without/ })).toBeNull();
});

const REPORT: MissionReport = {
  turn: 3,
  sides: [
    {
      side: "Blue",
      country: "USA",
      totals: [{ name: "Aircraft lost", count: 2 }],
      losses: [],
      rescued: [],
      captured: [],
      complete: true,
    },
  ],
};

test("results are accepted once the mission is over", async () => {
  const { store, open } = start({ phase: "flying" });
  open("mission");
  expect(screen.getByRole("button", { name: "Accept results" })).toBeDisabled();

  const file = new File(["not json"], "state.json");
  Object.assign(file, { text: async () => "not json" });
  fireEvent.change(screen.getByLabelText("Results file"), {
    target: { files: [file] },
  });
  await waitFor(() =>
    expect(store.getState().session.notice).toMatch(/doesn't hold/),
  );
  Object.assign(file, { text: async () => '{"mission_ended": true}' });
  fireEvent.change(screen.getByLabelText("Results file"), {
    target: { files: [file] },
  });
  await waitFor(() =>
    expect(sent("POST", "/host/results")[0]?.body).toEqual({
      state: { mission_ended: true },
    }),
  );

  act(() => {
    store.dispatch(hostLoaded({ ...HOST, phase: "over", results: REPORT }));
  });
  const blue = within(screen.getByRole("region", { name: "Blue results" }));
  expect(blue.getByText("Aircraft lost")).toBeVisible();
  click("Accept results");
  await waitFor(() =>
    expect(sent("POST", "/host/accept-results")[0]?.body).toEqual({ turn: 3 }),
  );
  act(() => {
    store.dispatch(hostLoaded(HOST));
  });
  expect(store.getState().ui.screens).toEqual([]);
});

test("saving under a used name asks first", async () => {
  answers["GET /host/saves"] = [
    { name: "Old.retribution", modified: "2026-01-02T03:04:05" },
  ];
  const { open } = start({});
  open("save-as");
  const box = screen.getByLabelText("Name");
  await waitFor(() => expect(requests).toHaveLength(1));
  await act(async () => {});
  fireEvent.change(box, { target: { value: "old" } });
  fireEvent.blur(box);
  click("Save");
  expect(sent("POST", "/host/save")).toEqual([]);
  click("Replace");
  await waitFor(() =>
    expect(sent("POST", "/host/save")[0]?.body).toEqual({
      name: "old",
      overwrite: true,
    }),
  );
});

test("clouds from a preset hide the custom ones", async () => {
  const limits = { min: 0, max: 10 };
  answers["GET /host/conditions"] = {
    start: "2014-09-22T14:00:00",
    weather: {
      kind: "Clouds",
      preset: null,
      base: 9,
      thickness: 5,
      density: 5,
      precipitation: "None",
    },
    kinds: ["Clear", "Clouds"],
    kinds_with_presets: ["Clouds"],
    presets: [{ id: "P1", name: "Light", base: { min: 1, max: 4 } }],
    precipitations: ["None"],
    base: limits,
    thickness: limits,
    density: limits,
  };
  const { open } = start({});
  open("conditions");
  fireEvent.change(await screen.findByLabelText("Clouds"), {
    target: { value: "P1" },
  });
  expect(screen.queryByLabelText(/Cloud density/)).toBeNull();
  fireEvent.change(screen.getByLabelText("Local time"), {
    target: { value: "06:30" },
  });
  // Another time deletes the packages, so that has to be confirmed.
  click("Apply");
  expect(sent("PUT", "/host/conditions")).toEqual([]);
  click("Change the time");
  await waitFor(() =>
    expect(sent("PUT", "/host/conditions")[0]?.body).toMatchObject({
      turn: 3,
      start: "2014-09-22T06:30:00",
      weather: { preset: "P1", base: 4 },
    }),
  );
});

test("statistics keep what is unknown out of the chart", async () => {
  answers["GET /host/statistics"] = [0, 1].map((turn) => ({
    turn,
    aircraft: 40 + turn,
    vehicles: 10,
    enemy_aircraft: null,
    enemy_vehicles: null,
  }));
  const { open } = start({});
  open("statistics");
  const chart = within(await screen.findByRole("region", { name: "Aircraft" }));
  expect(chart.getByText("Our side")).toBeVisible();
  expect(chart.queryByText("Enemy")).toBeNull();
  fireEvent.keyDown(chart.getByRole("img"), { key: "ArrowRight" });
  expect(chart.getByText("Turn 0")).toBeVisible();
  fireEvent.keyDown(chart.getByRole("img"), { key: "ArrowRight" });
  expect(chart.getByText("41")).toBeVisible();
  expect([0, 7, 41, 300, 1000].map(niceCeiling)).toEqual([
    4, 10, 50, 400, 1000,
  ]);
});

const campaign = (id: string, map: string, performance: number) => ({
  id,
  name: id,
  map,
  authors: "Me",
  description: "",
  compatible: true,
  version: "10.9",
  performance,
  blue_faction: "USA",
  red_faction: "Russia",
});

test("a new campaign is chosen, generated and begun", async () => {
  const campaigns = [
    campaign("b", "Syria", 1),
    campaign("A", "Kola", 0),
    { ...campaign("c", "Syria", 3), compatible: false },
  ];
  expect(sortCampaigns(campaigns, "name").map((c) => c.id)).toEqual([
    "A",
    "b",
    "c",
  ]);
  expect(sortCampaigns(campaigns, "performance")[0].id).toBe("c");
  const draft: Partial<Draft> = {
    campaign_id: "b",
    start_date: "2010-01-01",
    periods: [{ name: "Modern", start: "2010-01-01" }],
    factions: [],
    mods: [],
    generated: false,
  };
  answers["GET /new-game"] = draft;
  answers["GET /new-game/campaigns"] = campaigns;
  start({ new_game: "choosing" }, <NewGame />);
  await screen.findByRole("button", { name: "A" });
  expect(screen.queryByRole("button", { name: /^c/ })).toBeNull();
  fireEvent.click(screen.getByLabelText("Show incompatible campaigns"));
  expect(screen.getByRole("button", { name: /^c/ })).toBeVisible();
  click("A");
  await waitFor(() =>
    expect(sent("PATCH", "/new-game")[0]?.body).toEqual({ campaign_id: "A" }),
  );

  const wing = {
    squadrons: [],
    aircraft: [],
    nicknames: [],
    in_campaign: false,
  };
  answers["GET /new-game"] = { ...draft, generated: true };
  answers["GET /new-game/air-wing?side=Blue"] = { ...wing, side: "Blue" };
  answers["GET /new-game/air-wing?side=Red"] = { ...wing, side: "Red" };
  await waitFor(() =>
    expect(screen.getByRole("button", { name: "Generate" })).toBeEnabled(),
  );
  click("Generate");
  await waitFor(() =>
    expect(screen.getByRole("button", { name: "Begin" })).toBeEnabled(),
  );
  click("Begin");
  expect(sent("POST", "/new-game/begin")).toEqual([]);
  const question = within(
    screen.getByRole("dialog", { name: "Begin the new campaign" }),
  );
  fireEvent.click(question.getByRole("button", { name: "Begin" }));
  await waitFor(() =>
    expect(sent("POST", "/new-game/begin")[0]?.body).toEqual({
      air_wings: [
        { side: "Blue", squadrons: [] },
        { side: "Red", squadrons: [] },
      ],
    }),
  );
});

test("closing the new campaign asks first", async () => {
  answers["GET /new-game"] = {
    campaign_id: "",
    periods: [],
    factions: [],
    mods: [],
    generated: false,
  };
  answers["GET /new-game/campaigns"] = [];
  start({ new_game: "choosing" }, <NewGame />);
  await screen.findByRole("button", { name: "Generate" });
  click("Close");
  expect(sent("DELETE", "/new-game")).toEqual([]);
  click("Stop");
  await waitFor(() => expect(sent("DELETE", "/new-game")).toHaveLength(1));
});

test("the DCS server is run from the window that covers its card", async () => {
  answers["GET /host/dcs-server"] = {
    state: "stopped",
    hook: "installed",
    hook_path: "",
    restart_needed: false,
    mission: null,
    our_mission: false,
    replaced: false,
    seconds: 0,
    players: 0,
    waiting_for: null,
    problem: null,
  };
  const { store, open } = start({ phase: "flying" }, <Screens />);
  open("mission");
  await screen.findByRole("region", { name: "DCS Server" });
  click("START");
  await waitFor(() =>
    expect(sent("POST", "/host/dcs-server")[0]?.body).toEqual({
      action: "start",
    }),
  );
  // Also once there are results.
  act(() => {
    store.dispatch(
      hostLoaded({ ...HOST, phase: "over", results: { turn: 3, sides: [] } }),
    );
  });
  expect(
    screen.getByRole("region", { name: "DCS Server" }),
  ).toBeInTheDocument();
});
