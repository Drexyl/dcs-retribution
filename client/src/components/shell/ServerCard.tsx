import {
  Action,
  DcsServer,
  useControlDcsServerMutation,
  useGetDcsServerQuery,
  useInstallDcsServerHookMutation,
} from "../../api/liberationApi";
import Dialog, { Confirm } from "../screens/Dialog";
import { Icon } from "./icons";
import { useState } from "react";

const POLL_MS = 3000;

const WAITING: Record<Action, string> = {
  start: "Starting...",
  stop: "Stopping...",
  restart: "Restarting...",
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
      return "Loading a mission...";
    default:
      return `${server.state === "paused" ? "Paused" : "Running"} ${clock(server.seconds)}, ${playersOn(server.players)}`;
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

/** Runs missions on the DCS server. Only for the admin.
 *
 * It is a card on the main screen, and a strip in the window that covers it while a
 * mission is being flown.
 */
export default function ServerCard({ strip = false }: { strip?: boolean }) {
  const { data: server } = useGetDcsServerQuery(undefined, {
    pollingInterval: POLL_MS,
  });
  const [control, { isLoading }] = useControlDcsServerMutation();
  const [settingUp, setSettingUp] = useState(false);
  const [asking, setAsking] = useState<Action | null>(null);
  if (!server) {
    return null;
  }

  const { state } = server;
  const paused = state === "paused";
  const running = state === "running" || paused;
  const loading = state === "loading";
  const ready =
    !isLoading &&
    !server.waiting_for &&
    !server.restart_needed &&
    state !== "offline";
  const give = (action: Action) => control({ serverOrderRequest: { action } });
  const request = (action: Action) =>
    running ? setAsking(action) : give(action);
  const dot = state === "running" ? "ok" : loading || paused ? "warn" : "";
  const needsSetUp = server.hook !== "installed";
  const hint = server.restart_needed
    ? "Restart the DCS server to load the new script."
    : server.hook === "outdated"
      ? "The script on the server belongs to another version of this app."
      : server.problem;

  return (
    <section
      className={strip ? "server-strip" : "card server"}
      aria-label="DCS Server"
    >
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
            {running && server.our_mission && !(paused && server.replaced) ? (
              paused ? (
                <button
                  className="resume"
                  disabled={!ready}
                  title="Lets the mission run, even if nobody is on the server"
                  onClick={() => give("resume")}
                >
                  RESUME
                </button>
              ) : (
                <button
                  className="go"
                  disabled
                  title="Stop it before you start another"
                >
                  RUNNING
                </button>
              )
            ) : (
              <button
                className="go"
                disabled={!ready || loading}
                title="Loads the mission that Take Off wrote last"
                onClick={() => request("start")}
              >
                START
              </button>
            )}
            <button
              className="stop"
              disabled={!ready || state === "stopped"}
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
          </>
        )}
      </div>
      {hint && (
        <p className={hint === server.problem ? "problem" : "muted"}>{hint}</p>
      )}
      {settingUp && (
        <SetUp server={server} onClose={() => setSettingUp(false)} />
      )}
      {asking && (
        <Confirm
          title={`${capitalized(asking)} the mission`}
          action={capitalized(asking)}
          onCancel={() => setAsking(null)}
          onConfirm={() => give(asking)}
        >
          <p>
            This ends the mission that is loaded, with{" "}
            {playersOn(server.players)} on the server.
          </p>
        </Confirm>
      )}
    </section>
  );
}
