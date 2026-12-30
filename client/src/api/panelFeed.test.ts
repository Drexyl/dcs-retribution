import { setupStore } from "../app/store";
import backend from "./backend";
import type { GameUpdateEvents } from "./eventstream";
import { PANEL_RETRY_MS, PanelFeed } from "./panelFeed";
import { sessionStarted } from "./sessionSlice";

const settle = () => new Promise((resolve) => setTimeout(resolve, 0));
const changed = (what: Partial<GameUpdateEvents>) => what as GameUpdateEvents;

function serve(answers: Record<string, unknown>) {
  const asked: string[] = [];
  jest.spyOn(backend, "get").mockImplementation(async (path: string) => {
    asked.push(path);
    return { data: answers[path] } as any;
  });
  return asked;
}

afterEach(() => jest.restoreAllMocks());

test("only what changed is fetched, and messages only when there are new ones", async () => {
  const overview = { campaign: "Test", message_count: 1 };
  const answers = { "/overview": overview, "/messages": [], "/ato/": [] };
  const asked = serve(answers);
  const feed = new PanelFeed(setupStore().dispatch);
  feed.refresh();
  await settle();
  expect(asked.sort()).toEqual(["/ato/", "/messages", "/overview"]);

  asked.length = 0;
  feed.receive(changed({ status_changed: true, ato_changed: false }));
  await settle();
  expect(asked).toEqual(["/overview"]);

  asked.length = 0;
  answers["/overview"] = { ...overview, message_count: 2 };
  feed.receive(changed({ status_changed: true, ato_changed: true }));
  await settle();
  expect(asked.sort()).toEqual(["/ato/", "/messages", "/overview"]);
});

test("a change during a load causes one more load", async () => {
  const waiting: (() => void)[] = [];
  jest
    .spyOn(backend, "get")
    .mockImplementation(
      () =>
        new Promise((resolve) =>
          waiting.push(() => resolve({ data: [] } as any)),
        ),
    );
  const feed = new PanelFeed(setupStore().dispatch);
  const event = changed({ ato_changed: true });
  feed.receive(event);
  feed.receive(event);
  feed.receive(event);
  expect(waiting).toHaveLength(1);
  waiting[0]();
  await settle();
  expect(waiting).toHaveLength(2);
  waiting[1]();
  await settle();
  expect(waiting).toHaveLength(2);
});

test("nothing arrives after signing out", async () => {
  serve({ "/overview": { message_count: 0 }, "/messages": [], "/ato/": [{}] });
  const store = setupStore();
  const feed = new PanelFeed(store.dispatch);
  feed.refresh();
  feed.stop();
  await settle();
  expect(store.getState().campaign.overview).toBeNull();
  expect(store.getState().campaign.atos).toEqual([]);
});

test("the app's own window also asks about the simulation", async () => {
  const state = { show_sim_speed: true, sim_speed: 0, sim_speeds: [0] };
  serve({
    "/overview": null,
    "/messages": [],
    "/ato/": [],
    "/qt/state": state,
  });
  const store = setupStore();
  store.dispatch(
    sessionStarted({ desktop: true, permissions: ["administer"] } as any),
  );
  new PanelFeed(store.dispatch).refresh();
  await settle();
  await settle();
  expect(store.getState().campaign.desktop).toEqual(state);
});

test("a failed load is tried again", async () => {
  jest.useFakeTimers();
  const flush = async () => {
    for (let i = 0; i < 10; i++) {
      await Promise.resolve();
    }
  };
  try {
    const get = jest.spyOn(backend, "get").mockRejectedValue(new Error("down"));
    const store = setupStore();
    new PanelFeed(store.dispatch).receive(changed({ ato_changed: true }));
    await flush();
    expect(get).toHaveBeenCalledTimes(1);
    get.mockResolvedValue({ data: [{ side: "Blue", packages: [] }] });
    jest.advanceTimersByTime(PANEL_RETRY_MS);
    await flush();
    expect(store.getState().campaign.atos).toHaveLength(1);
  } finally {
    jest.useRealTimers();
  }
});
