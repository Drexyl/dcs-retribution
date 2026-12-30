import { describeError } from "../../api/baseApi";
import {
  Account,
  useDisableAccountMutation,
  useListAccountsQuery,
  useSetAccountPasswordMutation,
} from "../../api/liberationApi";
import { ACCOUNT_NAMES } from "../session/accounts";
import { FormEvent, useState } from "react";

const ROLE_SUMMARIES: Record<string, string> = {
  admin: "Sees and controls everything",
  commander: "Runs their whole side",
  general: "Plans missions for their side",
  officer: "Views their side only",
};

function AccountRow(props: { account: Account; refetch: () => void }) {
  const { account, refetch } = props;
  const [password, setPassword] = useState("");
  const [saved, setSaved] = useState(false);
  const [setAccountPassword, { error, isLoading }] =
    useSetAccountPasswordMutation();
  const [disable] = useDisableAccountMutation();
  const name = ACCOUNT_NAMES[account.id];

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const result = await setAccountPassword({
      accountId: account.id,
      passwordJs: { password },
    });
    if ("data" in result) {
      setPassword("");
      setSaved(true);
      refetch();
    }
  };

  let state = "Off";
  if (account.enabled) {
    state = account.internet_ok ? "On" : "On (password too short for internet)";
  }
  return (
    <li>
      <div className="account-name">
        <strong>{name}</strong>
        <span>{ROLE_SUMMARIES[account.id.split("-").pop() ?? ""]}</span>
      </div>
      <span className="account-state">{state}</span>
      <form onSubmit={submit}>
        <input
          type="password"
          aria-label={`New password for ${name}`}
          placeholder={account.enabled ? "New password" : "Password"}
          autoComplete="new-password"
          value={password}
          onChange={(e) => {
            setPassword(e.target.value);
            setSaved(false);
          }}
        />
        <button disabled={isLoading || password === ""}>
          {account.enabled ? "Change" : "Turn on"}
        </button>
        {account.enabled && (
          <button
            type="button"
            onClick={async () => {
              await disable({ accountId: account.id });
              setSaved(false);
              refetch();
            }}
          >
            Turn off
          </button>
        )}
      </form>
      {error && <p role="alert">{describeError(error)}</p>}
      {saved && <p role="status">Password saved.</p>}
    </li>
  );
}

export default function AccountsSection() {
  const { data, refetch } = useListAccountsQuery(undefined, {
    refetchOnMountOrArgChange: true,
  });
  return (
    <section>
      <p>
        An account works once you give it a password. Use at least 8 characters,
        or 12 for access from the internet. Changing a password signs that
        account out everywhere.
      </p>
      <ul className="accounts">
        {data?.map((account) => (
          <AccountRow key={account.id} account={account} refetch={refetch} />
        ))}
      </ul>
    </section>
  );
}
