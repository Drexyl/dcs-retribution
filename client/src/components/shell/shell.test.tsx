import {
  atosLoaded,
  connectionChanged,
  hostLoaded,
  overviewLoaded,
} from "../../api/campaignSlice";
import { selectFlight } from "../../api/flightsSlice";
import {
  Ato,
  AtoFlight,
  AtoPackage,
  HostState,
  Overview,
  Permission,
  Session,
} from "../../api/liberationApi";
import { sessionStarted } from "../../api/sessionSlice";
import { screenClosed } from "../../api/uiSlice";
import { AppStore, setupStore } from "../../app/store";
import { LAYERS } from "../liberationmap/layers";
import Shell from "./Shell";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { Provider } from "react-redux";

jest.mock("../liberationmap", () => ({
  __esModule: true,
  default: () => <div>the map</div>,
}));

const session = (
  permissions: Permission[],
  changes: Partial<Session> = {},
): Session => ({
  account: "blue-general",
  role: "general",
  side: "Blue",
  permissions: ["view", ...permissions],
  desktop: false,
  viewing_as: null,
  ...changes,
});

const ADMIN = session(
  ["plan_missions", "command_side", "mark_ready", "administer"],
  { account: "admin", role: "admin", side: null, desktop: true },
);

const flight = (id: string, changes: Partial<AtoFlight> = {}): AtoFlight => ({
  id,
  revision: `r-${id}`,
  description: `[CAS] 2 x ${id}`,
  departure: "Incirlik",
  startup_time: null,
  arrival: null,
  status: "Starting Up At 14:00:00",
  cancelable: true,
  player_slots: 0,
  missing_pilots: 0,
  thumbnail: null,
  ...changes,
});

const pack = (id: string, flights: AtoFlight[]): AtoPackage => ({
  id,
  revision: `r-${id}`,
  description: `Package ${id}`,
  time_over_target: "2014-09-22T14:48:46",
  flights,
});

const BLUE: Ato = {
  side: "Blue",
  packages: [
    pack("one", [flight("a", { player_slots: 2 }), flight("b")]),
    pack("two", [flight("c", { cancelable: false })]),
  ],
};
const RED: Ato = { side: "Red", packages: [pack("three", [flight("x")])] };

const OVERVIEW: Overview = {
  campaign: "Test",
  side: "Blue",
  player_faction: "NATO OIR",
  enemy_faction: "Syria",
  turn: 2,
  time: "2014-09-22T14:00:00",
  time_of_day: "day",
  weather: {
    clouds: "Clear",
    rain: "No rain",
    fog: "No fog",
    icon: "day-clear",
    cloud_base_m: null,
    winds: [{ level: "GL", knots: 3, direction: 50 }],
  },
  budget: 5808,
  income: 710,
  air_superiority: "evenly matched",
  front_line: "outnumbered",
  economy: "evenly matched",
  ready: [{ side: "Blue", ready: false, plans_automatically: true }],
  in_mission: false,
  locked: null,
  message_count: 0,
  fog_of_war: false,
  intel_side: null,
};

const HOST: HostState = {
  app_name: "DCS:Reckoning",
  version: "1",
  turn: 2,
  phase: "planning",
  results: null,
  has_debriefing: false,
  has_details: false,
  ending: null,
  file_name: "Test.retribution",
  new_game: "none",
  notice: null,
  show_sim_speed: false,
  sim_speed: 0,
  sim_speeds: [0, 1, 5],
};

let answers: Record<string, unknown>;
let requests: {
  path: string;
  method: string;
  body: any;
  match: string | null;
}[];

