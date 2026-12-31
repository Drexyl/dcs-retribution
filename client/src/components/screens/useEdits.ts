import { useCallback, useEffect, useRef, useState } from "react";

type Answer = { data: unknown } | { error: unknown };

/**
 * Sends changes to something one at a time, each with the revision it applies to.
 *
 * The first is sent with the revision on screen, so it is refused if somebody else
 * changed the thing since. Those made while waiting for it are meant to follow it, so
 * they get the revision that it led to.
 */
export default function useEdits<Thing extends { revision: string }>(
  current: Thing | undefined,
  refetch: () => PromiseLike<{ data?: Thing }>,
) {
  const [waiting, setWaiting] = useState(0);
  const queue = useRef<Promise<unknown>>(Promise.resolve());
  const pending = useRef(0);
  const latest = useRef(current);
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);
  if (pending.current === 0) {
    latest.current = current;
  }

  const run = useCallback(
    <T extends Answer>(
      send: (revision: string, latest: Thing | undefined) => PromiseLike<T>,
    ) => {
      pending.current++;
      setWaiting(pending.current);
      const answer = queue.current.then(async () => {
        try {
          const result = await send(
            latest.current?.revision ?? "",
            latest.current,
          );
          // The thing may be gone, such as after handing a flight over.
          const fresh = mounted.current ? await refetch() : undefined;
          latest.current = fresh?.data ?? latest.current;
          return result;
        } finally {
          pending.current--;
          if (mounted.current) {
            setWaiting(pending.current);
          }
        }
      });
      queue.current = answer.catch(() => undefined);
      return answer;
    },
    [refetch],
  );
  return { run, busy: waiting > 0 };
}

export type Edits = ReturnType<typeof useEdits>;
