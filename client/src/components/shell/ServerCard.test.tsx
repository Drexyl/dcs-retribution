import { DcsServer } from "../../api/liberationApi";
import { setupStore } from "../../app/store";
import ServerCard from "./ServerCard";
import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { Provider } from "react-redux";

const SERVER: DcsServer = {
  state: "running",
  hook: "installed",
  hook_path: "C:\\Saved Games\\DCS\\Scripts\\Hooks\\ReckoningServer.lua",
  restart_needed: false,
  mission: "retribution_nextturn.miz",
  our_mission: true,
  replaced: false,
  seconds: 4980,
  players: 0,
  waiting_for: null,
  problem: null,
};

let posts: { path: string; body: any }[];

async function start(changes: Partial<DcsServer>) {
  posts = [];
  jest.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const request = input as Request;
    const { pathname } = new URL(request.url);
    if (request.method === "POST") {
      const text = await request.clone().text();
      posts.push({
        path: pathname.replace("/api", ""),
        body: text && JSON.parse(text),
      });
      return new Response(null, { status: 204 });
    }
    return new Response(JSON.stringify({ ...SERVER, ...changes }), {
      headers: { "Content-Type": "application/json" },
    });
  });
  const store = setupStore();
  const { unmount } = render(
    <Provider store={store}>
      <ServerCard />
    </Provider>,
  );
  await screen.findByRole("region", { name: "DCS Server" });
  return unmount;
}

const button = (name: string) => screen.getByRole("button", { name });
const actions = () => posts.map((p) => p.body?.action ?? p.path);

afterEach(() => jest.restoreAllMocks());

test("a server without the script is set up first", async () => {
  await start({ state: "offline", hook: "missing" });
  expect(screen.getByText("Not set up")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "START" })).toBeNull();
  fireEvent.click(button("SET UP"));
  expect(screen.getByText(SERVER.hook_path)).toBeInTheDocument();
  fireEvent.click(button("Install"));
  await screen.findByText(/Restart the DCS server once/);
  expect(actions()).toEqual(["/host/dcs-server-hook"]);
});

test("a stopped server starts without questions", async () => {
  await start({ state: "stopped" });
  expect(button("STOP")).toBeDisabled();
  expect(button("RESTART")).toBeDisabled();
  fireEvent.click(button("START"));
  await waitFor(() => expect(actions()).toEqual(["start"]));
});

test("ending a mission that runs is confirmed", async () => {
  await start({ players: 2 });
  expect(screen.getByText("Running 1:23, 2 players")).toBeInTheDocument();
  fireEvent.click(button("RESTART"));
  const dialog = within(screen.getByRole("dialog"));
  expect(dialog.getByText(/with 2 players on the server/)).toBeInTheDocument();
  expect(posts).toEqual([]);
  fireEvent.click(dialog.getByRole("button", { name: "Restart" }));
  await waitFor(() => expect(actions()).toEqual(["restart"]));
});

test("our mission has to be stopped before it is started again", async () => {
  await start({});
  expect(button("RUNNING")).toBeDisabled();
  expect(screen.queryByRole("button", { name: "START" })).toBeNull();
  expect(button("STOP")).toBeEnabled();
});

test("a paused mission is resumed without questions", async () => {
  await start({ state: "paused" });
  expect(screen.getByText("Paused 1:23, 0 players")).toBeInTheDocument();
  expect(button("STOP")).toBeEnabled();
  expect(button("RESTART")).toBeEnabled();
  fireEvent.click(button("RESUME"));
  await waitFor(() => expect(actions()).toEqual(["resume"]));
});

test("the mission of an earlier Take Off isn't resumed", async () => {
  await start({ state: "paused", replaced: true });
  expect(screen.queryByRole("button", { name: "RESUME" })).toBeNull();
  expect(button("START")).toBeEnabled();
});

test("another mission on the server can be replaced", async () => {
  await start({ our_mission: false, mission: "other.miz" });
  fireEvent.click(button("START"));
  expect(posts).toEqual([]);
  fireEvent.click(
    within(screen.getByRole("dialog")).getByRole("button", { name: "Start" }),
  );
  await waitFor(() => expect(actions()).toEqual(["start"]));
});

test("nothing can be ordered while the server is busy or gone", async () => {
  for (const changes of [
    { state: "offline", mission: null, our_mission: false },
    { waiting_for: "stop", our_mission: false },
    { restart_needed: true, our_mission: false },
  ] as Partial<DcsServer>[]) {
    const unmount = await start(changes);
    for (const name of ["START", "STOP", "RESTART"]) {
      expect(button(name)).toBeDisabled();
    }
    unmount();
  }
});

test("loading can be stopped", async () => {
  await start({ state: "loading" });
  expect(button("START")).toBeDisabled();
  expect(button("RESTART")).toBeDisabled();
  fireEvent.click(button("STOP"));
  await waitFor(() => expect(actions()).toEqual(["stop"]));
});

test("problems are told", async () => {
  await start({ problem: "DCS refused to load the mission." });
  expect(
    screen.getByText("DCS refused to load the mission."),
  ).toBeInTheDocument();
});
