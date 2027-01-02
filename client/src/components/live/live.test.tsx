import { gameLoaded } from "../../api/actions";
import {
  connectionChanged,
  hostLoaded,
  overviewLoaded,
} from "../../api/campaignSlice";
import {
  HostState,
  LiveLoss,
  LiveMission,
  LiveUnit,
  Overview,
  Permission,
  refreshLive,
} from "../../api/liberationApi";
import { sessionStarted } from "../../api/sessionSlice";
import { layerSwitched, screenOpened } from "../../api/uiSlice";
import { setupStore } from "../../app/store";
import AirDefenseRangeLayer from "../airdefenserangelayer/AirDefenseRangeLayer";
import ControlPointsLayer from "../controlpointslayer/ControlPointsLayer";
import { LAYERS, isLayerOn, layerId } from "../liberationmap/layers";
import Shell from "../shell/Shell";
import { PLANNED_SHIPS } from "./useLive";
import { LiveLosses, LiveUnits } from "./LiveLayer";
import { unitIcon } from "./symbols";
import { altitude, clockTime, duration, movement } from "./words";
import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { Provider } from "react-redux";

const mockDrawn: string[] = [];
jest.mock("react-leaflet", () => ({
  LayerGroup: (props: any) => <div>{props.children}</div>,
  Circle: () => <div data-testid="ring" />,
  CircleMarker: () => null,
  Marker: (props: any) => {
    mockDrawn.push(`${props.position.lat}`);
    return (
      <div data-testid="marker" onClick={props.eventHandlers?.click}>
        {props.children}
      </div>
    );
  },
  Tooltip: (props: any) => <div>{props.children}</div>,
}));
jest.mock("../liberationmap", () => ({
  __esModule: true,
  default: () => <div>the map</div>,
}));

const unit = (id: string, changes: Partial<LiveUnit> = {}): LiveUnit => ({
  id,
  side: "Blue",
  kind: "plane",
  position: { lat: 1, lng: 2 },
  heading: 90,
  altitude_ft: 25000,
  speed_kts: 400,
  in_air: true,
  type: "F-16CM",
  label: "CAS 1st, Jane",
  flight_id: null,
  is_player: false,
  ...changes,
});

const loss = (id: string, changes: Partial<LiveLoss> = {}): LiveLoss => ({
  id,
  time: 65,
  side: "Red",
  kind: "vehicle",
  position: { lat: 3, lng: 4 },
  type: "T-90",
  label: null,
  killer: "CAS 1st, Jane",
  ...changes,
});

const MISSION: LiveMission = {
  time: 754,
  clock: 86400 + 3600,
  ended: false,
  silent: false,
  units: [unit("a")],
  losses: [
    loss("x"),
    loss("y", { side: "Blue", kind: "plane", type: null, killer: null }),
  ],
};

const OVERVIEW = {
  campaign: "Test",
  side: "Blue",
  turn: 2,
  time: "2014-09-22T14:00:00",
  weather: { winds: [], icon: "", clouds: "Clear", cloud_base_m: null },
  ready: [],
  in_mission: true,
} as unknown as Overview;

const HOST = {
  turn: 2,
  phase: "flying",
  results: null,
  ending: null,
  new_game: "none",
  sim_speeds: [],
} as unknown as HostState;

let live: LiveMission | null;
let answer: Promise<unknown> | null = null;
let fetched: number;

function start(permissions: Permission[], content = <Shell />) {
  live = MISSION;
  fetched = 0;
  jest.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const isLive = (input as Request).url.endsWith("/api/live");
    fetched += isLive ? 1 : 0;
    const body = JSON.stringify(isLive ? live : null);
    await (isLive && answer);
    return new Response(body, {
      headers: { "Content-Type": "application/json" },
    });
  });
  const store = setupStore();
  store.dispatch(sessionStarted({ side: null, permissions } as any));
  store.dispatch(connectionChanged(true));
  store.dispatch(hostLoaded(HOST));
  store.dispatch(overviewLoaded(OVERVIEW));
  render(<Provider store={store}>{content}</Provider>);
  return store;
}

const EMPTY_GAME = {
  flights: [],
  front_lines: [],
  supply_routes: [],
  downed_pilots: [],
  iads_network: { advanced: false, connections: [] },
  threat_zones: {},
  navmeshes: { blue: { polys: [] }, red: { polys: [] } },
  map_center: null,
  unculled_zones: [],
  map_zones: { inclusion: [], exclusion: [], sea: [] },
};

