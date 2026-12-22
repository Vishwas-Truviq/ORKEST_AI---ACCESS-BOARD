import { useEffect, useRef, useState } from 'react';

/** Without any activity for this long the operator is signed out. */
export const IDLE_LIMIT_MS = 5 * 60_000;
/** The "Stay signed in" notice is shown for the last part of it. */
export const IDLE_WARNING_MS = 60_000;
const KEY = 'orkest-board-last-active';
const EVENTS = ['pointerdown', 'pointermove', 'keydown', 'wheel', 'touchstart'] as const;

/** Used only when the browser's storage is off: then it is known in this page only. */
let inThisPage: number | null = null;
/** The moment of the last activity is kept in the browser's storage, so all tabs share it and it is still known after the browser was closed. */
export const markActive = (now = Date.now()): void => {
  inThisPage = now;
  try {
    localStorage.setItem(KEY, String(now));
  } catch {
    /* storage is off */
  }
};
const lastActive = (): number | null => {
  try {
    return Number(localStorage.getItem(KEY)) || null;
  } catch {
    return inThisPage;
  }
};
/** For a session the browser remembered: true when it may not be used any more. No known activity counts as too long ago. */
export const sessionIsStale = (now = Date.now()): boolean => {
  const last = lastActive();
  return last === null || now - last >= IDLE_LIMIT_MS;
};

/** Work that must not be interrupted: a build that is being waited for, or an access code that is shown only once. */
const holds = new Set<symbol>();
export function useHoldSession(active: boolean): void {
  useEffect(() => {
    if (!active) return;
    const hold = Symbol('hold');
    holds.add(hold);
    return () => {
      holds.delete(hold);
      markActive(); // the five minutes start again when the work is done
    };
  }, [active]);
}

/** Signs out after IDLE_LIMIT_MS without activity. Returns the seconds left while the notice should be shown, else null. */
export function useIdleSignOut(signedIn: boolean, onIdle: () => void): number | null {
  const [left, setLeft] = useState<number | null>(null);
  const onIdleRef = useRef(onIdle);
  onIdleRef.current = onIdle;
  useEffect(() => {
    if (!signedIn) return;
    let seen = lastActive() ?? Date.now();
    let done = false;
    const check = () => {
      if (done) return;
      const now = Date.now();
      if (holds.size > 0) {
        seen = now;
        markActive(now);
      }
      const rest = IDLE_LIMIT_MS - (now - Math.max(seen, lastActive() ?? 0));
      if (rest <= 0) {
        done = true;
        setLeft(null);
        onIdleRef.current();
      } else setLeft(rest <= IDLE_WARNING_MS ? Math.ceil(rest / 1000) : null);
    };
    const active = () => {
      const now = Date.now();
      if (done || now - seen < 1000) return;
      check(); // a computer that was asleep: the first touch must not bring an old session back
      if (done) return;
      seen = now;
      markActive(now);
      setLeft(null);
    };
    check();
    const timer = window.setInterval(check, 1000);
    EVENTS.forEach((e) => window.addEventListener(e, active, { passive: true }));
    document.addEventListener('visibilitychange', check);
    return () => {
      window.clearInterval(timer);
      EVENTS.forEach((e) => window.removeEventListener(e, active));
      document.removeEventListener('visibilitychange', check);
      setLeft(null);
    };
  }, [signedIn]);
  return left;
}
