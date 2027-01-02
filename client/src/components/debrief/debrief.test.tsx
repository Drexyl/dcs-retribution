import { hostLoaded } from "../../api/campaignSlice";
import type {
  DebriefAttack,
  DebriefParty,
  DetailedDebriefing,
  HostState,
} from "../../api/liberationApi";
import { screenOpened } from "../../api/uiSlice";
import { gameUnloaded } from "../../api/actions";
import { setupStore } from "../../app/store";
import Screens from "../screens/Screens";
import {
  causeOf,
  countWords,
  hitRate,
  lossesOverTime,
  nameOf,
  outcomeOf,
  tally,
  timeline,
} from "./figures";
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { Provider } from "react-redux";

const party = (changes: Partial<DebriefParty>): DebriefParty => ({
  side: "Blue",
  kind: "air",
  type: "F-16CM",
  group: null,
  flight_id: null,
  task: null,
  squadron: null,
  pilot: null,
  player: null,
  ...changes,
});

const attack = (changes: Partial<DebriefAttack>): DebriefAttack => ({
  time: 0,
  actor: 0,
  weapon: "AIM-120C",
  target: null,
  at_air: true,
  shots: 1,
  rounds: 0,
  struck: [],
  ...changes,
});

const struck = (target: number, destroyed = true, hits = 1, time = 20) => ({
  target,
  destroyed,
  hits,
  time,
});

const VIPER = { group: "Viper", flight_id: "1", squadron: "77 FS" };
const DATA: DetailedDebriefing = {
  turn: 4,
  side: "Blue",
  complete: false,
  start_clock: 51515,
  duration: 3600,
  parties: [
    party({ ...VIPER, pilot: "Lt. Smith", player: "Jane", task: "BARCAP" }),
    party({ ...VIPER, pilot: "Lt. Jones", task: "BARCAP" }),
    party({ side: "Red", type: "MiG-29S" }),
    party({ side: "Red", kind: "ground", type: null }),
    party({ side: "Red", kind: "weapon", type: null }),
    party({ side: "Neutral", type: "Yak-40" }),
  ],
  attacks: [
    attack({ time: 10, target: 2, struck: [struck(2)] }),
    attack({ time: 30, target: 2 }),
    attack({
      time: 40,
      weapon: "M-61",
      shots: 0,
      rounds: 120,
      struck: [struck(1, false, 3, 41)],
    }),
    attack({
      time: 50,
      weapon: "GBU-12",
      at_air: false,
      struck: [struck(3, true, 2, 60), struck(4, true, 0, 61)],
    }),
    attack({
      time: 70,
      actor: 3,
      weapon: null,
      shots: 0,
      struck: [struck(1, true, 1, 70)],
    }),
  ],
  losses: [
    {
      time: 20,
      victim: 2,
      killer: 0,
      weapon: "AIM-120C",
      confirmed: true,
      was_hit: true,
    },
    {
      time: 60,
      victim: 3,
      killer: 0,
      weapon: "GBU-12",
      confirmed: false,
      was_hit: true,
    },
    {
      time: 70,
      victim: 1,
      killer: 3,
      weapon: null,
      confirmed: true,
      was_hit: true,
    },
    {
      time: 1800,
      victim: 2,
      killer: null,
      weapon: null,
      confirmed: false,
      was_hit: false,
    },
  ],
  incidents: [
    { time: 1, kind: "takeoff", who: 0, place: "Hama", comment: null },
    { time: 71, kind: "ejection", who: 1, place: null, comment: null },
    { time: 90, kind: "landing", who: 0, place: null, comment: null },
    { time: 95, kind: "capture", who: 3, place: "Hatay", comment: null },
  ],
};

