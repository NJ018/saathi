// Home's server sections, each loaded on its own so one failure never holds up another
// (docs/HOME_DASHBOARD.md#architecture). Each spec is { key, enabled, fetch(signal) }; fetch returns a
// trimmed summary, which the account's cache keeps for a minute. A section is "off" when it isn't wanted,
// "loading", "ready" with a value, or "error" with a message (never shown as an empty list).
// Coming back to the tab asks again for sections older than a minute; nothing polls.
import { useCallback, useEffect, useRef, useState } from "react";

const offline = error => error instanceof TypeError || (typeof navigator !== "undefined" && navigator.onLine === false);

function failure(error, what) {
  if (offline(error)) return `You’re offline, so ${what} couldn’t be loaded.`;
  return `${what[0].toUpperCase()}${what.slice(1)} couldn’t be loaded.`;
}

export default function useHomeSummaries(cache, specs) {
  const latest = useRef(specs);
  latest.current = specs;
  const order = useRef({});
  const [sections, setSections] = useState(() => Object.fromEntries(specs.map(spec => {
    if (!spec.enabled) return [spec.key, { status: "off" }];
    const value = cache.fresh(spec.key);
    return [spec.key, value === undefined ? { status: "loading" } : { status: "ready", value }];
  })));

  const load = useCallback((spec, { force = false, quiet = false } = {}) => {
    const ticket = (order.current[spec.key] ?? 0) + 1;
    order.current[spec.key] = ticket;
    const settle = next => { if (order.current[spec.key] === ticket) setSections(previous => ({ ...previous, [spec.key]: next })); };
    if (!spec.enabled) { settle({ status: "off" }); return; }
    const kept = force ? undefined : cache.fresh(spec.key);
    if (kept !== undefined) { settle({ status: "ready", value: kept }); return; }
    // A quiet refresh keeps what is shown until the answer comes; a first load or a retry says it's loading.
    if (!quiet) settle({ status: "loading" });
    cache.load(spec.key, spec.fetch, { force }).then(value => settle({ status: "ready", value }), error => {
      if (error?.name === "AbortError") return;      // cleared with the account, or StrictMode’s first mount
      if (quiet) setSections(previous => previous[spec.key]?.status === "ready" ? previous : { ...previous, [spec.key]: { status: "error", error: failure(error, spec.what) } });
      else settle({ status: "error", error: failure(error, spec.what) });
    });
  }, [cache]);

  const wanted = specs.map(spec => `${spec.key}:${spec.enabled ? 1 : 0}`).join(",");
  useEffect(() => {
    for (const spec of latest.current) load(spec);
  }, [wanted, load]);

  useEffect(() => {
    function look() {
      if (document.visibilityState === "hidden") return;
      for (const spec of latest.current) if (spec.enabled && cache.fresh(spec.key) === undefined) load(spec, { quiet: true });
    }
    window.addEventListener("focus", look);
    document.addEventListener("visibilitychange", look);
    window.addEventListener("online", look);
    return () => {
      window.removeEventListener("focus", look);
      document.removeEventListener("visibilitychange", look);
      window.removeEventListener("online", look);
      // Answers after Home closes are dropped (the cache still keeps them for next time).
      for (const key of Object.keys(order.current)) order.current[key] += 1;
    };
  }, [cache, load]);

  const retry = useCallback(key => {
    const spec = latest.current.find(item => item.key === key);
    if (spec) load(spec, { force: true });
  }, [load]);

  return { sections, retry };
}
