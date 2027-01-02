import { selectControlPoints } from "../../api/controlPointsSlice";
import { useAppSelector } from "../../app/hooks";
import ControlPoint from "../controlpoints";
import { isAtSea, useShowsPlannedShips } from "../live/useLive";
import { LayerGroup } from "react-leaflet";

export default function ControlPointsLayer() {
  const controlPoints = useAppSelector(selectControlPoints);
  // Otherwise carriers are among the live ships.
  const withShips = useShowsPlannedShips();
  const shown = Object.values(controlPoints.controlPoints).filter(
    (controlPoint) => withShips || !isAtSea(controlPoint.sidc)
  );
  return (
    <LayerGroup>
      {shown.map((controlPoint) => {
        return (
          <ControlPoint key={controlPoint.id} controlPoint={controlPoint} />
        );
      })}
    </LayerGroup>
  );
}
