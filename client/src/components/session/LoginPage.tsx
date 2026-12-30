import { describeError } from "../../api/baseApi";
import { AccountId, useLoginMutation } from "../../api/liberationApi";
import { selectNotice, sessionStarted } from "../../api/sessionSlice";
import { useAppDispatch, useAppSelector } from "../../app/hooks";
import { ACCOUNT_IDS, ACCOUNT_NAMES } from "./accounts";
import { FormEvent, useState } from "react";

export default function LoginPage() {
  const dispatch = useAppDispatch();
  const notice = useAppSelector(selectNotice);
  const [login, { error, isLoading }] = useLoginMutation();
  const [account, setAccount] = useState<AccountId>("blue-commander");
  const [password, setPassword] = useState("");

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const result = await login({ loginJs: { account, password } });
    setPassword("");
    if ("data" in result) {
      dispatch(sessionStarted(result.data));
    }
  };

  const message = error ? describeError(error) : notice;
  return (
    <main className="login">
      <form className="login-card" onSubmit={submit}>
        <h1>DCS:Reckoning</h1>
        <label>
          Account
          <select
            name="username"
            autoComplete="username"
            value={account}
            onChange={(e) => setAccount(e.target.value as AccountId)}
          >
            {ACCOUNT_IDS.map((id) => (
              <option key={id} value={id}>
                {ACCOUNT_NAMES[id]}
              </option>
            ))}
          </select>
        </label>
        <label>
          Password
          <input
            type="password"
            name="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </label>
        {message && <p role="alert">{message}</p>}
        <button className="primary" disabled={isLoading}>
          {isLoading ? "Signing in…" : "Sign in"}
        </button>
        <p className="hint">
          Forgotten your password? Ask the campaign's admin to set a new one.
        </p>
      </form>
    </main>
  );
}
