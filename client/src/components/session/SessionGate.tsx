import {
  useLazyGetSessionQuery,
  useRedeemDesktopTokenMutation,
} from "../../api/sessionApi";
import {
  selectSession,
  selectSessionChecked,
  sessionStarted,
} from "../../api/sessionSlice";
import { useAppDispatch, useAppSelector } from "../../app/hooks";
import LoginPage from "./LoginPage";
import "./session.css";
import { ReactNode, useCallback, useEffect, useRef, useState } from "react";

const DESKTOP_PREFIX = "#desktop=";

/** Shows the sign-in page until the server says who we are. */
export default function SessionGate(props: { children: ReactNode }) {
  const dispatch = useAppDispatch();
  const session = useAppSelector(selectSession);
  const checked = useAppSelector(selectSessionChecked);
  const [getSession] = useLazyGetSessionQuery();
  const [redeemDesktopToken] = useRedeemDesktopTokenMutation();
  const [failed, setFailed] = useState(false);

  const check = useCallback(async () => {
    setFailed(false);
    try {
      const { hash, pathname, search } = window.location;
      if (hash.startsWith(DESKTOP_PREFIX)) {
        // The app's own window signs in with a one-time token.
        window.history.replaceState(null, "", pathname + search);
        const token = hash.slice(DESKTOP_PREFIX.length);
        const redeemed = await redeemDesktopToken({ desktopTokenJs: { token } });
        if ("data" in redeemed) {
          dispatch(sessionStarted(redeemed.data));
          return;
        }
      }
      dispatch(sessionStarted(await getSession().unwrap()));
    } catch (error) {
      setFailed(true);
    }
  }, [dispatch, getSession, redeemDesktopToken]);

  // StrictMode runs effects twice in development, but the token works once.
  const started = useRef(false);
  useEffect(() => {
    if (!started.current) {
      started.current = true;
      check();
    }
  }, [check]);

  if (failed) {
    return (
      <main className="login">
        <div className="login-card">
          <h1>DCS:Reckoning</h1>
          <p role="alert">The app isn't answering.</p>
          <button className="primary" onClick={check}>
            Try again
          </button>
        </div>
      </main>
    );
  }
  if (!checked) {
    return <main className="login" aria-busy="true" />;
  }
  return session === null ? <LoginPage /> : <>{props.children}</>;
}
