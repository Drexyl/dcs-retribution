import AircraftLayer from "../aircraftlayer";
import AirDefenseRangeLayer from "../airdefenserangelayer";
import EmitterHighlightToggle from "../airdefenserangelayer/EmitterHighlightToggle";
import CombatLayer from "../combatlayer";
import ControlPointsLayer from "../controlpointslayer";
import CullingExclusionZones from "../cullingexclusionzones/CullingExclusionZones";
import DownedPilotsLayer from "../downedpilotslayer";
import FlightPlansLayer from "../flightplanslayer";
import FrontLinesLayer from "../frontlineslayer";
import Iadsnetworklayer from "../iadsnetworklayer";
import NavMeshLayer from "../navmesh/NavMeshLayer";
import SupplyRoutesLayer from "../supplyrouteslayer";
import TerrainZones from "../terrainzones/TerrainZonesLayers";
import TgosLayer from "../tgoslayer/TgosLayer";
import { ThreatZoneFilter, ThreatZonesLayer } from "../threatzones";
import { HoldZonesLayer } from "../waypointdebugzones/HoldZones";
import { JoinZonesLayer } from "../waypointdebugzones/JoinZones";
import { ReactElement } from "react";

const ENABLE_EXPENSIVE_DEBUG_TOOLS = false;

export interface Layer {
  // Also identifies it.
  name: string;
  // What is drawn. "Enemy" depends on which side is looking.
  draw: (isRed: boolean) => ReactElement;
  // Whether it is shown until somebody switches it.
  shown: boolean | ((isRed: boolean) => boolean);
  // Listed apart from the others, for working out why the planner did something.
  planning?: true;
}

const layer = (
  name: string,
  shown: Layer["shown"],
  draw: Layer["draw"],
): Layer => ({ name, shown, draw });

const planning = (name: string, draw: Layer["draw"]): Layer => ({
  name,
  shown: false,
  draw,
  planning: true,
});

const threatZones = (blue: boolean) =>
  (
    [
      ["full", ThreatZoneFilter.FULL],
      ["aircraft", ThreatZoneFilter.AIRCRAFT],
      ["air defenses", ThreatZoneFilter.AIR_DEFENSES],
      ["radar SAMs", ThreatZoneFilter.RADAR_SAMS],
    ] as [string, ThreatZoneFilter][]
  ).map(([name, filter]) =>
    planning(`${blue ? "Blue" : "Red"} threat zones: ${name}`, () => (
      <ThreatZonesLayer blue={blue} filter={filter} />
    )),
  );

export const LAYERS: Layer[] = [
  layer("Control points", true, () => <ControlPointsLayer />),
  layer("Aircraft", true, () => <AircraftLayer />),
  layer("Active combat", true, () => <CombatLayer />),
  layer("Downed pilots (blue)", true, () => <DownedPilotsLayer blue={true} />),
  layer("Downed pilots (red)", true, () => <DownedPilotsLayer blue={false} />),
  layer("Air defenses", true, () => <TgosLayer categories={["aa"]} />),
  ...["LORAD", "MERAD", "SHORAD", "AAA"].map((task) =>
    layer(task, false, () => <TgosLayer categories={["aa"]} task={task} />),
  ),
  layer("Factories", true, () => <TgosLayer categories={["factory"]} />),
  layer("Ships", true, () => <TgosLayer categories={["ship"]} />),
  layer("Other ground objects", true, () => (
    <TgosLayer categories={["aa", "factory", "ship"]} exclude />
  )),
  layer("Supply routes", true, () => <SupplyRoutesLayer />),
  layer("Enemy SAM threat range", true, (isRed) => (
    <AirDefenseRangeLayer blue={isRed} />
  )),
  layer("Enemy SAM detection range", false, (isRed) => (
    <AirDefenseRangeLayer blue={isRed} detection />
  )),
  layer("Enemy IADS Network", false, (isRed) => (
    <Iadsnetworklayer blue={isRed} />
  )),
  layer("Allied SAM threat range", false, (isRed) => (
    <AirDefenseRangeLayer blue={!isRed} />
  )),
  layer("Allied SAM detection range", false, (isRed) => (
    <AirDefenseRangeLayer blue={!isRed} detection />
  )),
  layer("Highlight radar emitter on hover", true, () => (
    <EmitterHighlightToggle />
  )),
  layer("Allied IADS Network", false, (isRed) => (
    <Iadsnetworklayer blue={!isRed} />
  )),
  layer("Selected flight plan", false, () => <FlightPlansLayer selectedOnly />),
  layer(
    "All blue flight plans",
    (isRed) => !isRed,
    () => <FlightPlansLayer blue={true} />,
  ),
  layer(
    "All red flight plans",
    (isRed) => isRed,
    () => <FlightPlansLayer blue={false} />,
  ),
  layer("Front lines", true, () => <FrontLinesLayer />),
  ...threatZones(true),
  ...threatZones(false),
  planning("Blue navmesh", () => <NavMeshLayer blue={true} />),
  planning("Red navmesh", () => <NavMeshLayer blue={false} />),
  planning("Inclusion zones", () => <TerrainZones kind="inclusion" />),
  planning("Exclusion zones", () => <TerrainZones kind="exclusion" />),
  planning("Sea zones", () => <TerrainZones kind="sea" />),
  planning("Culling exclusion zones", () => <CullingExclusionZones />),
  ...(ENABLE_EXPENSIVE_DEBUG_TOOLS
    ? [
        planning("Join zones", () => <JoinZonesLayer />),
        planning("Hold zones", () => <HoldZonesLayer />),
      ]
    : []),
];

export function isLayerOn(
  { name, shown }: Layer,
  switched: Record<string, boolean>,
  isRed: boolean,
): boolean {
  return switched[name] ?? (typeof shown === "boolean" ? shown : shown(isRed));
}
