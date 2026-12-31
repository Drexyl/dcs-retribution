import { selectOverview, selectShownSide } from "../../api/campaignSlice";
import {
  useCancelTransferMutation,
  useListTransfersQuery,
} from "../../api/liberationApi";
import { useAppSelector } from "../../app/hooks";

export default function Transfers() {
  const side = useAppSelector(selectShownSide);
  const turn = useAppSelector(selectOverview)?.turn;
  const { currentData: transfers, isError } = useListTransfersQuery({ side });
  const [cancel, { isLoading }] = useCancelTransferMutation();
  if (!transfers) {
    return <p>{isError ? "Transfers can't be shown." : "Loading..."}</p>;
  }
  if (transfers.length === 0) {
    return (
      <p>
        Nothing is being moved. Open a base on the map to send units or
        supplies.
      </p>
    );
  }
  return (
    <ul className="item-list">
      {transfers.map((t) => (
        <li key={t.id}>
          <span>
            {t.cargo ? "Supplies" : `${t.size} units`} from {t.origin} to{" "}
            {t.destination}
            {t.position !== t.origin && `, now at ${t.position}`}
            <span className="hint block">{t.transport}</span>
            <span className="hint block">
              {t.cargo && `${t.cargo}, on `}
              {t.units.map((u) => `${u.count} × ${u.name}`).join(", ")}
            </span>
          </span>
          {t.can_cancel && (
            <button
              className="stop small"
              disabled={isLoading}
              onClick={() =>
                cancel({ transferId: t.id, "if-match": String(turn) })
              }
            >
              Cancel
            </button>
          )}
        </li>
      ))}
    </ul>
  );
}
