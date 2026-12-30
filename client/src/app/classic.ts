/** True in the app's own window when it was started with --classic-ui. */
export const CLASSIC_UI = new URLSearchParams(window.location.search).has(
  "classic",
);
