import { ControlPoint as ControlPointModel } from "../../api/liberationApi";
import { MobileControlPoint } from "./MobileControlPoint";
import { SuspectedArea } from "../tgos/shared";
import { StaticControlPoint } from "./StaticControlPoint";

interface ControlPointProps {
  controlPoint: ControlPointModel;
}

export default function ControlPoint(props: ControlPointProps) {
  if (props.controlPoint.mobile) {
    return <MobileControlPoint {...props} />;
  } else {
    const { position, area_radius, blue } = props.controlPoint;
    return (
      <>
        <SuspectedArea position={position} radius={area_radius} blue={blue} />
        <StaticControlPoint {...props} />
      </>
    );
  }
}
