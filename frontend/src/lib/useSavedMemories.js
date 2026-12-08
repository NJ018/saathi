import { useCallback, useEffect, useRef, useState } from "react";
import { getMemories } from "../api/client";
import { memoryDate } from "./memoryLane";

export default function useSavedMemories(accountId, companions) {
  const [scopes, setScopes] = useState({});
  const active = useRef(null);

  const load = useCallback((keys, signal) => {
    setScopes(previous => ({ ...previous, ...Object.fromEntries(keys.map(key => [key, { loading: true, entries: [] }])) }));
    for (const key of keys) {
      getMemories(accountId, key, AbortSignal.any([signal, AbortSignal.timeout(12_000)])).then(items => {
        if (!Array.isArray(items)) throw new Error("Invalid saved details response");
        const entries = items.filter(item => typeof item?.id === "string" && typeof item.quote === "string")
          .map(item => ({ ...item, savedAt: memoryDate(item.created_at) }));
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
    update(key, change) {
      setScopes(previous => ({ ...previous, [key]: { ...previous[key], entries: change(previous[key]?.entries ?? []) } }));
    },
  };
}
