// The personal scrapbook, kept on this device in `saathi_scrapbook:<account-id>` (docs/MEMORY_LANE.md#personal-scrapbook).
//
// The stored value is `{ format, version, storeId, records, removed, ...anything a newer version adds }`, built the
// way the mood store is (../mood/store.js). A save reads it again, changes one record and writes it back, so
// unknown fields, unknown top-level keys and records this version can't show are kept exactly as they were. A
// value that can't be read is never treated as empty: nothing is written until the user chooses what to do.
// Nothing here creates a saved detail or sends anything anywhere.
//
// Browser storage has no transactions. `removed` keeps a marker for each deleted record, and `verifyWrites` lets a
// tab apply a lost write of its own again, or report a real clash as a conflict instead of choosing silently.
import { contentOf, fieldProblem, findMoment, readableRecord, tidy, TYPES, withDefaults } from "./records.js";
import { assertWritable } from "../deviceData.js";

export const FORMAT = "saathi-scrapbook";
export const FORMAT_VERSION = 1;
export const RECORD_LIMIT = 1_000;
const REMOVED_DAYS = 30;
const REMOVED_LIMIT = 1_000;
const WRITE_WATCH_MS = 10_000;

export const scrapbookKey = accountId => `saathi_scrapbook:${accountId}`;
export const scrapbookBackupKey = accountId => `saathi_scrapbook_backup:${accountId}`;

const storageOf = storage => storage ?? globalThis.localStorage;
const fresh = () => ({ format: FORMAT, version: FORMAT_VERSION, storeId: crypto.randomUUID(), records: [], removed: [] });
const isFull = issue => issue?.name === "QuotaExceededError" || issue?.code === 22 || /quota/i.test(issue?.message ?? "");

// status: "ready" (missing or readable), "invalid" (not JSON), "unsupported" (JSON this version can't use,
// including a newer format), "unavailable" (the browser refused to read storage).
export function readScrapbook(accountId, storage) {
  const empty = { records: [], unsupported: [], value: null };
  let raw;
  try { raw = storageOf(storage).getItem(scrapbookKey(accountId)); } catch { return { status: "unavailable", ...empty }; }
  if (raw === null) return { status: "ready", missing: true, ...empty, value: fresh() };
  let value;
  try { value = JSON.parse(raw); } catch { return { status: "invalid", raw, ...empty }; }
  const shaped = value && typeof value === "object" && !Array.isArray(value) && value.format === FORMAT
    && Array.isArray(value.records) && (value.removed === undefined || Array.isArray(value.removed));
  if (!shaped || !Number.isInteger(value.version) || value.version > FORMAT_VERSION) {
    return { status: "unsupported", raw, newer: shaped && value.version > FORMAT_VERSION, ...empty };
  }
  const records = [];
  const unsupported = [];
  for (const record of value.records) {
    const readable = readableRecord(record);
    if (readable) records.push(readable); else unsupported.push(record);
  }
  return { status: "ready", missing: false, raw, value, records, unsupported };
}

function write(accountId, value, storage) {
  try {
    assertWritable(scrapbookKey(accountId), storageOf(storage));
    storageOf(storage).setItem(scrapbookKey(accountId), JSON.stringify(value));
    return null;
  }
  catch (issue) { return isFull(issue) ? "full" : "storage"; }
}

// Reads, lets `edit` change a copy, and writes it. `edit` returns `{ value, ... }` to write, `{ unchanged, ... }`
// to stop without writing, or `{ error, ... }`.
function change(accountId, edit, storage) {
  const store = readScrapbook(accountId, storage);
  if (store.status !== "ready") return { error: store.status };
  const value = { ...store.value, records: store.value.records.slice(), removed: (store.value.removed ?? []).slice() };
  if (typeof value.storeId !== "string") value.storeId = crypto.randomUUID();
  const result = edit(value);
  if (!result.value) return result;
  const failure = write(accountId, result.value, storage);
  if (failure) return { error: failure };
  const { value: written, ...rest } = result;
  if (rest.writes) rest.writes = rest.writes.map(item => ({ ...item, storeId: written.storeId }));
  return rest;
}

const indexOf = (records, id) => records.findIndex(record => record && typeof record === "object" && record.id === id);
const wasRemoved = (value, id) => value.removed.some(marker => marker?.id === id);

function pruneRemoved(removed, now) {
  const since = now - REMOVED_DAYS * 86_400_000;
  return removed.filter(marker => Number.isFinite(marker?.at) && marker.at >= since).slice(-REMOVED_LIMIT);
}

