import { selectOverview, selectSelection } from "../../api/campaignSlice";
import { DesktopAction } from "../../api/liberationApi";
import { selectCan } from "../../api/sessionSlice";
import { pageOpened, selectUi } from "../../api/uiSlice";
import { useAppDispatch, useAppSelector } from "../../app/hooks";
import AdminPanel from "../admin/AdminPanel";
import { FlightCard, OpforToggle } from "./AtoPanels";
import { campaignTime, income, money } from "./format";
import { LINKS } from "./links";
import useAto, { isAbort } from "./useAto";
import useDesktop from "./useDesktop";
import { ReactNode, useState } from "react";

function PackagesPage() {
  const dispatch = useAppDispatch();
  const ato = useAto();
  const selection = useAppSelector(selectSelection);
  return (
    <>
      <h1>Packages</h1>
      <OpforToggle />
      {ato.packages.length === 0 && <p>No packages are planned.</p>}
      <ul className="package-cards">
        {ato.packages.map((p) => (
          <li key={p.id} className="panel">
            <h2>
              {p.description}
              <span className="muted">
                TOT at {campaignTime(p.time_over_target)}
              </span>
            </h2>
            <ul className="list">
              {p.flights.map((f) => (
                <li key={f.id}>
                  <button
                    className="flight"
                    aria-pressed={f.id === selection.flight?.id}
                    onClick={() => ato.selectFlight(p, f)}
                    onDoubleClick={() =>
                      ato.canEdit && !ato.busy && ato.editFlight(f)
                    }
                  >
                    <FlightCard flight={f} />
                  </button>
                </li>
              ))}
            </ul>
            <div className="item-buttons">
              <button
                onClick={() => {
                  ato.selectPackage(p);
                  dispatch(pageOpened("mission"));
                }}
              >
                Show on map
              </button>
              {ato.canEdit && (
                <button disabled={ato.busy} onClick={() => ato.editPackage(p)}>
                  Edit
                </button>
              )}
              {ato.canPlan && (
                <>
                  <button
                    className="go"
                    disabled={ato.busy}
                    onClick={() => ato.clonePackage(p)}
                  >
                    Clone
                  </button>
                  <button
                    className="stop"
                    disabled={ato.busy}
                    onClick={() => ato.cancelPackage(p)}
                  >
                    {isAbort(p.flights) ? "Abort" : "Cancel"}
                  </button>
                </>
              )}
            </div>
          </li>
        ))}
      </ul>
    </>
  );
}

function Actions(props: {
  title: string;
  needsCampaign?: boolean;
  actions: Partial<Record<DesktopAction, string>>;
}) {
  const desktop = useDesktop();
  const hasCampaign = useAppSelector(selectOverview) !== null;
  if (desktop === null) {
    return null;
  }
  return (
    <section>
      <h2>{props.title}</h2>
      <div className="actions">
        {(Object.entries(props.actions) as [DesktopAction, string][]).map(
          ([action, label]) => (
            <button
              key={action}
              disabled={props.needsCampaign && !hasCampaign}
              onClick={() => desktop.run(action)}
            >
              {label}
            </button>
          ),
        )}
      </div>
    </section>
  );
}

function IntelPage() {
  const overview = useAppSelector(selectOverview);
  return (
    <>
      <h1>Intel</h1>
      {overview && (
        <dl className="facts">
          <dt>Air superiority</dt>
          <dd>{overview.air_superiority}</dd>
          <dt>Front line</dt>
          <dd>{overview.front_line}</dd>
          <dt>Economic strength</dt>
          <dd>{overview.economy}</dd>
        </dl>
      )}
      <Actions
        title="Reports"
        needsCampaign
        actions={{ intel: "Intel details", stats: "Statistics" }}
      />
    </>
  );
}

function AssetsPage() {
  const overview = useAppSelector(selectOverview);
  return (
    <>
      <h1>Assets</h1>
      {overview && (
        <dl className="facts">
          <dt>Budget</dt>
          <dd>{money(overview.budget)}</dd>
          <dt>Income each turn</dt>
          <dd>{income(overview.income)}</dd>
        </dl>
      )}
      <Actions
        title="Manage"
        needsCampaign
        actions={{
          air_wing: "Air wing",
          transfers: "Transfers",
          finances: "Finances",
        }}
      />
    </>
  );
}

function SettingsPage() {
  const isAdmin = useAppSelector(selectCan("administer"));
  const [adminOpen, setAdminOpen] = useState(false);
  return (
    <>
      <h1>Settings</h1>
      <Actions
        title="Campaign"
        actions={{ new_game: "New game", open: "Open" }}
      />
      <Actions
        title="This campaign"
        needsCampaign
        actions={{
          save: "Save",
          save_as: "Save as",
          settings: "Campaign settings",
          notes: "Notes",
          stats: "Statistics",
          generate_pretense: "Generate Pretense campaign",
        }}
      />
      <Actions
        title="App"
        actions={{
          preferences: "Preferences",
          import_layouts: "Import layouts",
          logs: "Logs",
          about: "About",
          exit: "Exit",
        }}
      />
      {isAdmin && (
        <section>
          <h2>People</h2>
          <div className="actions">
            <button onClick={() => setAdminOpen(true)}>
              Accounts &amp; access
            </button>
          </div>
        </section>
      )}
      <section>
        <h2>Links</h2>
        <div className="actions">
          {Object.entries(LINKS).map(([label, url]) => (
            <a key={label} href={url} target="_blank" rel="noreferrer">
              {label}
            </a>
          ))}
        </div>
      </section>
      {adminOpen && isAdmin && (
        <AdminPanel onClose={() => setAdminOpen(false)} />
      )}
    </>
  );
}

const CONTENT: Record<string, ReactNode> = {
  packages: <PackagesPage />,
  intel: <IntelPage />,
  assets: <AssetsPage />,
  settings: <SettingsPage />,
};

/** Covers the map, which stays loaded underneath. */
export default function CurrentPage() {
  const { page } = useAppSelector(selectUi);
  if (page === "mission") {
    return null;
  }
  return <main className="page">{CONTENT[page]}</main>;
}
