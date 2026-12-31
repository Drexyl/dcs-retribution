import { LiveryRequest } from "../../api/liberationApi";
import { Select } from "./fields";

/** Chooses between the default, the squadron's own set, and one livery for all. */
const isListed = (id: string | null, liveries: { id: string }[]) =>
  id === null || liveries.some((l) => l.id === id);

export default function LiverySelect(props: {
  livery: string | null;
  useSet: boolean;
  hasSet: boolean;
  liveries: { id: string; name: string }[];
  defaultName: string;
  disabled?: boolean;
  onChange: (livery: Required<LiveryRequest>) => void;
}) {
  return (
    <Select
      label="Livery"
      value={props.useSet ? "set" : `id:${props.livery ?? ""}`}
      options={[
        ["id:", props.defaultName],
        ...(props.hasSet ? [["set", "Squadron's set"] as const] : []),
        ...(isListed(props.livery, props.liveries)
          ? []
          : [[`id:${props.livery}`, `${props.livery} (not found)`] as const]),
        ...props.liveries.map((l) => [`id:${l.id}`, l.name] as const),
      ]}
      disabled={props.disabled}
      onChange={(value) =>
        props.onChange({
          livery: value === "set" ? null : value.slice(3) || null,
          use_livery_set: value === "set",
        })
      }
    />
  );
}
