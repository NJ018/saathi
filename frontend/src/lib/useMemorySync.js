import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { getMemorySummary } from "../api/client";

// Memory Lane and Settings tell each other, in this tab and others, that saved details changed. A message
// says only what kind of change it was and for which companion, never any text.
export function useMemoryChannel(accountId, onChange) {
  const channel = useRef(null);
  const latest = useRef(onChange);
  useLayoutEffect(() => { latest.current = onChange; });

  useEffect(() => {
    if (typeof BroadcastChannel !== "function" || !accountId) return;
    const current = new BroadcastChannel(`saathi-memory:${accountId}`);
    current.onmessage = event => {
      const { type, persona } = event.data ?? {};
      if (typeof type === "string") latest.current?.({ type, persona: typeof persona === "string" ? persona : null });
    };
    channel.current = current;
    return () => {
      if (channel.current === current) channel.current = null;
      current.close();
    };
  }, [accountId]);

  return useCallback((type, persona = null) => channel.current?.postMessage({ type, persona }), []);
}

function readSummary(value) {
  if (!value || typeof value !== "object" || !Array.isArray(value.companions)) throw new Error("Invalid saved details summary");
  return {
    paused: value.paused === true,
    companions: value.companions.filter(item => typeof item?.persona === "string" && Number.isInteger(item.count)),
    limits: value.limits && typeof value.limits === "object" ? value.limits : null,
  };
}

// Counts per companion (no text), including companions this account can't open, and the account-wide pause.
export function useMemorySummary(accountId) {
  const [summary, setSummary] = useState(null);
  const [failed, setFailed] = useState(false);
  const [revision, setRevision] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    getMemorySummary(accountId, AbortSignal.any([controller.signal, AbortSignal.timeout(12_000)]))
      .then(value => {
        if (controller.signal.aborted) return;
        setSummary(readSummary(value));
        setFailed(false);
      })
      .catch(() => { if (!controller.signal.aborted) setFailed(true); });
    return () => controller.abort();
  }, [accountId, revision]);

  const reload = useCallback(() => setRevision(value => value + 1), []);
  return { summary, failed, reload, setSummary };
}
