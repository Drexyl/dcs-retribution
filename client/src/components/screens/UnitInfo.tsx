import { UnitKind, useGetUnitInfoQuery } from "../../api/liberationApi";
import { money } from "../shell/format";
import Dialog from "./Dialog";

export default function UnitInfo(props: {
  kind: UnitKind;
  name: string;
  onClose: () => void;
}) {
  const { kind, name } = props;
  const { data, isError } = useGetUnitInfoQuery({ kind, name });
  const query = new URLSearchParams({ kind, name });
  return (
    <Dialog
      title={data?.name ?? name}
      label="About this unit"
      onClose={props.onClose}
    >
      {isError && <p>Nothing is known about it.</p>}
      {data && (
        <>
          {data.has_banner && (
            <img
              className="unit-banner"
              src={`/api/units/banner?${query}`}
              alt=""
            />
          )}
          <dl className="facts">
            <dt>Made by</dt>
            <dd>
              {data.manufacturer}, {data.country}
            </dd>
            <dt>Role</dt>
            <dd>{data.role}</dd>
            <dt>In service since</dt>
            <dd>{data.introduced}</dd>
            <dt>Price</dt>
            <dd>{money(data.price)}</dd>
            {data.tasks.length > 0 && (
              <>
                <dt>Tasks</dt>
                <dd>{data.tasks.join(", ")}</dd>
              </>
            )}
          </dl>
          <p className="description">{data.description}</p>
        </>
      )}
    </Dialog>
  );
}
