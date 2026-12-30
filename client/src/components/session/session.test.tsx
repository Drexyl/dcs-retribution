import { Session } from "../../api/liberationApi";
import { noticeShown, sessionEnded, sessionStarted } from "../../api/sessionSlice";
import { setupStore } from "../../app/store";
import SessionBar from "./SessionBar";
import SessionGate from "./SessionGate";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { StrictMode } from "react";
import { Provider } from "react-redux";

const officer: Session = {
  account: "red-officer",
  role: "officer",
  side: "Red",
  permissions: ["view"],
  desktop: false,
  viewing_as: null,
};

const admin: Session = {
  account: "admin",
  role: "admin",
  side: null,
  permissions: [
    "view",
    "plan_missions",
    "command_side",
    "mark_ready",
    "administer",
  ],
  desktop: true,
  viewing_as: null,
};

type Answer = { status?: number; body: unknown };
let requests: { path: string; method: string; body: string }[];

function serve(answer: (path: string) => Answer) {
  requests = [];
  jest
    .spyOn(globalThis, "fetch")
    .mockImplementation(async (input: RequestInfo | URL) => {
      const request = input as Request;
      const path = new URL(request.url).pathname;
      requests.push({
        path,
        method: request.method,
        body: await request.clone().text(),
      });
      const { status = 200, body } = answer(path);
      return new Response(JSON.stringify(body), {
        status,
        headers: { "Content-Type": "application/json" },
      });
    });
}

function renderGate() {
  const store = setupStore();
  render(
    <StrictMode>
      <Provider store={store}>
        <SessionGate>campaign map</SessionGate>
      </Provider>
    </StrictMode>
  );
  return store;
}

afterEach(() => {
  jest.restoreAllMocks();
  window.location.hash = "";
});

test("the app's own window signs in once with its token", async () => {
  window.location.hash = "#desktop=secret-token";
  serve(() => ({ body: admin }));
  renderGate();
  await screen.findByText("campaign map");
  expect(requests).toEqual([
    {
      path: "/api/session/desktop",
      method: "POST",
      body: JSON.stringify({ token: "secret-token" }),
    },
  ]);
  expect(window.location.href).not.toContain("secret-token");
});

test("a visitor signs in, and returns to the page when signed out", async () => {
  serve((path) => ({ body: path === "/api/session" ? null : officer }));
  const store = renderGate();
  fireEvent.change(await screen.findByLabelText("Account"), {
    target: { value: "red-officer" },
  });
  fireEvent.change(screen.getByLabelText("Password"), {
    target: { value: "hunter2!" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
  await screen.findByText("campaign map");
  expect(JSON.parse(requests[1].body)).toEqual({
    account: "red-officer",
    password: "hunter2!",
  });

  act(() => {
    store.dispatch(sessionEnded());
  });
  expect(screen.queryByText("campaign map")).toBeNull();
  expect(screen.getByRole("alert")).toHaveTextContent(/signed out/);
});

test("a wrong password shows the reason and clears the box", async () => {
  serve((path) =>
    path === "/api/session"
      ? { body: null }
      : { status: 401, body: { detail: "Wrong account or password." } }
  );
  renderGate();
  const box = await screen.findByLabelText("Password");
  fireEvent.change(box, { target: { value: "nope" } });
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Wrong account or password."
  );
  await waitFor(() => expect(box).toHaveValue(""));
});

test("only the admin is offered admin tools", () => {
  const store = setupStore();
  store.dispatch(sessionStarted(officer));
  render(
    <Provider store={store}>
      <SessionBar />
    </Provider>
  );
  expect(screen.getByText("Red Officer")).toBeInTheDocument();
  expect(screen.queryByLabelText("View as")).toBeNull();
  expect(screen.queryByText(/Accounts & access/)).toBeNull();

  act(() => {
    store.dispatch(sessionStarted(admin));
  });
  expect(screen.getByLabelText("View as")).toBeInTheDocument();
  expect(screen.getByText(/Accounts & access/)).toBeInTheDocument();
  expect(screen.queryByText("Sign out")).toBeNull();
});

test("a new notice replaces the last one", () => {
  const store = setupStore();
  store.dispatch(noticeShown("first"));
  store.dispatch(noticeShown("second"));
  expect(store.getState().session.notice).toBe("second");
});
