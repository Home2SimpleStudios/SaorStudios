// Preact hooks over the core store. The only core module that imports
// Preact, so store.js / clock.js / timing.js stay testable in Node.

import { useEffect, useRef, useState } from '../lib/html.js';
import { shallowEqual, store } from './store.js';
import { agentPresence, nextPresenceChangeMs } from './activity.js';

/**
 * Subscribe a component to a slice of the store. Re-renders only when
 * selector(state) changes by shallowEqual. Selectors may return new arrays or
 * objects as long as their members keep identity (see selectProject).
 *   const clip = useStore((s) => selectClip(s, id));
 */
export function useStore(selector) {
  const [, forceRender] = useState(0);
  const selectorRef = useRef(selector);
  const valueRef = useRef();
  selectorRef.current = selector;
  valueRef.current = selector(store.getState());

  useEffect(() => {
    const check = (state) => {
      const next = selectorRef.current(state);
      if (!shallowEqual(next, valueRef.current)) {
        valueRef.current = next;
        forceRender((n) => n + 1);
      }
    };
    check(store.getState()); // catch updates between render and subscribe
    return store.subscribe(check);
  }, []);

  return valueRef.current;
}

/**
 * Agent presence ('disconnected' | 'connected' | 'acting', ARCHITECTURE 10.10),
 * re-rendering when it times out (acting -> connected -> disconnected) even if
 * no new activity arrives.
 */
export function useAgentPresence() {
  const activity = useStore((s) => s.activity);
  const [, tick] = useState(0);
  const presence = agentPresence(activity);
  // Re-armed after every change, so acting -> connected -> disconnected each get a timer.
  useEffect(() => {
    const left = nextPresenceChangeMs(activity);
    if (left === null) return undefined;
    const id = setTimeout(() => tick((n) => n + 1), left + 50);
    return () => clearTimeout(id);
  }, [activity, presence]);
  return presence;
}

/** Re-render every `ms` (relative times like "12 s ago"). */
export function useNow(ms = 10000) {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), ms);
    return () => clearInterval(id);
  }, [ms]);
  return now;
}
