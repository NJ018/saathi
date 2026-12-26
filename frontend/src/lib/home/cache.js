// Home's server summaries, kept in memory for one signed-in account. App makes one cache inside the account's
// part of the page and clears it when that part unmounts, so signing out or switching accounts drops it and
// aborts its requests. Nothing is written to storage. It's an optimisation, not a source of truth: each screen
// keeps its own data, and a section that is forgotten or older than `ttl` is asked for again.
export const HOME_TTL_MS = 60_000;

export function createHomeCache({ ttl = HOME_TTL_MS, now = () => Date.now() } = {}) {
  const entries = new Map();        // section -> { at, value }
  const loads = new Map();          // section -> { promise, generation }
  const generations = new Map();    // section -> a number raised each time the section is forgotten
  // Replaced by clear(): StrictMode's second mount keeps the same cache, which must still answer afterwards.
  let controller = new AbortController();
  const generation = section => generations.get(section) ?? 0;

  function fresh(section) {
    const entry = entries.get(section);
    return entry && now() - entry.at < ttl ? entry.value : undefined;
  }

  // The section's value: from memory while fresh (unless forced), otherwise one request shared by every caller.
  // An answer that arrives after the section was forgotten is returned to its caller but never kept.
  function load(section, fetch, { force = false } = {}) {
    const kept = force ? undefined : fresh(section);
    if (kept !== undefined) return Promise.resolve(kept);
    const running = loads.get(section);
    if (running && running.generation === generation(section)) return running.promise;
    const started = generation(section);
    const { signal } = controller;
    const promise = Promise.resolve().then(() => fetch(signal)).then(value => {
      if (generation(section) === started && !signal.aborted) entries.set(section, { at: now(), value });
      return value;
    }).finally(() => { if (loads.get(section)?.promise === promise) loads.delete(section); });
    loads.set(section, { promise, generation: started });
    return promise;
  }

  // Forgetting "diary" also forgets "diary:2026-12" and any other month.
  function forget(...sections) {
    const known = new Set([...entries.keys(), ...loads.keys(), ...generations.keys()]);
    for (const section of sections) {
      for (const key of [section, ...[...known].filter(key => key.startsWith(`${section}:`))]) {
        entries.delete(key);
        generations.set(key, generation(key) + 1);
      }
    }
  }

  // Empties the cache and aborts every request in flight; an answer that still arrives is never kept. Later
  // loads ask again with a new signal.
  function clear() {
    entries.clear();
    loads.clear();
    controller.abort("closed");
    controller = new AbortController();
  }

  return { fresh, load, forget, clear, get signal() { return controller.signal; } };
}
