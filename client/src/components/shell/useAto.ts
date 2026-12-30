import { packageSelected } from "../../api/uiSlice";
import {
  selectOverview,
  selectPackages,
  selectShownSide,
} from "../../api/campaignSlice";
import { deselectFlight, selectFlight } from "../../api/flightsSlice";
import {
  AtoFlight,
  AtoPackage,
  Cloned,
  useCancelFlightMutation,
  useCancelPackageMutation,
  useCloneFlightMutation,
  useClonePackageMutation,
  useOpenEditFlightDialogMutation,
  useOpenEditPackageDialogMutation,
} from "../../api/liberationApi";
import { selectCan, selectControlsDesktop } from "../../api/sessionSlice";
import { useAppDispatch, useAppSelector } from "../../app/hooks";
import type { AppDispatch, RootState } from "../../app/store";

/** Selecting and changing packages and flights. */
export default function useAto() {
  const dispatch = useAppDispatch();
  const packages = useAppSelector(
    selectPackages(useAppSelector(selectShownSide)),
  );
  const inMission = useAppSelector(selectOverview)?.in_mission ?? false;
  const mayPlan = useAppSelector(selectCan("plan_missions"));
  const canEdit = useAppSelector(selectControlsDesktop);
  const [clonePackage, cloningPackage] = useClonePackageMutation();
  const [cancelPackage, cancellingPackage] = useCancelPackageMutation();
  const [cloneFlight, cloningFlight] = useCloneFlightMutation();
  const [cancelFlight, cancellingFlight] = useCancelFlightMutation();
  const [editPackage] = useOpenEditPackageDialogMutation();
  const [editFlight] = useOpenEditFlightDialogMutation();

  const select = (packageId: string | null, flightId?: string | null) => {
    dispatch(packageSelected(packageId));
    dispatch(flightId ? selectFlight(flightId) : deselectFlight());
  };
  const selectPackage = (chosen?: AtoPackage) =>
    select(chosen?.id ?? null, chosen?.flights[0]?.id);
  const selectClone = (clone: Cloned) =>
    select(clone.package_id, clone.flight_id);

  return {
    packages,
    canPlan: mayPlan,
    canEdit,
    // A second click before the first was answered would act on old information.
    busy:
      inMission ||
      cloningPackage.isLoading ||
      cancellingPackage.isLoading ||
      cloningFlight.isLoading ||
      cancellingFlight.isLoading,
    selectPackage,
    selectFlight: (owner: AtoPackage, flight: AtoFlight) =>
      select(owner.id, flight.id),
    editPackage: (p: AtoPackage) => {
      editPackage({ packageId: p.id });
    },
    editFlight: (f: AtoFlight) => {
      editFlight({ flightId: f.id });
    },
    clonePackage: async (p: AtoPackage) => {
      const result = await clonePackage({
        packageId: p.id,
        "if-match": p.revision,
      });
      if ("data" in result) {
        selectClone(result.data);
      }
    },
    cancelPackage: async (p: AtoPackage) => {
      const index = packages.findIndex((other) => other.id === p.id);
      const next = packages[index + 1] ?? packages[index - 1];
      const result = await cancelPackage({
        packageId: p.id,
        "if-match": p.revision,
      });
      // Flights that already started are ordered home, and the package stays.
      if ("data" in result && p.flights.every((f) => f.cancelable)) {
        dispatch((_: AppDispatch, getState: () => RootState) => {
          // Unless something else was selected in the meantime.
          if (getState().ui.selectedPackage === p.id) {
            selectPackage(next);
          }
        });
      }
    },
    cloneFlight: async (f: AtoFlight) => {
      const result = await cloneFlight({
        flightId: f.id,
        "if-match": f.revision,
      });
      if ("data" in result) {
        selectClone(result.data);
      }
    },
    cancelFlight: (f: AtoFlight) => {
      cancelFlight({ flightId: f.id, "if-match": f.revision });
    },
  };
}

export const isAbort = (flights: AtoFlight[]) =>
  flights.some((flight) => !flight.cancelable);