test("figures", () => {
  const ours = tally(DATA, DATA.attacks.slice(0, 4));
  expect(ours).toEqual({
    shots: 3,
    shotsThatHit: 2,
    rounds: 120,
    hits: 6,
    kills: 2,
    intercepted: 1,
    friendlyKills: 0,
  });
  expect(hitRate(ours)).toBeCloseTo(2 / 3);
  expect(hitRate(tally(DATA, [DATA.attacks[2]]))).toBeNull();
  const fratricide = attack({ struck: [struck(1)] });
  expect(tally(DATA, [fratricide])).toMatchObject({
    kills: 0,
    friendlyKills: 1,
  });
  const suicide = attack({ struck: [struck(0)] });
  expect(tally(DATA, [suicide])).toMatchObject({ kills: 0, friendlyKills: 0 });
  const unseen = { ...DATA.losses[2], killer: null };
  expect(causeOf(DATA, unseen)).toBe("destroyed by somebody unknown");
  expect(causeOf(DATA, DATA.losses[3])).toBe("lost");
  expect(countWords(["b", "a", "b", "c"])).toBe("2 × b, a, c");
  expect(nameOf(DATA.parties[0])).toBe("Jane (Lt. Smith), F-16CM");
  expect(nameOf(DATA.parties[3])).toBe("Unknown vehicle");
});

test("losses over time leave out neutral ones", () => {
  const data = {
    ...DATA,
    losses: [...DATA.losses, { ...DATA.losses[0], victim: 5 }],
  };
  const { times, ours, enemy } = lossesOverTime(data, 2);
  expect(times).toEqual([0, 1800, 3600]);
  expect(ours).toEqual([0, 1, 1]);
  expect(enemy).toEqual([0, 3, 3]);
});

test("the timeline tells everything in order", () => {
  expect(timeline(DATA).map((e) => e.text)).toEqual([
    "Jane (Lt. Smith), F-16CM took off from Hama",
    "Jane (Lt. Smith), F-16CM fired AIM-120C at MiG-29S",
    "Jane (Lt. Smith), F-16CM hit MiG-29S with AIM-120C",
    "MiG-29S was destroyed by Jane (Lt. Smith), F-16CM with AIM-120C",
    "Jane (Lt. Smith), F-16CM fired AIM-120C at MiG-29S",
    "Jane (Lt. Smith), F-16CM fired M-61, 120 rounds",
    "Jane (Lt. Smith), F-16CM hit Lt. Jones, F-16CM with M-61, 3 times",
    "Jane (Lt. Smith), F-16CM fired GBU-12",
    "Jane (Lt. Smith), F-16CM hit Unknown vehicle with GBU-12, 2 times",
    "Unknown vehicle was probably destroyed by Jane (Lt. Smith), F-16CM with GBU-12",
    "Jane (Lt. Smith), F-16CM shot down Missile or bomb with GBU-12",
    "Unknown vehicle hit Lt. Jones, F-16CM",
    "Lt. Jones, F-16CM was destroyed by Unknown vehicle",
    "Lt. Jones, F-16CM ejected",
    "Jane (Lt. Smith), F-16CM landed",
    "Unknown vehicle captured Hatay",
    "MiG-29S was lost",
  ]);
});

test("how flights ended", () => {
  expect(outcomeOf(DATA, 0)).toMatchObject({ text: "Landed", isLoss: false });
  expect(outcomeOf(DATA, 1)).toMatchObject({
    text: "Destroyed by Unknown vehicle, pilot ejected",
    isLoss: true,
  });
  expect(outcomeOf(DATA, 5)).toBeNull();
});

function start(hasDetails = true, details: unknown = DATA) {
  jest.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const { pathname } = new URL((input as Request).url);
    const body = pathname.endsWith("/details")
      ? details
      : { turn: 4, sides: [] };
    return new Response(JSON.stringify(body), {
      headers: { "Content-Type": "application/json" },
    });
  });
  const store = setupStore();
  store.dispatch(
    hostLoaded({
      phase: "planning",
      has_debriefing: true,
      has_details: hasDetails,
    } as HostState),
  );
  render(
    <Provider store={store}>
      <Screens />
    </Provider>,
  );
  act(() => {
    store.dispatch(screenOpened({ kind: "debriefing" }));
  });
  return store;
}

afterEach(() => jest.restoreAllMocks());

const tab = (name: string) =>
  fireEvent.click(screen.getByRole("button", { name }));
const rows = (name: string) =>
  within(screen.getByRole("table", { name }))
    .getAllByRole("row")
    .slice(1)
    .map((row) =>
      [...row.children].map((cell) => cell.textContent?.trim() ?? ""),
    );
