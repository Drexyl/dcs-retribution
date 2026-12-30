import {
  AccountId,
  useLogoutMutation,
  useViewAsMutation,
} from "../../api/liberationApi";
import { selectCan, selectSession } from "../../api/sessionSlice";
import { useAppSelector } from "../../app/hooks";
import AdminPanel from "../admin/AdminPanel";
import { ACCOUNT_IDS, ACCOUNT_NAMES } from "./accounts";
import { useState } from "react";

// Starting afresh is the surest way to forget what the last identity could see.
const startAfresh = () => window.location.reload();

export default function SessionBar(props: { inHeader?: boolean }) {
  const session = useAppSelector(selectSession);
  const isAdmin = useAppSelector(selectCan("administer"));
  const [logout] = useLogoutMutation();
  const [viewAs] = useViewAsMutation();
  const [adminOpen, setAdminOpen] = useState(false);

  if (session === null) {
    return null;
  }

  return (
    <>
      <div className={`session-bar ${props.inHeader ? "in-header" : ""}`}>
        {!session.desktop && (
          <span className="session-name">{ACCOUNT_NAMES[session.account]}</span>
        )}
        {session.account === "admin" && (
          <label>
            View as
            <select
              value={session.viewing_as ?? "admin"}
              onChange={async (e) => {
                const account = e.target.value as AccountId;
                await viewAs({
                  viewAsJs: { account: account === "admin" ? null : account },
                });
                startAfresh();
              }}
            >
              {ACCOUNT_IDS.map((id) => (
                <option key={id} value={id}>
                  {ACCOUNT_NAMES[id]}
                </option>
              ))}
            </select>
          </label>
        )}
        {isAdmin && !props.inHeader && (
          <button onClick={() => setAdminOpen(true)}>Accounts &amp; access</button>
        )}
        {!session.desktop && (
          <button
            onClick={async () => {
              await logout();
              startAfresh();
            }}
          >
            Sign out
          </button>
        )}
      </div>
      {adminOpen && isAdmin && (
        <AdminPanel onClose={() => setAdminOpen(false)} />
      )}
    </>
  );
}
