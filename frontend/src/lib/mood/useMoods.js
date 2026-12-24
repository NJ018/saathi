// Mood check-ins on this device for one account, shared by Home and Mood Insights (docs/MOOD_INSIGHTS.md).
//
// Every change goes through ./store.js, and a screen shows it as saved only after the write succeeded. Other
// tabs' changes arrive through the `storage` event, and screens in this tab hear about a change at once.
// After another tab writes, this tab checks its own writes from the last few seconds: one that was simply
// lost is applied again, and a real clash is kept as a conflict for the user to settle.
//
// The registry below is per account and lives only in this tab's memory. It never holds another account's
// check-ins on screen, because each screen asks for its own account, and it is dropped when no screen uses it.
import { useEffect, useState } from "react";
import { clockLooksWrong, stampFor } from "./time.js";
import * as store from "./store.js";

const tabs = new Map();
const WATCH_MS = 10_000;

function tabFor(accountId) {
  if (!tabs.has(accountId)) tabs.set(accountId, { writes: [], conflicts: [], listeners: new Set(), onStorage: null });
  return tabs.get(accountId);
}

function notify(accountId) {
  for (const listener of tabs.get(accountId)?.listeners ?? []) listener();
}

const writeId = item => item.kind === "put" ? item.record.id : item.id;

function track(accountId, writes = []) {
  if (!writes.length) return;
  const tab = tabFor(accountId);
  const now = Date.now();
  // Only the latest write to each check-in is watched: a check-in this tab deleted is not a conflict with its
  // own earlier save.
  const ids = new Set(writes.map(writeId));
  tab.writes = [...tab.writes.filter(item => now - item.at <= WATCH_MS && !ids.has(writeId(item))), ...writes.map(item => ({ ...item, at: now }))];
}

const conflictKey = item => `${item.kind}:${item.mine?.id ?? item.theirs?.id}:${item.mine?.version ?? ""}:${item.theirs?.version ?? ""}`;

function verify(accountId) {
  const tab = tabFor(accountId);
  const result = store.verifyWrites(accountId, tab.writes);
  tab.writes = result.writes;
  const known = new Set(tab.conflicts.map(conflictKey));
  const fresh = result.conflicts.filter(item => !known.has(conflictKey(item)));
  if (fresh.length) tab.conflicts = [...tab.conflicts, ...fresh];
}

function subscribe(accountId, listener) {
  const tab = tabFor(accountId);
  tab.listeners.add(listener);
  if (!tab.onStorage) {
    tab.onStorage = event => {
      if (event.key !== null && event.key !== store.moodsKey(accountId)) return;
      verify(accountId);
      notify(accountId);
    };
    window.addEventListener("storage", tab.onStorage);
  }
  return () => {
    tab.listeners.delete(listener);
    if (tab.listeners.size) return;
    window.removeEventListener("storage", tab.onStorage);
    tab.onStorage = null;
    const now = Date.now();
    if (!tab.conflicts.length && !tab.writes.some(item => now - item.at <= WATCH_MS)) tabs.delete(accountId);
  };
}

// The moment a check-in is made, or null when the device clock is too far off to date it.
export function stampNow() {
  const now = new Date();
  return clockLooksWrong(now) ? null : stampFor(now);
}

export default function useMoods(accountId) {
  const [state, setState] = useState(() => store.readMoods(accountId));
  const [conflicts, setConflicts] = useState(() => tabs.get(accountId)?.conflicts ?? []);

  useEffect(() => {
    const refresh = () => {
      setState(store.readMoods(accountId));
      setConflicts(tabs.get(accountId)?.conflicts ?? []);
    };
    const unsubscribe = subscribe(accountId, refresh);
    track(accountId, store.importLegacy(accountId).writes);
    verify(accountId);
    notify(accountId);
    return unsubscribe;
  }, [accountId]);

  function run(result) {
    track(accountId, result.writes);
    notify(accountId);
    return result;
  }

  function setQuickMood(mood) {
    const stamp = stampNow();
    if (!stamp) return { error: "clock" };
    return { ...run(store.setQuickMood(accountId, mood, { stamp, id: crypto.randomUUID() })), day: stamp.day };
  }

  function createCheckin({ id, mood, intensity = null, note = "" }) {
    const stamp = stampNow();
    if (!stamp) return { error: "clock" };
    return run(store.createCheckin(accountId, { id, mood, intensity, note, source: "mood-insights", stamp }));
  }

  function dismissConflict(conflict) {
    const tab = tabFor(accountId);
    tab.conflicts = tab.conflicts.filter(item => conflictKey(item) !== conflictKey(conflict));
    notify(accountId);
  }

  // Settles a clash between this tab and another one. "mine" keeps what this tab saved; "theirs" keeps what is
  // stored now. A version deleted elsewhere comes back as a new check-in, so a deleted ID is never reused.
  function resolveConflict(conflict, choice) {
    let result = { ok: true };
    if (choice === "mine" && conflict.kind === "kept") {
      result = run(store.removeCheckin(accountId, conflict.theirs.id, { base: conflict.theirs.version }));
    } else if (choice === "mine" && conflict.theirs) {
      const { mine, theirs } = conflict;
      const reselect = store.isQuickSource(mine.source) && mine.recordedAt !== theirs.recordedAt
        ? { day: mine.day, recordedAt: mine.recordedAt, timeZone: mine.timeZone } : null;
      result = run(store.updateCheckin(accountId, mine.id, { mood: mine.mood, intensity: mine.intensity ?? null, note: mine.note ?? "" },
        { base: theirs.version, reselect }));
    } else if (choice === "mine") {
      const { mine } = conflict;
      result = run(store.createCheckin(accountId, { id: crypto.randomUUID(), mood: mine.mood, intensity: mine.intensity ?? null,
        note: mine.note ?? "", source: mine.source, stamp: { recordedAt: mine.recordedAt, timeZone: mine.timeZone, day: mine.day } }));
    }
    if (!result.error) dismissConflict(conflict);
    return result;
  }

  return {
    ...state,
    conflicts,
    setQuickMood,
    clearQuickMood: day => run(store.clearQuickMood(accountId, day)),
    createCheckin,
    updateCheckin: (id, changes, base) => run(store.updateCheckin(accountId, id, changes, { base })),
    removeCheckin: (id, base) => run(store.removeCheckin(accountId, id, { base })),
    markUploaded: ids => run(store.markUploaded(accountId, ids)),
    clearMoods: () => run(store.clearMoods(accountId)),
    replaceUnreadable: options => run(store.replaceUnreadable(accountId, options)),
    resolveConflict,
    dismissConflict,
  };
}
