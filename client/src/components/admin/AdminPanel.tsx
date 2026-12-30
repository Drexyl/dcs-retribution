import AccountsSection from "./AccountsSection";
import ActivitySection from "./ActivitySection";
import NetworkSection from "./NetworkSection";
import { useEffect, useRef, useState } from "react";

const TABS = {
  accounts: { title: "Accounts", content: <AccountsSection /> },
  access: { title: "Web access", content: <NetworkSection /> },
  activity: { title: "Activity", content: <ActivitySection /> },
};

type Tab = keyof typeof TABS;

export default function AdminPanel(props: { onClose: () => void }) {
  const [tab, setTab] = useState<Tab>("accounts");
  const panel = useRef<HTMLDivElement>(null);
  const { onClose } = props;

  useEffect(() => {
    panel.current?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        onClose();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <div className="admin-backdrop">
      <div
        className="admin-panel"
        role="dialog"
        aria-modal="true"
        aria-label="Accounts and access"
        tabIndex={-1}
        ref={panel}
      >
        <header>
          <nav>
            {(Object.keys(TABS) as Tab[]).map((id) => (
              <button
                key={id}
                aria-current={tab === id ? "page" : undefined}
                onClick={() => setTab(id)}
              >
                {TABS[id].title}
              </button>
            ))}
          </nav>
          <button onClick={onClose}>Close</button>
        </header>
        {TABS[tab].content}
      </div>
    </div>
  );
}
