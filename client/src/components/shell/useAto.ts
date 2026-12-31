import { packageSelected, screenOpened } from "../../api/uiSlice";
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
} from "../../api/liberationApi";
import { selectCan } from "../../api/sessionSlice";
import { useAppDispatch, useAppSelector } from "../../app/hooks";
import type { AppDispatch, RootState } from "../../app/store";

/** Selecting and changing packages and flights. */
export default function useAto() {
  const dispatch = useAppDispatch();
  const packages = useAppSelector(
    selectPackages(useAppSelector(selectShownSide)),
  );
  const locked = useAppSelector(selectOverview)?.locked != null;
  const mayPlan = useAppSelector(selectCan("plan_missions"));
  const [clonePackage, cloningPackage] = useClonePackageMutation();
  const [cancelPackage, cancellingPackage] = useCancelPackageMutation();
  const [cloneFlight, cloningFlight] = useCloneFlightMutation();
  const [cancelFlight, cancellingFlight] = useCancelFlightMutation();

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
    // A second click before the first was answered would act on old information.
    busy:
      locked ||
      cloningPackage.isLoading ||
      cancellingPackage.isLoading ||
      cloningFlight.isLoading ||
      cancellingFlight.isLoading,
    selectPackage,
    selectFlight: (owner: AtoPackage, flight: AtoFlight) =>
      select(owner.id, flight.id),
    editPackage: (p: AtoPackage) => {
      dispatch(screenOpened({ kind: "package", id: p.id }));
    },
    editFlight: (f: AtoFlight) => {
      dispatch(screenOpened({ kind: "flight", id: f.id }));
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
