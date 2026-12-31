import {
  FrontLine as FrontLineModel,
} from "../../api/liberationApi";
import { planPackage } from "../../api/planPackage";
import { useAppDispatch } from "../../app/hooks";
import { Polyline } from "react-leaflet";

interface FrontLineProps {
  front: FrontLineModel;
}

function FrontLine(props: FrontLineProps) {
  const dispatch = useAppDispatch();
  return (
    <Polyline
      positions={props.front.extents}
      weight={16}
      color={"#fe7d0a"}
      eventHandlers={{
        contextmenu: () => {
          dispatch(planPackage("front-line", props.front.id));
        },
      }}
    />
  );
}

export default FrontLine;