const choose = (label: string, value: string) =>
  fireEvent.change(screen.getByLabelText(label), { target: { value } });

test("the button is only there if the log was found", async () => {
  start(false);
  await screen.findByText("Debriefing of turn 4");
  expect(screen.queryByText("Detailed debrief")).toBeNull();
});

test("all tabs", async () => {
  const store = start();
  fireEvent.click(await screen.findByText("Detailed debrief"));
  await screen.findByText("Detailed debrief of turn 4");

  // Overview
  const both = rows("Both sides");
  expect(both).toContainEqual(["Weapons launched", "3", "?"]);
  expect(both).toContainEqual(["Aircraft lost", "1", "2"]);
  expect(both).toContainEqual(["Ground units lost", "0", "1+"]);
  expect(rows("Most successful crews")).toEqual([
    ["Jane (Lt. Smith), F-16CM", "2"],
  ]);

  tab("Air to Air");
  expect(rows("By crew")).toEqual([
    [
      "Jane (Lt. Smith), F-16CM",
      "BARCAP",
      "AIM-120C, M-61",
      "2",
      "50%",
      "4",
      "1",
    ],
  ]);
  expect(rows("Each attack").map((r) => r[4])).toEqual([
    "Destroyed MiG-29S",
    "No hit",
    "Hit friendly Lt. Jones, F-16CM",
  ]);
  choose("Side", "enemy");
  expect(screen.getByText("Nobody fired at anything.")).toBeInTheDocument();

  tab("Air to Ground");
  expect(rows("Each attack")).toHaveLength(1);

  tab("Pilots and Flights");
  expect(rows("Pilots and flights")).toEqual([
    ["Viper, 77 FS"],
    ["Jane (Lt. Smith)", "F-16CM", "3", "6", "1", "1", "Landed 00:01:30"],
    [
      "Lt. Jones",
      "F-16CM",
      "0",
      "0",
      "0",
      "0",
      "Destroyed by Unknown vehicle, pilot ejected 00:01:10",
    ],
  ]);
  choose("Find a pilot, flight or squadron", "nobody");
  expect(screen.getByText("Nobody was found.")).toBeInTheDocument();

  tab("Weapons");
  expect(rows("Weapons").map((r) => [r[0], r[2], r[4], r[6]])).toEqual([
    ["AIM-120C", "2", "50%", "1"],
    ["GBU-12", "1", "100%", "1"],
    ["M-61", "-", "-", "0"],
  ]);

  choose("Side", "enemy");
  expect(rows("Weapons").map((r) => r[0])).toEqual(["Unknown weapon"]);

  tab("Timeline");
  expect(rows("Timeline")).toHaveLength(17);
  expect(rows("Timeline")[0].slice(0, 2)).toEqual(["00:00:01", "14:18:36"]);
  for (const kind of ["Shots", "Hits", "Flights and bases"]) {
    fireEvent.click(screen.getByLabelText(kind));
  }
  expect(rows("Timeline")).toHaveLength(4);
  choose("Find a name, type or weapon", "gbu");
  expect(rows("Timeline")).toHaveLength(1);

  tab("Who Killed Whom");
  expect(rows("Who killed whom")).toEqual([
    ["F-16CM", "AIM-120C, GBU-12", "2", "MiG-29S, Unknown vehicle (probably)"],
    ["Unknown vehicle", "", "1", "F-16CM"],
  ]);
  expect(rows("Lost without a known cause")).toHaveLength(1);

  // It stays when the last mission ends the campaign.
  act(() => {
    store.dispatch(gameUnloaded());
  });
  expect(screen.getByText("Detailed debrief of turn 4")).toBeInTheDocument();
});

test("long lists are shown in parts", async () => {
  start(true, {
    ...DATA,
    attacks: Array.from({ length: 250 }, (_, i) => attack({ time: i })),
  });
  fireEvent.click(await screen.findByText("Detailed debrief"));
  await screen.findByText("Detailed debrief of turn 4");
  tab("Air to Air");
  expect(rows("Each attack")).toHaveLength(200);
  fireEvent.click(screen.getByText("Show more (50 left)"));
  expect(rows("Each attack")).toHaveLength(250);
});
