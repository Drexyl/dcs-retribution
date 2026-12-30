import backend, { WEBSOCKET_URL } from "../api/backend";
import { CampaignFeed } from "../api/gamestate";
import { sessionEnded } from "../api/sessionSlice";
import { useAppDispatch } from "../app/hooks";
import { useEffect } from "react";

const FIRST_RETRY_MS = 500;
const MAX_RETRY_MS = 30_000;
// Matches WS_SIGNED_OUT in game/server/auth/dependencies.py.
const SIGNED_OUT = 4401;

/**
 * Loads the campaign and keeps it up to date.
 *
 * The campaign is loaded every time the connection opens, because the server
 * doesn't keep events for clients that aren't connected.
 */
export const useEventStream = () => {
  const dispatch = useAppDispatch();

  useEffect(() => {
    const feed = new CampaignFeed(dispatch);
    let socket: WebSocket;
    let retry: ReturnType<typeof setTimeout> | undefined;
    let delay = FIRST_RETRY_MS;
    let connectedBefore = false;
    let stopped = false;

    // Browsers don't say why a connection was refused, so ask.
    const signedOut = () =>
      backend.get("/session").then(
        (response) => response.data === null,
        () => false
      );

    const connect = () => {
      let opened = false;
      socket = new WebSocket(WEBSOCKET_URL);
      socket.onopen = () => {
        opened = true;
        delay = FIRST_RETRY_MS;
        feed.reload(!connectedBefore);
        connectedBefore = true;
      };
      socket.onmessage = (message: MessageEvent) => {
        feed.receive(JSON.parse(message.data));
      };
      socket.onclose = async (event: CloseEvent) => {
        if (stopped) {
          return;
        }
        const ended = event.code === SIGNED_OUT || (!opened && (await signedOut()));
        if (stopped) {
          return;
        }
        if (ended) {
          dispatch(sessionEnded());
          return;
        }
        retry = setTimeout(connect, delay);
        delay = Math.min(delay * 2, MAX_RETRY_MS);
      };
    };
    connect();

    return () => {
      stopped = true;
      clearTimeout(retry);
      feed.stop();
      socket.close();
    };
  }, [dispatch]);
};

export default useEventStream;
