import { Page, pageOpened, selectUi } from "../../api/uiSlice";
import { useAppDispatch, useAppSelector } from "../../app/hooks";
import { requestReload } from "../../hooks/reload";
import SessionBar from "../session/SessionBar";
import { DiscordIcon, Icon, IconName, Logo } from "./icons";
import { LINKS } from "./links";
import useHost from "./useHost";

const PAGES: Record<Page, { title: string; icon: IconName }> = {
  mission: { title: "Mission", icon: "mission" },
  packages: { title: "Packages", icon: "document" },
  intel: { title: "Intel", icon: "intel" },
  assets: { title: "Assets", icon: "layers" },
  settings: { title: "Settings", icon: "settings" },
};

export default function Header() {
  const dispatch = useAppDispatch();
  const { page } = useAppSelector(selectUi);
  const host = useHost();

  return (
    <header className="shell-header">
      <Logo />
      <nav aria-label="Main">
        {(Object.keys(PAGES) as Page[]).map((id) => (
          <button
            key={id}
            aria-current={page === id ? "page" : undefined}
            onClick={() => dispatch(pageOpened(id))}
          >
            <Icon name={PAGES[id].icon} />
            {PAGES[id].title}
          </button>
        ))}
      </nav>
      <SessionBar inHeader />
      <div className="quick-actions">
        {host && (
          <>
            <button
              title="Open a campaign"
              aria-label="Open a campaign"
              onClick={host.open}
            >
              <Icon name="folder" />
            </button>
            <button
              title="Save"
              aria-label="Save"
              disabled={!host.hasCampaign || host.busy}
              onClick={host.save}
            >
              <Icon name="save" />
            </button>
          </>
        )}
        <button
          title="Refresh everything on this screen"
          aria-label="Refresh"
          onClick={requestReload}
        >
          <Icon name="reload" />
        </button>
        <a
          href={LINKS.Discord}
          target="_blank"
          rel="noreferrer"
          title="Discord"
          aria-label="Discord"
        >
          <DiscordIcon />
        </a>
        <a
          href={LINKS.Manual}
          target="_blank"
          rel="noreferrer"
          title="Help"
          aria-label="Help"
        >
          <Icon name="help" />
        </a>
      </div>
    </header>
  );
}