/** How many markers and rings there are. */
const counts = () => [
  screen.queryAllByTestId("marker").length,
  screen.queryAllByTestId("ring").length,
];

const bar = () => within(screen.getByRole("region", { name: "Live mission" }));
const press = (name: string) =>
  fireEvent.click(bar().getByRole("button", { name }));

beforeEach(() => {
  mockDrawn.length = 0;
});
afterEach(() => jest.restoreAllMocks());

test("the admin goes from the mission to the live map and back", async () => {
  start(["view", "administer"]);
  const mission = screen.getByRole("dialog", { name: "Mission" });
  fireEvent.click(within(mission).getByRole("button", { name: "Go live" }));
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(await bar().findByText("01:00:00")).toBeVisible();
  expect(bar().getByText("00:12:34")).toBeVisible();
  expect(bar().getByText("Losses: Blue 1, Red 1")).toBeVisible();
  press("Mission status");
  expect(screen.getByRole("dialog", { name: "Mission" })).toBeVisible();
  fireEvent.click(
    within(screen.getByRole("dialog")).getByRole("button", { name: "Close" }),
  );
  // The live map is still underneath.
  expect(bar().getByText("00:12:34")).toBeVisible();
  press("Planning map");
  expect(bar().queryByText("00:12:34")).toBeNull();
  expect(screen.getByRole("region", { name: "Info Panel" })).toBeVisible();
});

test("others go live too, but don't get the mission's window", async () => {
  start(["view"]);
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(fetched).toBe(0);
  press("Go live");
  const losses = within(
    await screen.findByRole("region", { name: "Losses in this mission" }),
  );
  await losses.findByText(/T-90 destroyed by CAS 1st, Jane/);
  const [latest] = losses.getAllByRole("listitem");
  expect(latest).toHaveTextContent("[00:01:05] Blue Unknown aircraft");
  expect(bar().queryByRole("button", { name: "Mission status" })).toBeNull();
});

test("the live map follows the mission and ends with it", async () => {
  const store = start(["view"]);
  press("Go live");
  await bar().findByText("00:12:34");
  live = { ...MISSION, time: 760, silent: true };
  act(() => {
    store.dispatch(refreshLive());
  });
  expect(await bar().findByText("00:12:40")).toBeVisible();
  expect(bar().getByText("No news from DCS")).toBeVisible();
  // The admin chose the results by hand, so the mission isn't followed any more.
  live = null;
  act(() => {
    store.dispatch(refreshLive());
    store.dispatch(hostLoaded({ ...HOST, phase: "over" }));
  });
  await waitFor(() => expect(bar().queryByText("00:12:40")).toBeNull());
  expect(bar().getByRole("status")).toHaveTextContent("The mission has ended");
  act(() => {
    store.dispatch(hostLoaded({ ...HOST, phase: "processing" }));
  });
  expect(screen.queryByRole("region", { name: "Live mission" })).toBeNull();
  act(() => {
    store.dispatch(hostLoaded({ ...HOST, phase: "preparing" }));
  });
  expect(screen.queryByRole("region", { name: "Live mission" })).toBeNull();
  act(() => {
    store.dispatch(hostLoaded(HOST));
  });
  // Not the last mission's picture.
  expect(bar().getByRole("button", { name: "Go live" })).toBeVisible();
});

test("it says so while DCS hasn't sent anything", async () => {
  start(["view"]);
  live = null;
  press("Go live");
  expect(bar().getByText("Waiting for DCS...")).toBeVisible();
  expect(screen.getByText("There is no live data.")).toBeVisible();
});

test("news that comes while the last is still on its way isn't missed", async () => {
  const store = start(["view"]);
  let arrive = () => {};
  answer = new Promise<void>((resolve) => (arrive = resolve));
  press("Go live");
  await waitFor(() => expect(fetched).toBe(1));
  live = { ...MISSION, ended: true };
  act(() => {
    store.dispatch(refreshLive());
    store.dispatch(refreshLive());
  });
  answer = null;
  arrive();
  expect(await bar().findByText("The mission has ended")).toBeVisible();
  expect(fetched).toBe(2);
});