// Creates a record. The same ID with the same content again (a double click, a retry, or a goal's achievement
// offered twice) returns it unchanged. A moment already kept from the same message and text is returned as
// `duplicate`, so it can be opened instead.
export function createRecord(accountId, { id, type, ...fields }, { now = Date.now() } = {}, storage) {
  if (!TYPES.includes(type)) return { error: "type" };
  const tidied = tidy(type, fields);
  const problem = fieldProblem(type, tidied);
  if (problem) return { error: problem };
  return change(accountId, value => {
    const index = indexOf(value.records, id);
    const record = { id, type, ...withDefaults(type, tidied), createdAt: now, updatedAt: now, version: 1 };
    if (index >= 0) {
      const current = readableRecord(value.records[index]);
      return current && contentOf(current) === contentOf(record) ? { unchanged: true, record: current } : { error: "exists", current };
    }
    if (wasRemoved(value, id)) return { error: "deleted" };
    if (type === "moment") {
      const kept = findMoment(value.records.map(readableRecord).filter(Boolean), tidied);
      if (kept) return { error: "duplicate", current: kept };
    }
    if (value.records.length >= RECORD_LIMIT) return { error: "limit" };
    value.records.push(record);
    return { value, record: readableRecord(record), writes: [{ kind: "put", record, base: null }] };
  }, storage);
}

// Changes a record's fields, never its ID or type. `base` is the version the change started from, so a change
// made elsewhere meanwhile is a conflict.
export function updateRecord(accountId, id, changes, { base, now = Date.now() } = {}, storage) {
  return change(accountId, value => {
    const index = indexOf(value.records, id);
    if (index < 0) return { error: wasRemoved(value, id) ? "deleted" : "missing" };
    const current = readableRecord(value.records[index]);
    if (!current) return { error: "unsupported" };
    if (base !== current.version) return { error: "conflict", current };
    const fields = tidy(current.type, changes);
    const problem = fieldProblem(current.type, fields, current);
    if (problem) return { error: problem };
    const record = { ...value.records[index], ...fields };
    if (contentOf(record) === contentOf(current)) return { unchanged: true, record: current };
    record.updatedAt = Math.max(now, current.updatedAt + 1);
    record.version = current.version + 1;
    value.records[index] = record;
    return { value, record: readableRecord(record), writes: [{ kind: "put", record, base: current.version }] };
  }, storage);
}

export function removeRecord(accountId, id, { base, now = Date.now() } = {}, storage) {
  return change(accountId, value => {
    const index = indexOf(value.records, id);
    if (index < 0) return wasRemoved(value, id) ? { unchanged: true, removed: null } : { error: "missing" };
    const current = readableRecord(value.records[index]);
    if (current && base !== undefined && base !== null && current.version !== base) return { error: "conflict", current };
    value.records.splice(index, 1);
    const version = current?.version ?? 1;
    value.removed = pruneRemoved([...value.removed, { id, version, at: now }], now);
    return { value, removed: current, writes: [{ kind: "remove", id, version }] };
  }, storage);
}

// Deletes the given records, or every record when `ids` is null, after the user confirmed it. Records this
// version can't show are deleted only when everything is.
export function removeRecords(accountId, ids, { now = Date.now() } = {}, storage) {
  const wanted = ids && new Set(ids);
  return change(accountId, value => {
    const going = value.records.filter(record => typeof record?.id === "string" && (!wanted || wanted.has(record.id)));
    if (!going.length && wanted) return { unchanged: true, removed: 0 };
    const markers = going.map(record => ({ id: record.id, version: Number.isInteger(record.version) ? record.version : 1, at: now }));
    const kept = wanted ? value.records.filter(record => !going.includes(record)) : [];
    return { value: { ...value, records: kept, removed: pruneRemoved([...value.removed, ...markers], now) }, removed: going.length,
      writes: markers.map(({ id, version }) => ({ kind: "remove", id, version })) };
  }, storage);
}

