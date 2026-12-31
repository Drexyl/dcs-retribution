import { BaseSupplies, Supply } from "../../api/liberationApi";

export const amount = (item: Supply, value: number) =>
  item.counted ? String(value) : `${Math.round(value)} t`;

// Below this share of what there should be, a base is short of something.
const SHORT = 0.35;

export default function SuppliesTable(props: { supplies: BaseSupplies }) {
  const { items, is_source, effects } = props.supplies;
  return (
    <>
      <p>
        {is_source
          ? "New supplies are made or arrive here every turn."
          : "Supplies come from other bases by road, by sea and by air."}
      </p>
      {effects.map((effect) => (
        <p key={effect} className="warn">
          {effect}
        </p>
      ))}
      <table className="grid-table">
        <thead>
          <tr>
            <th>Supply</th>
            <th>In stock</th>
            <th>Planned</th>
            <th>On the way</th>
            <th>Should have</th>
          </tr>
        </thead>
        <tbody>
          {items.map((item) => (
            <tr key={item.id}>
              <td>{item.name}</td>
              <td className={item.stock < item.target * SHORT ? "warn" : ""}>
                {amount(item, item.stock)}
              </td>
              <td>{amount(item, item.planned)}</td>
              <td>{amount(item, item.on_the_way)}</td>
              <td>{amount(item, item.target)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="hint">
        Planned is what this turn&apos;s flights take if they come back empty.
        What they don&apos;t use goes back into stock.
      </p>
    </>
  );
}
