import {
  ControlPoint,
  useOpenControlPointInfoDialogMutation,
  useOpenNewControlPointPackageDialogMutation,
} from "../../api/liberationApi";

export const useLocationMarkerEventHandlers = (controlPoint: ControlPoint) => {
  const [openInfoDialog] = useOpenControlPointInfoDialogMutation();
  const [openNewPackageDialog] = useOpenNewControlPointPackageDialogMutation();
  return {
    click: () => {
      openInfoDialog({ cpId: controlPoint.id });
    },

    contextmenu: () => {
      openNewPackageDialog({ cpId: controlPoint.id });
    },
  };
};