// Brings records from a backup in, after the user confirmed the plan from ./backup.js. `add` are new here;
// `replace` take the place of the record with the same ID. A record deleted here comes back under a new ID, so
// a deleted ID is never reused. Unknown fields and types in the file are kept as they are.
export function restoreRecords(accountId, { add = [], replace = [] }, { now = Date.now() } = {}, storage) {
  return change(accountId, value => {
    let added = 0;
    let replaced = 0;
    const writes = [];
    for (const record of add) {
      if (value.records.length >= RECORD_LIMIT) return { error: "limit" };
      const id = wasRemoved(value, record.id) || indexOf(value.records, record.id) >= 0 ? crypto.randomUUID() : record.id;
      const stored = { ...record, id, version: Number.isInteger(record.version) && record.version >= 1 ? record.version : 1 };
      value.records.push(stored);
      writes.push({ kind: "put", record: stored, base: null });
      added += 1;
    }
    for (const record of replace) {
      const index = indexOf(value.records, record.id);
      if (index < 0) continue;
      const current = value.records[index];
      const stored = { ...record, createdAt: current.createdAt ?? record.createdAt, updatedAt: Math.max(now, (current.updatedAt ?? 0) + 1),
        version: (Number.isInteger(current.version) ? current.version : 1) + 1 };
      value.records[index] = stored;
      writes.push({ kind: "put", record: stored, base: current.version ?? null });
      replaced += 1;
    }
    return added || replaced ? { value, added, replaced, writes } : { unchanged: true, added, replaced };
  }, storage);
}

export function readBackupCopy(accountId, storage) {
  try { return storageOf(storage).getItem(scrapbookBackupKey(accountId)); } catch { return null; }
}

export function removeBackupCopy(accountId, storage) {
  try { storageOf(storage).removeItem(scrapbookBackupKey(accountId)); return true; } catch { return false; }
}

// Starts a new scrapbook in place of one that can't be read, after a copy of the old value is kept.
export function replaceUnreadable(accountId, { keepCopy = true } = {}, storage) {
  const store = readScrapbook(accountId, storage);
  if (store.status !== "invalid" && store.status !== "unsupported") return { error: store.status };
  if (keepCopy) {
    try { assertWritable(scrapbookBackupKey(accountId), storageOf(storage)); storageOf(storage).setItem(scrapbookBackupKey(accountId), store.raw); }
    catch { return { error: "backup" }; }
  }
  const failure = write(accountId, fresh(), storage);
  return failure ? { error: failure } : { ok: true };
}

// After another tab wrote, checks this tab's recent writes against what is stored. A write that was simply lost
// (the record is as it was before it) is applied again. A clash (another tab changed or deleted the same record)
// is returned as a conflict for the user to settle; nothing is overwritten silently.
export function verifyWrites(accountId, writes, { now = Date.now() } = {}, storage) {
  const store = readScrapbook(accountId, storage);
  const recent = writes.filter(item => now - item.at <= WRITE_WATCH_MS && store.value && item.storeId === store.value.storeId);
  if (store.status !== "ready" || !recent.length) return { writes: recent, conflicts: [], reapplied: 0 };
  const conflicts = [];
  const lost = [];
  const keep = [];
  for (const item of recent) {
    const id = item.kind === "put" ? item.record.id : item.id;
    const index = indexOf(store.value.records, id);
    const stored = index >= 0 ? store.value.records[index] : null;
    const deleted = wasRemoved(store.value, id);
    if (item.kind === "put") {
      if (stored && stored.version > item.record.version) continue;
      if (stored && stored.version === item.record.version) {
        if (contentOf(stored) !== contentOf(item.record)) conflicts.push({ kind: "changed", mine: item.record, theirs: readableRecord(stored) });
        continue;
      }
      if (stored && stored.version === item.base) { lost.push(item); keep.push(item); continue; }
      if (!stored && !deleted && item.base === null) { lost.push(item); keep.push(item); continue; }
      conflicts.push({ kind: deleted ? "deleted" : "changed", mine: item.record, theirs: stored && readableRecord(stored) });
    } else if (item.kind === "remove") {
      if (!stored) continue;
      if (stored.version === item.version) { lost.push(item); keep.push(item); continue; }
      conflicts.push({ kind: "kept", mine: null, theirs: readableRecord(stored) });
    }
  }
  if (!lost.length) return { writes: keep, conflicts, reapplied: 0 };
  const result = change(accountId, value => {
    for (const item of lost) {
      const id = item.kind === "put" ? item.record.id : item.id;
      const index = indexOf(value.records, id);
      if (item.kind === "put") {
        if (index >= 0) value.records[index] = item.record; else value.records.push(item.record);
      } else if (index >= 0) {
        value.records.splice(index, 1);
        value.removed = pruneRemoved([...value.removed, { id, version: item.version, at: now }], now);
      }
    }
    return { value };
  }, storage);
  return { writes: keep, conflicts, reapplied: result.error ? 0 : lost.length, error: result.error };
}