function start(
  who: Session,
  atos: Ato[],
  overview: Overview | null = OVERVIEW,
) {
  requests = [];
  answers = {};
  jest.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const request = input as Request;
    const text = await request.clone().text();
    const { pathname, search } = new URL(request.url);
    requests.push({
      path: pathname.replace("/api", "") + search,
      method: request.method,
      body: text && JSON.parse(text),
      match: request.headers.get("if-match"),
    });
    const body = pathname.endsWith("/clone")
      ? { package_id: "two", flight_id: "c" }
      : (answers[pathname.replace("/api", "")] ?? null);
    return new Response(JSON.stringify(body), {
      headers: { "Content-Type": "application/json" },
    });
  });
  const store = setupStore();
  store.dispatch(sessionStarted(who));
  store.dispatch(connectionChanged(true));
  store.dispatch(hostLoaded(HOST));
  store.dispatch(overviewLoaded(overview));
  store.dispatch(atosLoaded(atos));
  render(
    <Provider store={store}>
      <Shell />
    </Provider>,
  );
  return store;
}

const panel = (name: string) => within(screen.getByRole("region", { name }));
const click = (element: HTMLElement) => fireEvent.click(element);
const selected = (store: AppStore) => store.getState().flights.selected;

afterEach(() => jest.restoreAllMocks());

test("the cards show the campaign's state", () => {
  start(session(["plan_missions"]), [BLUE]);
  expect(panel("Factions").getByText("NATO OIR")).toBeInTheDocument();
  expect(panel("Turn 2").getByText("22 Sep 2014")).toBeInTheDocument();
  expect(panel("Turn 2").getByText("14:00:00 Local")).toBeInTheDocument();
  expect(panel("Clear").getByText("050°")).toBeInTheDocument();
  expect(panel("Budget").getByText("$5808.0M (+710.0M)")).toBeInTheDocument();
  expect(panel("Proceed").getByText("Max Players: 2")).toBeInTheDocument();
  expect(screen.getByRole("status")).toHaveTextContent("Ready");
});

test("an officer only looks", () => {
  start(session([]), [BLUE]);
  click(screen.getByText("Package one"));
  expect(panel("Flights").getByText("[CAS] 2 x a")).toBeInTheDocument();
  expect(
    screen.queryByRole("button", { name: /Clone|Cancel|Edit/ }),
  ).toBeNull();
  expect(screen.queryByText(/OPFOR/)).toBeNull();
  click(screen.getByRole("button", { name: "Settings" }));
  expect(
    within(screen.getAllByRole("main").pop()!).getAllByRole("button"),
  ).toHaveLength(1);
  expect(screen.getByRole("button", { name: "About" })).toBeVisible();
  expect(
    screen.queryByRole("button", { name: /TAKE OFF|PASS TURN/ }),
  ).toBeNull();
  expect(screen.getByText("Blue: still planning")).toBeInTheDocument();
});

test("a general clones and cancels", async () => {
  const store = start(session(["plan_missions"]), [BLUE]);
  expect(screen.getByRole("button", { name: "Clone package" })).toBeDisabled();
  click(screen.getByText("Package one"));
  expect(selected(store)).toBe("a");
  click(screen.getByRole("button", { name: "Clone package" }));
  await waitFor(() => expect(selected(store)).toBe("c"));
  expect(requests).toEqual([
    {
      path: "/ato/packages/one/clone",
      method: "POST",
      body: "",
      match: "r-one",
    },
  ]);
  // This one is already flying.
  expect(screen.getByRole("button", { name: "Abort flight" })).toBeEnabled();

  click(screen.getByText("Package one"));
  fireEvent.keyDown(screen.getByText("Package one"), { key: "Delete" });
  await waitFor(() => expect(selected(store)).toBe("c"));
  expect(requests[1].path).toBe("/ato/packages/one/cancel");
});