test("only what changed is drawn again", async () => {
  const content = (
    <>
      <LiveUnits kinds={["plane"]} />
      <LiveLosses />
    </>
  );
  const store = start(["view"], content);
  live = { ...MISSION, units: [unit("a", { flight_id: "f" }), unit("b")] };
  act(() => {
    store.dispatch({ type: "ui/liveMapOpened" });
  });
  await waitFor(() => expect(screen.getAllByTestId("marker")).toHaveLength(4));
  fireEvent.click(screen.getAllByTestId("marker")[0]);
  expect(store.getState().flights.selected).toBe("f");
  mockDrawn.length = 0;
  live = {
    ...live,
    units: [live.units[0], unit("b", { position: { lat: 9, lng: 9 } })],
  };
  act(() => {
    store.dispatch(refreshLive());
  });
  await waitFor(() => expect(mockDrawn).toEqual(["9"]));
});

test("plans give way to what really happens", () => {
  const ships = LAYERS.find((layer) => layer.name === "Ships")!;
  const liveShips = LAYERS.find((layer) => layer.name === "Live ships")!;
  expect(layerId(ships, true)).toBe(PLANNED_SHIPS);
  expect(isLayerOn(ships, {}, false, false)).toBe(true);
  expect(isLayerOn(ships, {}, false, true)).toBe(false);
  expect(isLayerOn(ships, { Ships: true }, false, true)).toBe(false);
  expect(isLayerOn(ships, { [layerId(ships, true)]: true }, false, true)).toBe(
    true,
  );
  expect(isLayerOn(liveShips, {}, false, false)).toBe(false);
  expect(isLayerOn(liveShips, {}, false, true)).toBe(true);
});

test("carriers and ships' rings aren't left where they were planned", async () => {
  const content = (
    <>
      <ControlPointsLayer />
      <AirDefenseRangeLayer blue={false} />
      <LiveLosses />
    </>
  );
  const at = (id: string, symbolSet: string) => ({
    id,
    name: id,
    blue: false,
    position: { lat: 50, lng: 0 },
    sidc: `1006${symbolSet}00001101000000`,
    threat_ranges: [1],
    detection_ranges: [],
    // Also for those who may not move it.
    mobile: false,
  });
  const store = start(["view"], content);
  live = null;
  act(() => {
    store.dispatch({
      type: gameLoaded.type,
      payload: {
        ...EMPTY_GAME,
        control_points: [at("base", "20"), at("carrier", "30")],
        tgos: [at("sam", "10"), at("frigate", "30")],
      },
    });
    store.dispatch({ type: "ui/liveMapOpened" });
  });
  await waitFor(() => expect(fetched).toBe(1));
  const shown = () => counts().join();
  // Nothing takes their place yet. Each ring has a second one to point at.
  expect(shown()).toBe("2,4");
  live = { ...MISSION, losses: [] };
  act(() => {
    store.dispatch(refreshLive());
  });
  await waitFor(() => expect(shown()).toBe("1,2"));
  act(() => {
    store.dispatch(layerSwitched({ id: PLANNED_SHIPS, on: true }));
  });
  expect(shown()).toBe("2,4");
});

test("other windows make room for the live map", () => {
  const store = start(["view", "administer"]);
  act(() => {
    store.dispatch(screenOpened({ kind: "notes" }));
    store.dispatch({ type: "ui/liveMapOpened" });
  });
  expect(screen.queryByRole("dialog")).toBeNull();
});

test("numbers are written the way pilots say them", () => {
  expect(duration(3725)).toBe("01:02:05");
  expect(clockTime(86400 + 61)).toBe("00:01:01");
  expect(altitude(25040)).toBe("FL250");
  expect(altitude(1549)).toBe("1,500 ft");
  expect(movement(unit("a", { heading: 359.8 }))).toBe(
    "FL250, 400 kts, heading 360°",
  );
  expect(movement(unit("a", { in_air: false, speed_kts: 0 }))).toBeNull();
});

test("pictures are shared, and only what moves has a direction", () => {
  const moving = unitIcon(unit("a", { heading: 91 }));
  expect(unitIcon(unit("b", { heading: 88 }))).toBe(moving);
  expect(unitIcon(unit("b", { side: "Red" }))).not.toBe(moving);
  const still = unitIcon(unit("a", { speed_kts: 0, heading: 10 }));
  expect(unitIcon(unit("a", { speed_kts: 0, heading: 200 }))).toBe(still);
});
