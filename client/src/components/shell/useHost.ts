import { selectHost, selectOverview } from "../../api/campaignSlice";
import {
  useSaveCampaignMutation,
  useStartNewGameMutation,
} from "../../api/liberationApi";
import { selectCan, selectControlsDesktop } from "../../api/sessionSlice";
import { PlainScreen, screenOpened } from "../../api/uiSlice";
import { useAppDispatch, useAppSelector } from "../../app/hooks";
import { useEffect } from "react";

export function useOpenScreen() {
  const dispatch = useAppDispatch();
  return (kind: PlainScreen) => {
    dispatch(screenOpened({ kind }));
  };
}

/** Opening and saving campaigns. Null for anyone but the admin. */
export default function useHost() {
  const isAdmin = useAppSelector(selectCan("administer"));
  const host = useAppSelector(selectHost);
  const hasCampaign = useAppSelector(selectOverview) !== null;
  const open = useOpenScreen();
  const [save, saving] = useSaveCampaignMutation();
  const [startNewGame, starting] = useStartNewGameMutation();
  if (!isAdmin) {
    return null;
  }
  return {
    hasCampaign,
    busy: saving.isLoading || starting.isLoading,
    newGame: () => {
      startNewGame();
    },
    open: () => open("open"),
    save: () => {
      if (host?.file_name) {
        save({ saveRequest: {} });
      } else {
        open("save-as");
      }
    },
    saveAs: () => open("save-as"),
  };
}

const typing = (target: EventTarget | null) =>
  target instanceof HTMLElement &&
  target.closest("input, textarea, select") !== null;

/** The old menu's shortcuts. A browser has its own uses for some of them. */
export function useShortcuts() {
  const inAppWindow = useAppSelector(selectControlsDesktop);
  const covered = useAppSelector((state) => state.ui.screens.length > 0);
  const choosing = useAppSelector(selectHost)?.new_game !== "none";
  const host = useHost();
  useEffect(() => {
    if (!inAppWindow || host === null || covered || choosing) {
      return;
    }
    const press = (event: KeyboardEvent) => {
      if (!event.ctrlKey || event.shiftKey || event.altKey || event.repeat) {
        return;
      }
      const key = event.key.toLowerCase();
      const action = {
        n: host.newGame,
        o: host.open,
        s: host.hasCampaign ? host.save : undefined,
        a: host.hasCampaign ? host.saveAs : undefined,
      }[key];
      if (action === undefined || host.busy || typing(event.target)) {
        return;
      }
      event.preventDefault();
      action();
    };
    window.addEventListener("keydown", press);
    return () => window.removeEventListener("keydown", press);
  });
}
