import { selectHost } from "../../api/campaignSlice";
import {
  Action,
  DcsServer,
  useControlDcsServerMutation,
  useGetDcsServerQuery,
  useInstallDcsServerHookMutation,
} from "../../api/liberationApi";
import { useAppSelector } from "../../app/hooks";
import Dialog, { Confirm } from "../screens/Dialog";
import { Icon } from "./icons";
import { useState } from "react";

const POLL_MS = 3000;

const WAITING: Record<Action, string> = {
  start: "Starting...",
  stop: "Stopping...",
  restart: "Restarting...",
  pause: "Pausing...",
  resume: "Resuming...",
};

function clock(seconds: number) {
  const minutes = Math.floor(seconds / 60);
  const rest = String(minutes % 60).padStart(2, "0");
  return `${Math.floor(minutes / 60)}:${rest}`;
}

const capitalized = (word: string) => word[0].toUpperCase() + word.slice(1);

const playersOn = (count: number) =>
  `${count} ${count === 1 ? "player" : "players"}`;

function describe(server: DcsServer) {
  if (server.waiting_for) {
    return WAITING[server.waiting_for];
  }
  switch (server.state) {
    case "offline":
      return server.hook === "missing" ? "Not set up" : "Not connected";
    case "stopped":
      return "No mission running";
    case "loading":
      return server.stuck
        ? "Stuck while loading. Stop it."
        : "Loading a mission...";
    default: {
      const state = server.state === "paused" ? "Paused" : "Running";
      return `${state} ${clock(server.seconds)}, ${playersOn(server.players)}`;
    }
  }
}

function SetUp(props: { server: DcsServer; onClose: () => void }) {
  const [install, { isLoading, isSuccess }] = useInstallDcsServerHookMutation();
  return (
    <Dialog
      title="Set up server control"
      label="Set up server control"
      onClose={props.onClose}
      footer={
        isSuccess ? (
          <button onClick={props.onClose}>Close</button>
        ) : (
          <>
            <button onClick={props.onClose}>Cancel</button>
            <button
              className="go"
              disabled={isLoading}
              onClick={() => install()}
            >
              Install
            </button>
          </>
        )
      }
    >
      {isSuccess ? (
        <p>
          Installed. Restart the DCS server once, so that it loads the script.
          It shows here as soon as it is connected.
        </p>
      ) : (
        <>
          <p>
            A small script in the DCS server&apos;s folder lets this app start,
            stop and restart missions. It opens no network port. To remove it,
            delete the file.
          </p>
          <p>
            <code className="path">{props.server.hook_path}</code>
          </p>
          <p>
            That folder is set under Settings, Preferences. It must be the one
            that the DCS server uses.
          </p>
        </>
      )}
    </Dialog>
  );
}

/** What to ask before doing it, if anybody would lose something. */
function warning(action: Action, server: DcsServer, over: boolean) {
  const running = server.state === "running" || server.state === "paused";
  const lost: string[] = [];
  if (running && action !== "stop") {
    lost.push("The mission that is running ends, and its results don't count.");
  } else if (running) {
    lost.push("The mission that is running ends.");
  }
  if (running && server.players > 0) {
    lost.push(`${playersOn(server.players)} on the server will be affected.`);
  }
  if (
    over &&
    (action === "start" || (action === "restart" && server.runs_campaign))
  ) {
    lost.push("The results that are waiting to be accepted are thrown away.");
  }
  return lost;
}

/** Runs missions on the DCS server. Only for the admin. */
export default function ServerCard() {
  const { data: server } = useGetDcsServerQuery(undefined, {
    pollingInterval: POLL_MS,
  });
  const over = useAppSelector(selectHost)?.phase === "over";
  const [control, { isLoading }] = useControlDcsServerMutation();
  const [settingUp, setSettingUp] = useState(false);
  const [asking, setAsking] = useState<{ action: Action; run: number } | null>(
    null,
  );
  if (!server) {
    return null;
  }

  const { state } = server;
  const running = state === "running" || state === "paused";
  const ready =
    !isLoading && !server.waiting_for && (running || state === "stopped");
  // If another mission has started since the question was asked, it is refused.
  const give = (action: Action, run = server.run) =>
    control({ serverOrderRequest: { action, run } });
  const request = (action: Action) => {
    if (warning(action, server, over).length > 0) {
      setAsking({ action, run: server.run });
    } else {
      give(action);
    }
  };
  const dot = running ? "ok" : state === "loading" ? "warn" : "";
  const needsSetUp = server.hook !== "installed";
  const hint =
    server.problem ??
    (server.hook === "outdated"
      ? "The script on the server belongs to another version of this app."
      : server.restart_needed
        ? "Restart the DCS server to load the new script."
        : null);

  return (
    <section className="card server" aria-label="DCS Server">
      <h2>
        <Icon name="server" />
        DCS Server
      </h2>
      <p title={server.mission ?? undefined}>
        <span className={`dot ${dot}`} />
        {describe(server)}
      </p>
      <div className="proceed-row">
        {needsSetUp && (
          <button onClick={() => setSettingUp(true)}>
            {server.hook === "missing" ? "SET UP" : "UPDATE"}
          </button>
        )}
        {(!needsSetUp || state !== "offline") && (
          <>
            <button
              className="go"
              disabled={!ready || !server.can_start}
              title={
                server.can_start
                  ? "Loads this turn's mission"
                  : "Take off first, so that there is a mission"
              }
              onClick={() => request("start")}
            >
              START
            </button>
            <button
              className="stop"
              disabled={!(ready && running) && !(server.stuck && !isLoading)}
              onClick={() => request("stop")}
            >
              STOP
            </button>
            <button
              disabled={!ready || !running}
              title="Starts the mission that is running from the beginning"
              onClick={() => request("restart")}
            >
              RESTART
            </button>
            {running && (
              <button
                disabled={!ready}
                onClick={() => give(state === "paused" ? "resume" : "pause")}
              >
                {state === "paused" ? "RESUME" : "PAUSE"}
              </button>
            )}
          </>
        )}
      </div>
      {hint && <p className={server.problem ? "problem" : "muted"}>{hint}</p>}
      {settingUp && (
        <SetUp server={server} onClose={() => setSettingUp(false)} />
      )}
      {asking && (
        <Confirm
          title={`${capitalized(asking.action)} the mission`}
          action={capitalized(asking.action)}
          onCancel={() => setAsking(null)}
          onConfirm={() => give(asking.action, asking.run)}
        >
          {warning(asking.action, server, over).map((line) => (
            <p key={line}>{line}</p>
          ))}
        </Confirm>
      )}
    </section>
  );
}
