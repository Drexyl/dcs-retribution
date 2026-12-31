import {
  atosLoaded,
  connectionChanged,
  desktopStateLoaded,
  overviewLoaded,
} from "../../api/campaignSlice";
import { selectFlight } from "../../api/flightsSlice";
import {
  Ato,
  AtoFlight,
  AtoPackage,
  Overview,
  Permission,
  Session,
} from "../../api/liberationApi";
import { sessionStarted } from "../../api/sessionSlice";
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
  ready: [{ side: "Blue", ready: false }],
  in_mission: false,
  message_count: 0,
  fog_of_war: false,
  intel_side: null,
};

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
      : null;
    return new Response(JSON.stringify(body), {
      headers: { "Content-Type": "application/json" },
    });
  });
  const store = setupStore();
  store.dispatch(sessionStarted(who));
  store.dispatch(connectionChanged(true));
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
  expect(screen.queryByRole("button", { name: "Settings" })).toBeNull();
  expect(
    screen.queryByRole("button", { name: /TAKE OFF|PASS TURN/ }),
  ).toBeNull();
  expect(screen.getByText("Blue: still planning")).toBeInTheDocument();
});

test("a general clones and cancels, but edits only in the app", async () => {
  const store = start(session(["plan_missions"]), [BLUE]);
  expect(screen.getByRole("button", { name: "Clone package" })).toBeDisabled();
  click(screen.getByText("Package one"));
  expect(selected(store)).toBe("a");
  expect(screen.queryByRole("button", { name: /Edit/ })).toBeNull();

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

test("the admin plans for either side", async () => {
  const store = start(ADMIN, [BLUE, RED]);
  const toggle = screen.getByLabelText("Show/Plan OPFOR's ATO");
  await waitFor(() => expect(requests).toHaveLength(1));
  expect(requests[0]).toMatchObject({
    path: "/qt/ato",
    body: { side: "Blue" },
  });

  click(screen.getByText("Package one"));
  click(toggle);
  expect(selected(store)).toBeNull();
  expect(screen.getByText("Package three")).toBeInTheDocument();
  await waitFor(() => expect(requests).toHaveLength(2));
  expect(requests[1].body).toEqual({ side: "Red" });

  // Picking a blue flight on the map goes back.
  act(() => {
    store.dispatch(selectFlight("b"));
  });
  expect(toggle).not.toBeChecked();
  expect(screen.getByText("Package one")).toBeInTheDocument();
});

test("the app's window ends turns, naming the turn it means", async () => {
  const store = start(ADMIN, [BLUE, RED]);
  click(screen.getByRole("button", { name: "PASS TURN" }));
  await waitFor(() =>
    expect(requests.map((r) => r.path)).toContain(
      "/qt/actions/pass_turn?turn=2",
    ),
  );
  act(() => {
    store.dispatch(overviewLoaded({ ...OVERVIEW, turn: 0 }));
  });
  expect(screen.getByRole("button", { name: "TAKE OFF" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "BEGIN CAMPAIGN" })).toBeEnabled();
});

test("the simulation speed is only shown when asked for", () => {
  const store = start(ADMIN, [BLUE, RED]);
  const speeds = { sim_speed: 0, sim_speeds: [0, 1, 5] };
  act(() => {
    store.dispatch(desktopStateLoaded({ show_sim_speed: false, ...speeds }));
  });
  expect(screen.queryByRole("group", { name: "Simulation speed" })).toBeNull();
  act(() => {
    store.dispatch(desktopStateLoaded({ show_sim_speed: true, ...speeds }));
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
  start(ADMIN, [BLUE, RED], { ...OVERVIEW, in_mission: true });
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
    expect(requests.map((r) => r.path)).toContain("/qt/actions/new_game"),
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
  start(ADMIN, [BLUE, RED]);
  const actions: Record<string, Record<string, string>> = {
    Settings: {
      "New game": "new_game",
      Open: "open",
      Save: "save",
      "Save as": "save_as",
      Preferences: "preferences",
      "Import layouts": "import_layouts",
      "Campaign settings": "settings",
      Statistics: "stats",
      Notes: "notes",
      Logs: "logs",
      About: "about",
      Exit: "exit",
      "Generate Pretense campaign": "generate_pretense",
    },
    Assets: {
      "Air wing": "air_wing",
      Transfers: "transfers",
      Finances: "finances",
      "Change time and weather": "conditions",
    },
    Intel: { "Intel details": "intel" },
  };
  for (const [page, buttons] of Object.entries(actions)) {
    click(screen.getByRole("button", { name: page }));
    for (const [name, action] of Object.entries(buttons)) {
      requests = [];
      click(screen.getAllByRole("button", { name }).pop()!);
      // eslint-disable-next-line no-loop-func
      await waitFor(() =>
        expect(requests.map((r) => r.path)).toContain(`/qt/actions/${action}`),
      );
    }
  }
});

test("the map layers are listed and can be switched", () => {
  const store = start(session([]), [BLUE]);
  const layers = panel("Map Layers");
  expect(layers.getAllByRole("checkbox")).toHaveLength(LAYERS.length);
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
