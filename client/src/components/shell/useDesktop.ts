import {
  DesktopAction,
  useRunDesktopActionMutation,
} from "../../api/liberationApi";
import { selectControlsDesktop } from "../../api/sessionSlice";
import { useAppSelector } from "../../app/hooks";

/** What only the app's own window can do. Null in a browser. */
export default function useDesktop() {
  const available = useAppSelector(selectControlsDesktop);
  const [run, { isLoading }] = useRunDesktopActionMutation();
  if (!available) {
    return null;
  }
  return {
    busy: isLoading,
    run: (action: DesktopAction, turn?: number) => {
      run({ action, turn });
    },
  };
}
