import { useCallback, useEffect, useRef, useState } from "react";

/**
 * Loads data when the page opens. Returns {data, error, loading, reload}; error is the ApiError (its
 * message is user-facing).
 *
 * refreshKey (Session 12, spec §10): when it changes, the data is fetched again in the background. The
 * values on screen stay until the new answer arrives; a failed refresh keeps them (no flicker, no error
 * replacing good values).
 */
export function useApiData(fetcher, refreshKey = 0) {
  const [state, setState] = useState({ data: null, error: null, loading: true });
  const alive = useRef(true);

  const load = useCallback(async () => {
    setState((s) => ({ ...s, loading: true }));
    try {
      const data = await fetcher();
      if (alive.current) setState({ data, error: null, loading: false });
    } catch (error) {
      if (alive.current) setState({ data: null, error, loading: false });
    }
  }, [fetcher]);

  useEffect(() => {
    alive.current = true;
    load();
    return () => {
      alive.current = false;
    };
  }, [load]);

  const seenKey = useRef(refreshKey);
  useEffect(() => {
    if (seenKey.current === refreshKey) return;
    seenKey.current = refreshKey;
    fetcher()
      .then((data) => alive.current && setState({ data, error: null, loading: false }))
      .catch(() => {}); // keep the values on screen
  }, [refreshKey, fetcher]);

  return { ...state, reload: load };
}
