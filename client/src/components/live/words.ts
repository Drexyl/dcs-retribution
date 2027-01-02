import type { LiveLoss, LiveUnit, LiveUnitKind } from "../../api/liberationApi";

const UNKNOWN: Record<LiveUnitKind, string> = {
  plane: "Unknown aircraft",
  helicopter: "Unknown helicopter",
  vehicle: "Unknown vehicle",
  ship: "Unknown ship",
  building: "Unknown building",
};

/** "F-16CM", or what can be said about something that wasn't recognized. */
export const nameOf = (thing: LiveUnit | LiveLoss) =>
  thing.type ?? UNKNOWN[thing.kind];

const two = (n: number) => String(n).padStart(2, "0");

/** "01:02:03" */
export function duration(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds));
  return `${two(Math.floor(s / 3600))}:${two(Math.floor(s / 60) % 60)}:${two(s % 60)}`;
}

/** The time of day in the mission, which can go on past midnight. */
export const clockTime = (seconds: number) => duration(seconds % 86400);

/** "FL250" or "1,500 ft", as pilots say it. */
export const altitude = (feet: number) =>
  feet >= 18000
    ? `FL${String(Math.round(feet / 100)).padStart(3, "0")}`
    : `${(Math.round(feet / 100) * 100).toLocaleString("en-US")} ft`;

export function movement(unit: LiveUnit): string | null {
  const parts = [];
  if (unit.in_air) {
    parts.push(altitude(unit.altitude_ft));
  }
  if (unit.speed_kts > 1) {
    parts.push(`${unit.speed_kts} kts`);
    const heading = Math.round(unit.heading) % 360;
    parts.push(`heading ${String(heading || 360).padStart(3, "0")}°`);
  }
  return parts.length ? parts.join(", ") : null;
}
