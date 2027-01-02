import type { LiveUnit, LiveUnitKind, Player } from "../../api/liberationApi";
import { Icon, Point } from "leaflet";
import ms from "milsymbol";

// See game/sidc.py. Blue is always drawn as friendly, like everywhere else on the map.
const IDENTITY: Record<Player, string> = { Blue: "3", Red: "6", Neutral: "4" };
// The symbol set, four fields that are left out, and the kind.
const SYMBOL: Record<LiveUnitKind, string> = {
  plane: "010000110100",
  helicopter: "010000110200",
  vehicle: "150000120000",
  ship: "300000120000",
  building: "200000110000",
};
const SIZE: Record<LiveUnitKind, number> = {
  plane: 18,
  helicopter: 18,
  vehicle: 12,
  ship: 18,
  building: 14,
};

// Slower than this, a unit has no heading worth showing.
const MOVING_KNOTS = 2;
// Rounding keeps the number of different pictures small.
const HEADING_STEP = 10;

const icons = new Map<string, Icon>();

function cached(key: string, draw: () => Icon): Icon {
  let icon = icons.get(key);
  if (icon === undefined) {
    icon = draw();
    icons.set(key, icon);
  }
  return icon;
}

/** The same object for the same picture, so that only what changed is drawn again. */
export function unitIcon(
  unit: Pick<LiveUnit, "kind" | "side" | "heading" | "speed_kts">,
): Icon {
  const { kind, side } = unit;
  const direction =
    unit.speed_kts >= MOVING_KNOTS
      ? (Math.round(unit.heading / HEADING_STEP) * HEADING_STEP) % 360
      : undefined;
  return cached(`${kind} ${side} ${direction}`, () => {
    const symbol = new ms.Symbol(
      `100${IDENTITY[side]}${SYMBOL[kind]}0000`,
      direction === undefined
        ? { size: SIZE[kind] }
        : { size: SIZE[kind], direction },
    );
    const { x, y } = symbol.getAnchor();
    return new Icon({
      iconUrl: symbol.toDataURL(),
      iconAnchor: new Point(x, y),
    });
  });
}

const CROSS: Record<Player, string> = {
  Blue: "#6fc0ff",
  Red: "#ff6b5e",
  Neutral: "#a5e08f",
};

/** A cross where something was lost, in the colour of who lost it. */
export function lossIcon(side: Player): Icon {
  return cached(`loss ${side}`, () => {
    const cross = `<path d="M3 3l10 10M13 3L3 13"`;
    const svg =
      `<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" fill="none" stroke-linecap="round">` +
      `${cross} stroke="#000" stroke-width="5"/>` +
      `${cross} stroke="${CROSS[side]}" stroke-width="2.5"/></svg>`;
    return new Icon({
      iconUrl: `data:image/svg+xml,${encodeURIComponent(svg)}`,
      iconSize: [16, 16],
      iconAnchor: [8, 8],
    });
  });
}
