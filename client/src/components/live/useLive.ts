import { selectHost } from "../../api/campaignSlice";
import { LiveMission, useGetLiveMissionQuery } from "../../api/liberationApi";
import { isFlown, selectUi } from "../../api/uiSlice";
import { useAppSelector } from "../../app/hooks";

/** True while the map shows the mission being flown instead of the plan. */
export function useIsLive(): boolean {
  const phase = useAppSelector(selectHost)?.phase;
  return useAppSelector(selectUi).live && isFlown(phase);
}

/** The latest from the mission. Null until DCS sends something. */
export default function useLive(): LiveMission | null {
  const isLive = useIsLive();
  const { currentData } = useGetLiveMissionQuery(undefined, {
    skip: !isLive,
    refetchOnMountOrArgChange: true,
  });
  return (isLive && currentData) || null;
}

/** True once the map can show where things really are. Changes less often. */
export function useHasLiveData(): boolean {
  const isLive = useIsLive();
  const { hasData } = useGetLiveMissionQuery(undefined, {
    skip: !isLive,
    selectFromResult: ({ currentData }) => ({ hasData: !!currentData }),
  });
  return isLive && hasData;
}

// The name of the layer with the campaign's ships while the map is live.
export const PLANNED_SHIPS = "Ships (planned)";

/** Whether to show ships where the campaign has them, which they soon leave. */
export function useShowsPlannedShips(): boolean {
  const { layers } = useAppSelector(selectUi);
  return !useHasLiveData() || layers[PLANNED_SHIPS] === true;
}

/** True for carriers and the like. See SymbolSet in game/sidc.py. */
export const isAtSea = (sidc: string) => sidc.slice(4, 6) === "30";
