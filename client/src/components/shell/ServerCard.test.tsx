import { hostLoaded } from "../../api/campaignSlice";
import { DcsServer, HostState } from "../../api/liberationApi";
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
  seconds: 4980,
  runs_campaign: true,
  run: 7,
  stuck: false,
  players: 0,
  waiting_for: null,
  problem: null,
  can_start: true,
};

let posts: { path: string; body: any }[];

async function start(changes: Partial<DcsServer>, phase = "flying") {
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
  store.dispatch(hostLoaded({ phase } as Partial<HostState> as HostState));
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

test("there has to be a mission to start", async () => {
  await start({ state: "stopped", can_start: false }, "planning");
  expect(button("START")).toBeDisabled();
});

test("ending a mission that runs is confirmed", async () => {
  await start({ players: 2 });
  expect(screen.getByText("Running 1:23, 2 players")).toBeInTheDocument();
  fireEvent.click(button("RESTART"));
  const dialog = within(screen.getByRole("dialog"));
  expect(dialog.getByText(/2 players on the server/)).toBeInTheDocument();
  expect(posts).toEqual([]);
  fireEvent.click(dialog.getByRole("button", { name: "Restart" }));
  await waitFor(() => expect(actions()).toEqual(["restart"]));
});

test("starting again throws away results that wait", async () => {
  await start({ state: "stopped" }, "over");
  fireEvent.click(button("START"));
  expect(screen.getByText(/waiting to be accepted/)).toBeInTheDocument();
});

test("so does restarting, and what was seen is sent along", async () => {
  await start({}, "over");
  fireEvent.click(button("RESTART"));
  expect(screen.getByText(/waiting to be accepted/)).toBeInTheDocument();
  fireEvent.click(button("Restart"));
  await waitFor(() =>
    expect(posts[0]?.body).toEqual({ action: "restart", run: 7 }),
  );
});

test("a server that is stuck can be stopped", async () => {
  await start({ state: "loading", stuck: true });
  expect(button("START")).toBeDisabled();
  fireEvent.click(button("STOP"));
  await waitFor(() => expect(actions()).toEqual(["stop"]));
});

test("a paused server resumes at once", async () => {
  await start({ state: "paused" });
  fireEvent.click(button("RESUME"));
  await waitFor(() => expect(actions()).toEqual(["resume"]));
});

test("nothing can be ordered while the server is busy or gone", async () => {
  for (const changes of [
    { state: "loading" },
    { state: "offline" },
    { waiting_for: "stop" },
  ] as Partial<DcsServer>[]) {
    const unmount = await start(changes);
    for (const name of ["START", "STOP", "RESTART"]) {
      expect(button(name)).toBeDisabled();
    }
    unmount();
  }
});

test("problems are told", async () => {
  await start({ problem: "DCS refused to load the mission." });
  expect(
    screen.getByText("DCS refused to load the mission."),
  ).toBeInTheDocument();
});
