// The scrapbook on this device for one account, as useMoods does for check-ins (../mood/useMoods.js).
//
// Every change goes through ./store.js and is shown as saved only after the write succeeded. Other tabs' changes
// arrive through the `storage` event. After another tab writes, this tab checks its own writes from the last few
// seconds: one that was simply lost is applied again, and a real clash is kept as a conflict for the user.
// The registry lives only in this tab's memory, per account, and is dropped when no screen uses it.
import { useEffect, useState } from "react";
import { localDay } from "../dates.js";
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
      if (event.key !== null && event.key !== store.scrapbookKey(accountId)) return;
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

export default function useScrapbook(accountId) {
  const [state, setState] = useState(() => store.readScrapbook(accountId));
  const [conflicts, setConflicts] = useState(() => tabs.get(accountId)?.conflicts ?? []);

  useEffect(() => {
    const refresh = () => {
      setState(store.readScrapbook(accountId));
      setConflicts(tabs.get(accountId)?.conflicts ?? []);
    };
    const unsubscribe = subscribe(accountId, refresh);
    verify(accountId);
    notify(accountId);
    return unsubscribe;
  }, [accountId]);

  function run(result) {
    track(accountId, result.writes);
    notify(accountId);
    return result;
  }

  function dismissConflict(conflict) {
    const tab = tabFor(accountId);
    tab.conflicts = tab.conflicts.filter(item => conflictKey(item) !== conflictKey(conflict));
    notify(accountId);
  }

  // "mine" keeps what this tab saved; "theirs" keeps what is stored now. A record deleted elsewhere comes back
  // under a new ID, so a deleted ID is never reused.
  function resolveConflict(conflict, choice) {
    let result = { ok: true };
    const { mine, theirs } = conflict;
    if (choice === "mine" && conflict.kind === "kept") result = run(store.removeRecord(accountId, theirs.id, { base: theirs.version }));
    else if (choice === "mine" && theirs) result = run(store.updateRecord(accountId, mine.id, mine, { base: theirs.version }));
    else if (choice === "mine") {
      const { id, createdAt, updatedAt, version, ...fields } = mine;
      result = run(store.createRecord(accountId, { ...fields, id: crypto.randomUUID() }));
    }
    if (!result.error) dismissConflict(conflict);
    return result;
  }

  return {
    ...state,
    conflicts,
    createRecord: record => run(store.createRecord(accountId, record)),
    updateRecord: (id, changes, base) => run(store.updateRecord(accountId, id, changes, { base })),
    removeRecord: (id, base) => run(store.removeRecord(accountId, id, { base })),
    removeRecords: ids => run(store.removeRecords(accountId, ids)),
    restoreRecords: plan => run(store.restoreRecords(accountId, plan)),
    replaceUnreadable: options => run(store.replaceUnreadable(accountId, options)),
    resolveConflict,
    dismissConflict,
  };
}

// Today's date on this device, checked every minute so "In 3 days" moves on at midnight.
export function useToday() {
  const [today, setToday] = useState(() => localDay(new Date()));
  useEffect(() => {
    const timer = setInterval(() => setToday(localDay(new Date())), 60_000);
    return () => clearInterval(timer);
  }, []);
  return today;
}
