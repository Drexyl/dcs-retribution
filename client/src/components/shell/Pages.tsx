import { selectOverview, selectSelection } from "../../api/campaignSlice";
import {
  useExitAppMutation,
  useGeneratePretenseMutation,
  useImportLayoutsMutation,
} from "../../api/liberationApi";
import { selectCan, selectControlsDesktop } from "../../api/sessionSlice";
import { pageOpened, selectUi } from "../../api/uiSlice";
import { useAppDispatch, useAppSelector } from "../../app/hooks";
import AdminPanel from "../admin/AdminPanel";
import AssetsPage from "../screens/AssetsPage";
import Dialog, { Confirm } from "../screens/Dialog";
import { StrengthReport } from "../screens/Reports";
import { FlightCard, OpforToggle } from "./AtoPanels";
import { campaignTime } from "./format";
import { LINKS } from "./links";
import useAto, { isAbort } from "./useAto";
import useHost, { useOpenScreen } from "./useHost";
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
                    onDoubleClick={() => !ato.busy && ato.editFlight(f)}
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
              <button onClick={() => ato.editPackage(p)}>
                {ato.canPlan ? "Edit" : "View"}
              </button>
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

function Actions(props: { title: string; children: ReactNode }) {
  return (
    <section>
      <h2>{props.title}</h2>
      <div className="actions">{props.children}</div>
    </section>
  );
}

function IntelPage() {
  const overview = useAppSelector(selectOverview);
  const open = useOpenScreen();
  return (
    <>
      <h1>Intel</h1>
      {overview && (
        <>
          <dl className="facts">
            <dt>Air superiority</dt>
            <dd>{overview.air_superiority}</dd>
            <dt>Front line</dt>
            <dd>{overview.front_line}</dd>
            <dt>Economic strength</dt>
            <dd>{overview.economy}</dd>
          </dl>
          <Actions title="Reports">
            <button onClick={() => open("debriefing")}>Last debriefing</button>
            <button onClick={() => open("statistics")}>Statistics</button>
          </Actions>
          <StrengthReport />
        </>
      )}
    </>
  );
}

function PretenseButton() {
  const [asking, setAsking] = useState(false);
  const [file, setFile] = useState<string | null>(null);
  const [generate, { isLoading }] = useGeneratePretenseMutation();
  return (
    <>
      <button disabled={isLoading} onClick={() => setAsking(true)}>
        {isLoading ? "Generating..." : "Generate Pretense campaign"}
      </button>
      {asking && (
        <Confirm
          title="Generate a Pretense campaign"
          action="Generate"
          onCancel={() => setAsking(false)}
          onConfirm={async () => {
            const result = await generate();
            if ("data" in result) {
              setFile(result.data);
            }
          }}
        >
          <p>
            This makes one mission in which the campaign goes on by itself while
            you play. The campaign that is open here isn&apos;t changed.
          </p>
        </Confirm>
      )}
      {file !== null && (
        <Dialog
          title="The Pretense campaign is ready"
          label="The Pretense campaign is ready"
          onClose={() => setFile(null)}
        >
          <p>
            Start the mission <code>{file}</code> from your DCS missions folder.
          </p>
        </Dialog>
      )}
    </>
  );
}

function ImportLayoutsButton() {
  const [importLayouts, { isLoading, isSuccess }] = useImportLayoutsMutation();
  return (
    <button
      disabled={isLoading}
      title="Reads the unit layouts from resources/layouts again"
      onClick={() => importLayouts()}
    >
      {isLoading
        ? "Importing..."
        : isSuccess
          ? "Layouts imported"
          : "Import layouts"}
    </button>
  );
}

function SettingsPage() {
  const isAdmin = useAppSelector(selectCan("administer"));
  const inAppWindow = useAppSelector(selectControlsDesktop);
  const [adminOpen, setAdminOpen] = useState(false);
  const [exit] = useExitAppMutation();
  const open = useOpenScreen();
  const host = useHost();
  return (
    <>
      <h1>Settings</h1>
      {host && (
        <>
          <Actions title="Campaign">
            <button disabled={host.busy} onClick={host.newGame}>
              New game
            </button>
            <button onClick={host.open}>Open</button>
          </Actions>
          {host.hasCampaign && (
            <Actions title="This campaign">
              <button disabled={host.busy} onClick={host.save}>
                Save
              </button>
              <button onClick={host.saveAs}>Save as</button>
              <button onClick={() => open("settings")}>
                Campaign settings
              </button>
              <button onClick={() => open("notes")}>Notes</button>
              <PretenseButton />
            </Actions>
          )}
        </>
      )}
      <Actions title="App">
        {inAppWindow && (
          <button onClick={() => open("preferences")}>Preferences</button>
        )}
        {isAdmin && (
          <>
            <ImportLayoutsButton />
            <button onClick={() => open("logs")}>Logs</button>
          </>
        )}
        <button onClick={() => open("about")}>About</button>
        {inAppWindow && <button onClick={() => exit()}>Exit</button>}
      </Actions>
      {isAdmin && (
        <Actions title="People">
          <button onClick={() => setAdminOpen(true)}>
            Accounts &amp; access
          </button>
        </Actions>
      )}
      <Actions title="Links">
        {Object.entries(LINKS).map(([label, url]) => (
          <a key={label} href={url} target="_blank" rel="noreferrer">
            {label}
          </a>
        ))}
      </Actions>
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
