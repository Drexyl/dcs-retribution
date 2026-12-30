import { selectSelection } from "../../api/campaignSlice";
import { deselectFlight } from "../../api/flightsSlice";
import { HTTP_URL } from "../../api/backend";
import { AtoFlight, AtoPackage } from "../../api/liberationApi";
import { selectCan } from "../../api/sessionSlice";
import { opforShown, packageSelected, selectUi } from "../../api/uiSlice";
import { useAppDispatch, useAppSelector } from "../../app/hooks";
import Panel from "./Panel";
import { campaignTime } from "./format";
import { Icon } from "./icons";
import useAto, { isAbort } from "./useAto";
import { KeyboardEvent, useEffect, useRef } from "react";

/** Only the admin is sent both sides' packages, so only they are asked. */
export function OpforToggle() {
  const dispatch = useAppDispatch();
  const isAdmin = useAppSelector(selectCan("administer"));
  const { showOpfor } = useAppSelector(selectUi);
  if (!isAdmin) {
    return null;
  }
  return (
    <label className="check">
      <input
        type="checkbox"
        checked={showOpfor}
        onChange={(e) => {
          dispatch(packageSelected(null));
          dispatch(deselectFlight());
          dispatch(opforShown(e.target.checked));
        }}
      />
      Show/Plan OPFOR's ATO
    </label>
  );
}

function ItemButtons(props: {
  // Only the hook that sends a request knows that it is still waiting.
  ato: ReturnType<typeof useAto>;
  what: string;
  item: AtoPackage | AtoFlight | null;
  abort: boolean;
  onEdit: () => void;
  onClone: () => void;
  onCancel: () => void;
}) {
  const { canEdit, canPlan, busy } = props.ato;
  if (!canPlan) {
    return null;
  }
  const disabled = props.item === null || busy;
  return (
    <div className="item-buttons">
      {canEdit && (
        <button
          disabled={disabled}
          onClick={props.onEdit}
          aria-label={`Edit ${props.what}`}
        >
          <Icon name="edit" />
          Edit
        </button>
      )}
      <button
        className="go"
        disabled={disabled}
        onClick={props.onClone}
        aria-label={`Clone ${props.what}`}
      >
        <Icon name="clone" />
        Clone
      </button>
      <button
        className="stop"
        disabled={disabled}
        onClick={props.onCancel}
        aria-label={`${props.abort ? "Abort" : "Cancel"} ${props.what}`}
      >
        <Icon name="cancel" />
        {props.abort ? "Abort" : "Cancel"}
      </button>
    </div>
  );
}

/** Keeps the selected row visible when it was selected on the map. */
function useScrollToSelected(id: string | undefined) {
  const list = useRef<HTMLUListElement>(null);
  useEffect(() => {
    const row = list.current?.querySelector('[aria-pressed="true"]');
    if (!list.current || !row) {
      return;
    }
    // Not scrollIntoView, which on a phone would scroll the page off the map too.
    const view = list.current.getBoundingClientRect();
    const { top, bottom } = row.getBoundingClientRect();
    if (top < view.top) {
      list.current.scrollTop -= view.top - top;
    } else if (bottom > view.bottom) {
      list.current.scrollTop += bottom - view.bottom;
    }
  }, [id]);
  return list;
}