test("selecting a flight on the map selects its package", () => {
  const store = start(session([]), [BLUE]);
  act(() => {
    store.dispatch(selectFlight("b"));
  });
  expect(screen.getByRole("button", { name: /Package one/ })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  expect(screen.getByRole("button", { name: /2 x b/ })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
});

test("the admin plans for either side", () => {
  const store = start(ADMIN, [BLUE, RED]);
  const toggle = screen.getByLabelText("Show/Plan OPFOR's ATO");
  click(screen.getByText("Package one"));
  click(toggle);
  expect(selected(store)).toBeNull();
  expect(screen.getByText("Package three")).toBeInTheDocument();

  // Picking a blue flight on the map goes back.
  act(() => {
    store.dispatch(selectFlight("b"));
  });
  expect(toggle).not.toBeChecked();
  expect(screen.getByText("Package one")).toBeInTheDocument();
});

test("the admin ends turns, naming the turn they mean", async () => {
  const store = start(ADMIN, [BLUE, RED]);
  click(screen.getByRole("button", { name: "PASS TURN" }));
  await waitFor(() =>
    expect(requests).toContainEqual(
      expect.objectContaining({ path: "/host/pass-turn", body: { turn: 2 } }),
    ),
  );
  act(() => {
    store.dispatch(overviewLoaded({ ...OVERVIEW, turn: 0 }));
  });
  expect(screen.getByRole("button", { name: "TAKE OFF" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "BEGIN CAMPAIGN" })).toBeEnabled();
});

test("the admin takes off when both sides are ready", () => {
  const store = start(ADMIN, [BLUE, RED]);
  const ready = (blue: boolean, red: boolean) =>
    act(() => {
      store.dispatch(
        overviewLoaded({
          ...OVERVIEW,
          ready: [
            { side: "Blue", ready: blue, plans_automatically: true },
            { side: "Red", ready: red, plans_automatically: true },
          ],
        }),
      );
    });
  const button = () => screen.getByRole("button", { name: "TAKE OFF" });
  ready(false, false);
  expect(button()).toBeDisabled();
  ready(true, false);
  expect(button()).toBeDisabled();
  expect(button().title).toMatch(/^Still planning: Red\./);
  ready(true, true);
  expect(button()).toBeEnabled();
});

test("the simulation speed is only shown when asked for", () => {
  const store = start(ADMIN, [BLUE, RED]);
  expect(screen.queryByRole("group", { name: "Simulation speed" })).toBeNull();
  act(() => {
    store.dispatch(hostLoaded({ ...HOST, show_sim_speed: true }));
  });
  expect(screen.getByRole("button", { name: "Paused" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
});

test("a commander marks their side ready for this turn", async () => {
  start(session(["plan_missions", "mark_ready"]), [BLUE]);
  click(screen.getByRole("button", { name: "Blue ready" }));
  await waitFor(() => expect(requests).toHaveLength(1));
  expect(requests[0]).toEqual({
    path: "/sides/Blue/ready",
    method: "PUT",
    body: { ready: true },
    match: "2",
  });
});

test("planning is closed while the mission is flown", () => {
  start(ADMIN, [BLUE, RED], {
    ...OVERVIEW,
    in_mission: true,
    locked: "The mission is being flown.",
  });
  click(screen.getByText("Package one"));
  expect(screen.getByRole("button", { name: "Cancel package" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "PASS TURN" })).toBeDisabled();
  expect(screen.getByRole("status")).toHaveTextContent(/being flown/);
});

test("without a campaign the app offers to start one", async () => {
  start(ADMIN, [], null);
  expect(
    screen.getByText("No campaign is open", { selector: "h1" }),
  ).toBeVisible();
  click(screen.getByRole("button", { name: "New game" }));
  await waitFor(() =>
    expect(requests).toContainEqual(
      expect.objectContaining({ path: "/new-game", method: "POST" }),
    ),
  );
});

test("a flight picked on the map leaves no older package behind", async () => {
  const store = start(session(["plan_missions"]), [BLUE]);
  click(screen.getByText("Package two"));
  act(() => {
    store.dispatch(selectFlight("b"));
  });
  const [one, two] = BLUE.packages;
  act(() => {
    store.dispatch(
      atosLoaded([
        {
          side: "Blue",
          packages: [{ ...one, flights: [one.flights[0]] }, two],
        },
      ]),
    );
  });
  expect(screen.getByRole("button", { name: /Package one/ })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
});

test("a second click waits for the first one's answer", async () => {
  start(session(["plan_missions"]), [BLUE]);
  jest.spyOn(globalThis, "fetch").mockReturnValue(new Promise(() => {}));
  click(screen.getByText("Package one"));
  click(screen.getByRole("button", { name: "Clone flight" }));
  expect(screen.getByRole("button", { name: "Clone flight" })).toBeDisabled();
});

test("Delete cancels the focused package, one after another", async () => {
  const store = start(session(["plan_missions"]), [
    {
      side: "Blue",
      packages: ["one", "two", "three"].map((id) => pack(id, [flight(id)])),
    },
  ]);
  click(screen.getByText("Package one"));
  const row = screen.getByRole("button", { name: /Package two/ });
  row.focus();
  fireEvent.keyDown(row, { key: "Delete", repeat: true });
  expect(requests).toEqual([]);
  fireEvent.keyDown(row, { key: "Delete" });
  await waitFor(() =>
    expect(requests.map((r) => r.path)).toEqual(["/ato/packages/two/cancel"]),
  );
  // Another package was selected, and stays so.
  expect(selected(store)).toBe("one");
  act(() => {
    store.dispatch(
      atosLoaded([
        {
          side: "Blue",
          packages: ["one", "three"].map((id) => pack(id, [flight(id)])),
        },
      ]),
    );
  });
  expect(screen.getByRole("button", { name: /Package one/ })).toHaveFocus();
});

test("every old toolbar and menu action has a place", async () => {
  const store = start(ADMIN, [BLUE, RED]);
  const screens: Record<string, Record<string, string>> = {
    Settings: {
      Open: "open",
      "Save as": "save-as",
      Preferences: "preferences",
      "Campaign settings": "settings",
      Notes: "notes",
      Logs: "logs",
      About: "about",
    },
    Intel: { Statistics: "statistics", "Last debriefing": "debriefing" },
    Mission: { "Change time and weather": "conditions" },
  };
  for (const [page, buttons] of Object.entries(screens)) {
    click(screen.getByRole("button", { name: page }));
    for (const [name, kind] of Object.entries(buttons)) {
      click(screen.getAllByRole("button", { name }).pop()!);
      expect(store.getState().ui.screens).toEqual([{ kind }]);
      // eslint-disable-next-line no-loop-func
      act(() => {
        store.dispatch(screenClosed());
      });
    }
  }

  click(screen.getByRole("button", { name: "Settings" }));
  const requested: Record<string, string> = {
    "New game": "/new-game",
    "Import layouts": "/host/layouts/import",
    Exit: "/qt/exit",
  };
  for (const [name, path] of Object.entries(requested)) {
    click(screen.getByRole("button", { name }));
    // eslint-disable-next-line no-loop-func
    await waitFor(() => expect(requests.map((r) => r.path)).toContain(path));
  }
  click(screen.getAllByRole("button", { name: "Save" }).pop()!);
  await waitFor(() =>
    expect(requests).toContainEqual(
      expect.objectContaining({ path: "/host/save", body: {} }),
    ),
  );
  click(screen.getByRole("button", { name: "Generate Pretense campaign" }));
  click(screen.getByRole("button", { name: "Generate" }));
  await waitFor(() =>
    expect(requests.map((r) => r.path)).toContain("/host/pretense"),
  );

  for (const [name, tab] of [
    ["AIR WING", "Squadrons"],
    ["TRANSFERS", "Transfers"],
    [/5808/, "Finances"],
  ] as const) {
    click(screen.getByRole("button", { name }));
    expect(screen.getByRole("button", { name: tab })).toHaveAttribute(
      "aria-current",
      "page",
    );
  }
});

test("the menu's shortcuts work, but not while typing or in a browser", () => {
  const store = start(ADMIN, [BLUE]);
  fireEvent.keyDown(document.body, { key: "a", ctrlKey: true });
  expect(store.getState().ui.screens).toEqual([{ kind: "save-as" }]);
  fireEvent.keyDown(document.body, { key: "o", ctrlKey: true });
  expect(store.getState().ui.screens).toEqual([{ kind: "save-as" }]);
  act(() => {
    store.dispatch(screenClosed());
  });
  const box = document.createElement("input");
  document.body.append(box);
  fireEvent.keyDown(box, { key: "a", ctrlKey: true });
  box.remove();
  act(() => {
    store.dispatch(sessionStarted({ ...ADMIN, desktop: false }));
  });
  fireEvent.keyDown(document.body, { key: "o", ctrlKey: true });
  expect(store.getState().ui.screens).toEqual([]);
});

test("a commander can turn the AI's planning off", async () => {
  start(session(["plan_missions", "command_side"]), [BLUE]);
  click(screen.getByRole("button", { name: "Assets" }));
  click(screen.getByLabelText(/AI plans Blue/));
  await waitFor(() =>
    expect(requests).toContainEqual({
      path: "/host/automatic-planning/Blue",
      method: "PUT",
      body: { automatic: false },
      match: "2",
    }),
  );
});

test("the end of a campaign is told from each side's view", () => {
  const store = start(session([], { side: "Red" }), [], null);
  act(() => {
    store.dispatch(hostLoaded({ ...HOST, turn: null, ending: "win" }));
  });
  expect(screen.getByText("Defeat")).toBeVisible();
  act(() => {
    store.dispatch(hostLoaded({ ...HOST, turn: null, ending: "loss" }));
  });
  expect(screen.getByText("Victory!")).toBeVisible();
});

test("the map layers are listed and can be switched", () => {
  const store = start(session([]), [BLUE]);
  const layers = panel("Map Layers");
  // Those of the live map only come with it.
  expect(layers.getAllByRole("checkbox")).toHaveLength(
    LAYERS.filter((layer) => !layer.live).length,
  );
  expect(layers.queryByLabelText("Live aircraft")).toBeNull();
  expect(layers.getByLabelText("All blue flight plans")).toBeChecked();
  expect(layers.getByLabelText("All red flight plans")).not.toBeChecked();
  click(layers.getByLabelText("LORAD"));
  click(layers.getByLabelText("Ships"));
  click(layers.getByLabelText("Topographic"));
  expect(store.getState().ui).toMatchObject({
    layers: { LORAD: true, Ships: false },
    basemap: "Topographic",
  });
  expect(layers.getByLabelText("Ships")).not.toBeChecked();
  // Red starts with its own plans.
  act(() => {
    store.dispatch(sessionStarted(session([], { side: "Red" })));
  });
  expect(layers.getByLabelText("All blue flight plans")).not.toBeChecked();
  expect(layers.getByLabelText("All red flight plans")).toBeChecked();
  click(screen.getByRole("button", { name: "Map layers" }));
  expect(screen.queryByRole("region", { name: "Map Layers" })).toBeNull();
});

test("only the admin can choose whose intelligence is shown", () => {
  const foggy: Overview = { ...OVERVIEW, fog_of_war: true, intel_side: "Blue" };
  start(session([]), [BLUE], foggy);
  expect(screen.queryByLabelText("What Red knows")).toBeNull();
  cleanup();

  start(session(["administer"]), [BLUE]);
  expect(screen.queryByLabelText("What Red knows")).toBeNull();
  cleanup();

  start(session(["administer"]), [BLUE], foggy);
  const layers = panel("Map Layers");
  expect(layers.getByLabelText("What Blue knows")).toBeChecked();
  click(layers.getByLabelText("Everything"));
  return waitFor(() =>
    expect(requests).toContainEqual(
      expect.objectContaining({
        path: "/intel-picture",
        method: "PUT",
        body: { side: null },
      }),
    ),
  );
});
