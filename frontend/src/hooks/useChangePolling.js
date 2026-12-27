import { useCallback, useEffect, useRef } from "react";
import { getChanges } from "../api/changes.js";

// Used only until the server has answered once: the interval itself is poll_seconds in config.yaml,
// delivered with every GET /changes answer (spec §1 rule 7, C106).
export const FALLBACK_POLL_SECONDS = 30;

const isHidden = () => typeof document !== "undefined" && document.visibilityState === "hidden";

/**
 * Automatic refresh (spec §10, D11, Session 12). Asks GET /changes every poll_seconds while the tab is
 * visible. When the version differs from the last one seen, calls onChange (the first answer only sets the
 * starting version). Paused while the tab is hidden (no timer, no request); checks at once when it becomes
 * visible again. Returns checkNow(), used right after the user's own actions. A failed check keeps the
 * values on screen and tries again at the next interval. Never more than one request at a time.
 */
export function useChangePolling(onChange) {
  const onChangeRef = useRef(onChange);
  useEffect(() => {
    onChangeRef.current = onChange;
  }, [onChange]);
  const checkRef = useRef(() => {});

  useEffect(() => {
    let alive = true;
    let timer = null;
    let busy = false;
    let again = false; // a check was asked for while one was running
    let last = null;
    let seconds = null;

    const stop = () => {
      clearTimeout(timer);
      timer = null;
    };
    const schedule = () => {
      stop();
      if (alive && !isHidden()) timer = setTimeout(check, (seconds ?? FALLBACK_POLL_SECONDS) * 1000);
    };

    async function check() {
      if (!alive) return;
      if (isHidden()) return stop();
      if (busy) {
        again = true;
        return;
      }
      busy = true;
      try {
        const r = await getChanges();
        if (!alive) return;
        if (Number.isFinite(r?.poll_seconds) && r.poll_seconds > 0) seconds = r.poll_seconds;
        if (Number.isInteger(r?.version)) {
          const changed = last !== null && r.version !== last;
          last = r.version;
          if (changed) onChangeRef.current?.();
        }
      } catch {
        // keep the current values; the next interval tries again
      } finally {
        busy = false;
        if (alive && again) {
          again = false;
          check();
        } else {
          schedule();
        }
      }
    }

    const onVisibility = () => (isHidden() ? stop() : check());
    document.addEventListener("visibilitychange", onVisibility);
    checkRef.current = check;
    check();
    return () => {
      alive = false;
      stop();
      document.removeEventListener("visibilitychange", onVisibility);
      checkRef.current = () => {};
    };
  }, []);

  return useCallback(() => checkRef.current(), []);
}
