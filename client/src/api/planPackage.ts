import type { AppDispatch, RootState } from "../app/store";
import { selectShownSide } from "./campaignSlice";
import { TargetKind, liberationApi } from "./liberationApi";
import { noticeShown, selectCan } from "./sessionSlice";
import { screenOpened } from "./uiSlice";

let waiting = false;

/**
 * Plans a package for something and opens it. Does nothing for those who can't.
 *
 * Not a hook, because markers that render again while being dragged drop the drag.
 */
export const planPackage =
  (kind: TargetKind, targetId: string) =>
  async (dispatch: AppDispatch, getState: () => RootState) => {
    const state = getState();
    const { overview } = state.campaign;
    if (waiting || overview === null || !selectCan("plan_missions")(state)) {
      return;
    }
    if (overview.locked !== null) {
      dispatch(noticeShown(overview.locked));
      return;
    }
    waiting = true;
    try {
      const result = await dispatch(
        liberationApi.endpoints.createPackage.initiate({
          "if-match": String(overview.turn),
          newPackageRequest: {
            side: selectShownSide(state),
            kind,
            target_id: targetId,
          },
        }),
      );
      if ("data" in result) {
        dispatch(
          screenOpened({
            kind: "package",
            id: result.data.package_id,
            isNew: true,
          }),
        );
      }
    } finally {
      waiting = false;
    }
  };
