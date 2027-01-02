import { setupStore } from "../app/store";
import backend from "./backend";
import { GameUpdateEvents } from "./eventstream";
import { registerFlights } from "./flightsSlice";
import { CampaignFeed } from "./gamestate";
import { Flight, Game } from "./liberationApi";
import { sessionEnded } from "./sessionSlice";

const flight = (revision: string): Flight => ({
  id: "1",
  blue: true,
  position: null,
  sidc: "",
  waypoints: null,
  revision,
});

const game = (revision: string) =>
  ({
    control_points: [],
    tgos: [],
    downed_pilots: [],
    supply_routes: [],
    front_lines: [],
    flights: [flight(revision)],
    iads_network: { advanced: false, connections: [] },
    threat_zones: {},
    navmeshes: { blue: { polys: [] }, red: { polys: [] } },
    map_center: null,
    unculled_zones: [],
    map_zones: { inclusion: [], exclusion: [], sea: [] },
  } as unknown as Game);

const events = (changes: Partial<GameUpdateEvents>): GameUpdateEvents => ({
  updated_flight_positions: {},
  new_combats: [],
  updated_combats: [],
  ended_combats: [],
  navmesh_updates: [],
  updated_unculled_zones: [],
  threat_zones_updated: [],
  new_flights: [],
  updated_flights: [],
  deleted_flights: [],
  selected_flight: null,
  deselected_flight: false,
  updated_front_lines: [],
  deleted_front_lines: [],
  updated_tgos: [],
  updated_control_points: [],
  updated_iads: [],
  deleted_iads: [],
  updated_supply_routes: [],
  reset_on_map_center: null,
  game_unloaded: false,
  new_turn: false,
  ato_changed: false,
  status_changed: false,
  live_changed: false,
  ...changes,
});

/** Answers each load by hand, so tests choose the order. */
function manualLoads() {
  const answers: ((game: Game) => void)[] = [];
  jest
    .spyOn(backend, "get")
    .mockImplementation(
      () =>
        new Promise((resolve) =>
          answers.push((data) => resolve({ data } as any))
        )
    );
  return answers;
}

const settle = () => new Promise((resolve) => setTimeout(resolve, 0));

afterEach(() => jest.restoreAllMocks());

test("a change that arrives during loading survives it", async () => {
  const answers = manualLoads();
  const store = setupStore();
  const feed = new CampaignFeed(store.dispatch);
  feed.reload(true);
  feed.receive(events({ updated_flights: [flight("1.1")] }));
  answers[0](game("1.0"));
  await settle();
  expect(store.getState().flights.flights["1"].revision).toBe("1.1");
});

test("a late answer from before the new turn is ignored", async () => {
  const answers = manualLoads();
  const store = setupStore();
  const feed = new CampaignFeed(store.dispatch);
  feed.reload(true);
  feed.receive(events({ new_turn: true }));
  answers[1](game("2.0"));
  await settle();
  answers[0](game("1.0"));
  await settle();
  expect(store.getState().flights.flights["1"].revision).toBe("2.0");
});

test("signing out forgets the campaign", () => {
  const store = setupStore();
  store.dispatch(registerFlights([flight("1.0")]));
  store.dispatch(sessionEnded());
  expect(store.getState().flights.flights).toEqual({});
});