export function PackagesPanel() {
  const ato = useAto();
  const selected = useAppSelector(selectSelection).package;
  const list = useScrollToSelected(selected?.id);

  // Lets Delete be pressed again for the next package once the focused one is gone.
  const refocus = useRef(false);
  useEffect(() => {
    if (refocus.current && document.activeElement === document.body) {
      const row = list.current?.querySelector<HTMLElement>(
        '[aria-pressed="true"]',
      );
      if (row) {
        row.focus();
        refocus.current = false;
      }
    }
  }, [list, selected?.id, ato.packages]);

  const onKeyDown = (event: KeyboardEvent, focused: AtoPackage) => {
    // Holding the key down must not work through the whole list.
    if (event.key !== "Delete" || event.repeat) {
      return;
    }
    if (ato.canPlan && !ato.busy) {
      refocus.current = true;
      ato.cancelPackage(focused);
    }
  };

  return (
    <Panel title="Packages" icon="package" className="grow">
      {ato.canEdit && (
        <p className="tip">
          <Icon name="info" />
          <span>
            To create a new package, right click the mission target on the map.
            To target airbase objectives, use the attack button in the airbase
            view.
          </span>
        </p>
      )}
      <ul className="list" ref={list}>
        {ato.packages.map((p) => (
          <li key={p.id}>
            <button
              className="package"
              aria-pressed={p.id === selected?.id}
              onClick={() => ato.selectPackage(p)}
              onKeyDown={(e) => onKeyDown(e, p)}
              onDoubleClick={() =>
                ato.canEdit && !ato.busy && ato.editPackage(p)
              }
            >
              <span>{p.description}</span>
              <span>TOT at {campaignTime(p.time_over_target)}</span>
            </button>
          </li>
        ))}
        {ato.packages.length === 0 && (
          <li className="empty">No packages are planned.</li>
        )}
      </ul>
      <ItemButtons
        ato={ato}
        what="package"
        item={selected}
        abort={isAbort(selected?.flights ?? [])}
        onEdit={() => selected && ato.editPackage(selected)}
        onClone={() => selected && ato.clonePackage(selected)}
        onCancel={() => selected && ato.cancelPackage(selected)}
      />
    </Panel>
  );
}

export function FlightCard(props: { flight: AtoFlight }) {
  const { flight } = props;
  return (
    <>
      <span className="thumbnail">
        {flight.thumbnail === null ? (
          <Icon name="aircraft" />
        ) : (
          <img
            src={`${HTTP_URL}units/aircraft/${encodeURIComponent(
              flight.thumbnail,
            )}/thumbnail`}
            alt=""
            loading="lazy"
          />
        )}
      </span>
      <span className="flight-text">
        <span>{flight.description}</span>
        <span>
          From {flight.departure}
          {flight.arrival && ` to ${flight.arrival}`}
        </span>
        <span>{flight.status}</span>
        {flight.player_slots > 0 && (
          <span className="player-slots">
            {flight.player_slots} player{" "}
            {flight.player_slots === 1 ? "slot" : "slots"}
          </span>
        )}
        {flight.missing_pilots > 0 && (
          <span className="problem">
            {flight.missing_pilots}{" "}
            {flight.missing_pilots === 1 ? "pilot" : "pilots"} missing
          </span>
        )}
      </span>
    </>
  );
}

export function FlightsPanel() {
  const ato = useAto();
  const { package: owner, flight: selected } = useAppSelector(selectSelection);
  const list = useScrollToSelected(selected?.id);

  return (
    <Panel title="Flights" icon="aircraft" className="grow">
      {ato.canEdit && (
        <p className="tip">
          <Icon name="info" />
          <span>
            To add flights to a package, edit the package by double clicking it
            or pressing the edit button.
          </span>
        </p>
      )}
      <ul className="list" ref={list}>
        {owner?.flights.map((f) => (
          <li key={f.id}>
            <button
              className="flight"
              aria-pressed={f.id === selected?.id}
              onClick={() => ato.selectFlight(owner, f)}
              onDoubleClick={() =>
                ato.canEdit && !ato.busy && ato.editFlight(f)
              }
            >
              <FlightCard flight={f} />
            </button>
          </li>
        ))}
        {owner === null && (
          <li className="empty">Select a package to see its flights.</li>
        )}
        {owner?.flights.length === 0 && (
          <li className="empty">This package has no flights.</li>
        )}
      </ul>
      <ItemButtons
        ato={ato}
        what="flight"
        item={selected}
        abort={isAbort(selected ? [selected] : [])}
        onEdit={() => selected && ato.editFlight(selected)}
        onClone={() => selected && ato.cloneFlight(selected)}
        onCancel={() => selected && ato.cancelFlight(selected)}
      />
    </Panel>
  );
}
