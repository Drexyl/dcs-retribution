import { Tradeable, UnitKind } from "../../api/liberationApi";
import { money } from "../shell/format";
import UnitInfo from "./UnitInfo";
import { MouseEvent, useState } from "react";

const amount = (event: MouseEvent) =>
  event.shiftKey ? 10 : event.ctrlKey || event.metaKey ? 5 : 1;

const change = (ordered: number) =>
  ordered > 0 ? `+${ordered}` : ordered < 0 ? `−${-ordered}` : "";

/** Things to buy and sell. What is ordered arrives next turn. */
export default function TradeTable(props: {
  kind: UnitKind;
  items: Tradeable[];
  onTrade: (item: Tradeable, quantity: number) => void;
}) {
  const [about, setAbout] = useState<string | null>(null);
  return (
    <>
      <div className="table-scroll">
        <table className="grid-table">
          <thead>
            <tr>
              <th>Unit</th>
              <th className="number">Price</th>
              <th className="number">Here</th>
              <th className="number">Next turn</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {props.items.map((item) => (
              <tr key={item.id}>
                <td>
                  <button
                    className="link"
                    onClick={() => setAbout(item.unit_type)}
                  >
                    {item.name}
                  </button>
                </td>
                <td className="number">{money(item.price)}</td>
                <td className="number">{item.present}</td>
                <td className="number">{change(item.ordered)}</td>
                <td className="number">
                  <button
                    aria-label={`Sell ${item.name}`}
                    disabled={!item.can_sell}
                    onClick={(e) => props.onTrade(item, -amount(e))}
                  >
                    −
                  </button>{" "}
                  <button
                    aria-label={`Buy ${item.name}`}
                    disabled={!item.can_buy}
                    onClick={(e) => props.onTrade(item, amount(e))}
                  >
                    +
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {props.items.length > 0 && (
        <p className="hint">Hold Ctrl for 5 at a time, or Shift for 10.</p>
      )}
      {about !== null && (
        <UnitInfo
          kind={props.kind}
          name={about}
          onClose={() => setAbout(null)}
        />
      )}
    </>
  );
}
