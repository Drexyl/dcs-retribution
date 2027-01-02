import {
  selectHost,
  selectOverview,
  selectPackages,
} from "../../api/campaignSlice";
import {
  Overview,
  SideReady,
  usePassTurnMutation,
  useSetSideReadyMutation,
  useSetSimSpeedMutation,
} from "../../api/liberationApi";
import { selectCan } from "../../api/sessionSlice";
import { AssetsTab, assetsOpened, pageOpened } from "../../api/uiSlice";
import { useAppDispatch, useAppSelector } from "../../app/hooks";
import { TakeOffButton } from "../screens/Mission";
import ServerCard from "./ServerCard";
import { campaignDate, campaignTime, income, money } from "./format";
import { Icon, IconName } from "./icons";
import { useOpenScreen } from "./useHost";
import { ReactNode } from "react";

function Card(props: {
  title: string;
  icon: IconName;
  className: string;
  aside?: ReactNode;
  onDetails?: { label: string; open: () => void } | false | null;
  children: ReactNode;
}) {
  return (
    <section className={`card ${props.className}`} aria-label={props.title}>
      <h2>
        <Icon name={props.icon} />
        {props.title}
        {props.aside}
        {props.onDetails && (
          <button
            className="plain details"
            title={props.onDetails.label}
            aria-label={props.onDetails.label}
            onClick={props.onDetails.open}
          >
            <Icon name="edit" />
          </button>
        )}
      </h2>
      {props.children}
    </section>
  );
}

export function weatherIcon(icon: string): IconName {
  if (icon.includes("thunder")) return "storm";
  if (icon.includes("rain")) return "rain";
  if (icon.includes("fog")) return "fog";
  if (icon.includes("cloud")) return "cloud";
  return icon.startsWith("night") ? "moon" : "sun";
}

function ReadyControl(props: { turn: number; side: SideReady }) {
  const { side, ready } = props.side;
  const mayMark = useAppSelector(selectCan("mark_ready"));
  const [setReady, { isLoading }] = useSetSideReadyMutation();
  if (!mayMark) {
    return (
      <span className="muted">
        {side}: {ready ? "ready" : "still planning"}
      </span>
    );
  }
  return (
    <button
      className={`ready ${ready ? "is-ready" : ""}`}
      aria-pressed={ready}
      disabled={isLoading}
      title={`Tells everyone whether ${side} has finished planning`}
      onClick={() =>
        setReady({
          side,
          "if-match": String(props.turn),
          sideReadyRequest: { ready: !ready },
        })
      }
    >
      {ready && <Icon name="check" />}
      {side} ready
    </button>
  );
}

function SimSpeed(props: { disabled: boolean }) {
  const host = useAppSelector(selectHost);
  const [setSpeed] = useSetSimSpeedMutation();
  if (!host?.show_sim_speed) {
    return null;
  }
  return (
    <div className="sim-speed" role="group" aria-label="Simulation speed">
      {host.sim_speeds.map((speed) => (
        <button
          key={speed}
          disabled={props.disabled}
          aria-pressed={speed === host.sim_speed}
          onClick={() => setSpeed({ simSpeedRequest: { speed } })}
        >
          {speed === 0 ? "Paused" : `${speed}x`}
        </button>
      ))}
    </div>
  );
}

function ProceedCard(props: { overview: Overview }) {
  const { overview } = props;
  const isAdmin = useAppSelector(selectCan("administer"));
  const open = useOpenScreen();
  const [passTurn, passing] = usePassTurnMutation();
  const packages = useAppSelector(selectPackages(overview.side));
  const players = packages
    .flatMap((p) => p.flights)
    .reduce((sum, f) => sum + f.player_slots, 0);
  const starting = overview.turn === 0;
  const blocked = passing.isLoading || overview.locked !== null;
  return (
    <Card
      title="Proceed"
      icon="play"
      className="proceed"
      aside={<span className="players">Max Players: {players}</span>}
    >
      {isAdmin && (
        <div className="proceed-row">
          <button
            disabled={blocked}
            onClick={() => passTurn({ turnRequest: { turn: overview.turn } })}
          >
            {starting ? "BEGIN CAMPAIGN" : "PASS TURN"}
          </button>
          {overview.in_mission ? (
            <button className="go" onClick={() => open("mission")}>
              <Icon name="aircraft" />
              MISSION
            </button>
          ) : (
            <TakeOffButton
              turn={overview.turn}
              disabled={blocked || starting}
              unready={overview.ready
                .filter((side) => !side.ready)
                .map((side) => side.side)}
            />
          )}
        </div>
      )}
      <div className="proceed-row">
        {overview.ready.map((side) => (
          <ReadyControl key={side.side} turn={overview.turn} side={side} />
        ))}
      </div>
      <SimSpeed disabled={blocked || starting} />
    </Card>
  );
}

export default function StatusRow() {
  const overview = useAppSelector(selectOverview);
  const dispatch = useAppDispatch();
  const isAdmin = useAppSelector(selectCan("administer"));
  const open = useOpenScreen();
  if (overview === null) {
    return null;
  }
  const { weather } = overview;
  const openAssets = (tab: AssetsTab) => dispatch(assetsOpened(tab));
  const budget = `${money(overview.budget)} (${income(overview.income)})`;
  return (
    <div className="status-row">
      <Card title="Factions" icon="people" className="factions">
        <dl>
          <dt>Player:</dt>
          <dd>{overview.player_faction}</dd>
          <dt>Enemy:</dt>
          <dd>{overview.enemy_faction}</dd>
        </dl>
      </Card>
      <Card title={`Turn ${overview.turn}`} icon="calendar" className="turn">
        <p>{campaignDate(overview.time)}</p>
        <p>{campaignTime(overview.time)} Local</p>
        <p className="muted">{overview.time_of_day}</p>
      </Card>
      <Card
        title={weather.clouds}
        icon={weatherIcon(weather.icon)}
        className="weather"
        onDetails={
          isAdmin && {
            label: "Change time and weather",
            open: () => open("conditions"),
          }
        }
      >
        <div>
          <p>{weather.rain}</p>
          <p>{weather.fog}</p>
          {weather.cloud_base_m !== null && (
            <p>Base {Math.round(weather.cloud_base_m / 0.3048)} ft</p>
          )}
        </div>
        <table>
          <tbody>
            {weather.winds.map((wind) => (
              <tr key={wind.level}>
                <td>At {wind.level}</td>
                <td>{wind.knots} kts</td>
                <td>{String(wind.direction).padStart(3, "0")}°</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
      <Card title="Budget" icon="budget" className="budget">
        <button
          className="go"
          title="Open the finances"
          onClick={() => openAssets("finances")}
        >
          {budget}
        </button>
      </Card>
      <Card
        title="Intel"
        icon="intel"
        className="intel"
        onDetails={{
          label: "Open the intel details",
          open: () => dispatch(pageOpened("intel")),
        }}
      >
        <dl>
          <dt>Air superiority:</dt>
          <dd>{overview.air_superiority}</dd>
          <dt>Front line:</dt>
          <dd>{overview.front_line}</dd>
          <dt>Economic strength:</dt>
          <dd>{overview.economy}</dd>
        </dl>
      </Card>
      <Card title="Misc" icon="layers" className="misc">
        <div>
          <button onClick={() => openAssets("squadrons")}>AIR WING</button>
          <button onClick={() => openAssets("transfers")}>TRANSFERS</button>
        </div>
      </Card>
      {isAdmin && <ServerCard />}
      <ProceedCard overview={overview} />
    </div>
  );
}
