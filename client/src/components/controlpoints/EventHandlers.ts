import { ControlPoint } from "../../api/liberationApi";
import { planPackage } from "../../api/planPackage";
import { screenOpened } from "../../api/uiSlice";
import { useAppDispatch } from "../../app/hooks";

export const useLocationMarkerEventHandlers = (controlPoint: ControlPoint) => {
  const dispatch = useAppDispatch();
  return {
    click: () => {
      dispatch(screenOpened({ kind: "base", id: controlPoint.id }));
    },

    contextmenu: () => {
      dispatch(planPackage("control-point", controlPoint.id));
    },
  };
};
