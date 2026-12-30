import { useRef } from "react";

/** Lets a slow callback read the newest value, not the one it started with. */
export function useLatest<T>(value: T) {
  const latest = useRef(value);
  latest.current = value;
  return latest;
}
