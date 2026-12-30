const RELOAD_EVENT = "reckoning-reload";

/** Asks the event stream to fetch the whole campaign again. */
export const requestReload = () => {
  window.dispatchEvent(new Event(RELOAD_EVENT));
};

export function onReloadRequested(reload: () => void) {
  window.addEventListener(RELOAD_EVENT, reload);
  return () => window.removeEventListener(RELOAD_EVENT, reload);
}
