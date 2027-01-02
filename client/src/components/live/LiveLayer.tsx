import { selectFlight } from "../../api/flightsSlice";
import type { LiveLoss, LiveUnit, LiveUnitKind } from "../../api/liberationApi";
import { useAppDispatch } from "../../app/hooks";
import { lossIcon, unitIcon } from "./symbols";
import useLive from "./useLive";
import { duration, movement, nameOf } from "./words";
import { memo, useMemo } from "react";
import { LayerGroup, Marker, Tooltip } from "react-leaflet";

// What flies lies on top of what it flies over.
const Z_OFFSET: Partial<Record<LiveUnitKind, number>> = {
  plane: 2000,
  helicopter: 1500,
  ship: 500,
};

const Unit = memo(function Unit({ unit }: { unit: LiveUnit }) {
  const dispatch = useAppDispatch();
  const flight = unit.flight_id;
  const moves = movement(unit);
  const handlers = useMemo(
    () => ({
      click: () => {
        if (flight !== null) {
          dispatch(selectFlight(flight));
        }
      },
    }),
    [dispatch, flight],
  );
  return (
    <Marker
      position={unit.position}
      icon={unitIcon(unit)}
      zIndexOffset={Z_OFFSET[unit.kind] ?? 0}
      keyboard={false}
      eventHandlers={handlers}
    >
      <Tooltip>
        <strong>{nameOf(unit)}</strong>
        {unit.label && unit.label !== unit.type && <div>{unit.label}</div>}
        {unit.is_player && <div>Flown by a player</div>}
        {moves && <div>{moves}</div>}
      </Tooltip>
    </Marker>
  );
}, same);

/** The server sends everything again each time, also what stands still. */
function same(a: { unit: LiveUnit }, b: { unit: LiveUnit }) {
  return JSON.stringify(a.unit) === JSON.stringify(b.unit);
}

export function LiveUnits(props: { kinds: LiveUnitKind[] }) {
  const live = useLive();
  return (
    <LayerGroup>
      {live?.units
        .filter((unit) => props.kinds.includes(unit.kind))
        .map((unit) => (
          <Unit key={unit.id} unit={unit} />
        ))}
    </LayerGroup>
  );
}

const Loss = memo(
  function Loss({ loss }: { loss: LiveLoss }) {
    return (
      <Marker
        position={loss.position}
        icon={lossIcon(loss.side)}
        keyboard={false}
      >
        <Tooltip>
          <strong>{nameOf(loss)}</strong> lost at {duration(loss.time)}
          {loss.label && loss.label !== loss.type && <div>{loss.label}</div>}
          {loss.killer && <div>By {loss.killer}</div>}
        </Tooltip>
      </Marker>
    );
  },
  (a, b) => JSON.stringify(a.loss) === JSON.stringify(b.loss),
);

export function LiveLosses() {
  const live = useLive();
  return (
    <LayerGroup>
      {live?.losses.map((loss) => (
        <Loss key={loss.id} loss={loss} />
      ))}
    </LayerGroup>
  );
}
