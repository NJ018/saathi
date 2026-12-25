import { useCallback, useEffect, useRef, useState } from "react";
import { getMemories } from "../api/client";
import { validDetails } from "./memoryLane";

export default function useSavedMemories(accountId, companions) {
  const [scopes, setScopes] = useState({});
  const active = useRef(null);

  const load = useCallback((keys, signal, { keep = false } = {}) => {
    // A reload keeps the cards on screen until the new list arrives.
    setScopes(previous => ({ ...previous, ...Object.fromEntries(keys.map(key => [key,
      { loading: true, entries: keep ? previous[key]?.entries ?? [] : [] }])) }));
    for (const key of keys) {
      getMemories(accountId, key, AbortSignal.any([signal, AbortSignal.timeout(12_000)])).then(items => {
        const entries = validDetails(items);
        if (!signal.aborted) setScopes(previous => ({ ...previous, [key]: { entries } }));
      }).catch(() => {
        if (!signal.aborted) setScopes(previous => ({ ...previous, [key]: { failed: true, entries: [] } }));
      });
    }
  }, [accountId]);

  useEffect(() => {
    if (!companions.length) return;
    const controller = new AbortController();
    active.current = controller;
    load(companions.map(companion => companion.key), controller.signal);
    return () => controller.abort();
  }, [companions, load]);

  const failed = companions.filter(companion => scopes[companion.key]?.failed);
  return {
    memories: companions.flatMap(companion => (scopes[companion.key]?.entries ?? []).map(memory => ({ ...memory, companion }))),
    pending: companions.some(companion => !scopes[companion.key] || scopes[companion.key].loading),
    failed,
    retry() {
      if (active.current && !active.current.signal.aborted) load(failed.map(companion => companion.key), active.current.signal);
    },
    // Another tab or Settings changed this companion's details (or every companion's, without a key).
    reload(key) {
      const keys = companions.map(companion => companion.key).filter(item => !key || item === key);
      if (active.current && !active.current.signal.aborted && keys.length) load(keys, active.current.signal, { keep: true });
    },
    update(key, change) {
      setScopes(previous => ({ ...previous, [key]: { ...previous[key], entries: change(previous[key]?.entries ?? []) } }));
    },
  };
}
