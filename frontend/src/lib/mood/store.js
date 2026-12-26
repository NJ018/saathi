// Mood check-ins kept on this device, in `saathi_moods:<account-id>` (docs/MOOD_INSIGHTS.md#device-storage-and-the-legacy-home-value).
//
// The stored value is `{ format, version, checkins, removed, legacyHome, ...anything a newer version adds }`.
// A save reads it again, changes one record and writes it back, so unknown fields, unknown top-level keys and
// records this version can't show are kept exactly as they were. A value that can't be read is never treated
// as an empty history: nothing is written until the user chooses what to do with it.
//
// Browser storage has no transactions, and two tabs writing at the same moment can still lose one change.
// `removed` keeps a marker for each deleted check-in, and `verifyWrites` lets a tab notice that a write of its
// own was lost and apply it again, or report a real clash as a conflict instead of choosing silently.
import { parseLocalDay } from "../dates.js";
import { isIntensity, isMood, isQuickMood } from "../moods.js";
import { assertWritable } from "../deviceData.js";

export const FORMAT = "saathi-moods";
export const FORMAT_VERSION = 1;
export const NOTE_CHARS = 600;
export const SOURCES = ["home", "mood-insights", "legacy-home"];
const QUICK_SOURCES = new Set(["home", "legacy-home"]);
const REMOVED_DAYS = 30;
const REMOVED_LIMIT = 1_000;
const WRITE_WATCH_MS = 10_000;

export const moodsKey = accountId => `saathi_moods:${accountId}`;
export const moodsBackupKey = accountId => `saathi_moods_backup:${accountId}`;
export const legacyKey = accountId => `saathi_daily_mood:${accountId}`;
export const legacyMarkerKey = accountId => `saathi_moods_legacy:${accountId}`;

const storageOf = storage => storage ?? globalThis.localStorage;
export const noteLength = note => [...note].length;
export const isQuickSource = source => QUICK_SOURCES.has(source);
// `storeId` names one history. A write this tab watches is applied again only into the history it was made in,
// never into one that replaced it (a cleared device or a new history).
const fresh = () => ({ format: FORMAT, version: FORMAT_VERSION, storeId: crypto.randomUUID(), checkins: [], removed: [] });

// A stored record as the app uses it, or null if this version can't show it. An unknown mood or source is
// still shown (as a mood this version doesn't know); a record missing what every check-in has is not.
export function readableCheckin(record) {
  if (!record || typeof record !== "object" || Array.isArray(record)) return null;
  const { id, mood, day, intensity = null, note = "", recordedAt = null, timeZone = null, source, createdAt, updatedAt, version = 1 } = record;
  if (typeof id !== "string" || !id || id.length > 64) return null;
  if (typeof mood !== "string" || !mood || mood.length > 32 || !parseLocalDay(day)) return null;
  if (intensity !== null && !isIntensity(intensity)) return null;
  if (typeof note !== "string" || typeof source !== "string" || !source || source.length > 32) return null;
  if (recordedAt !== null && (typeof recordedAt !== "string" || !Number.isFinite(Date.parse(recordedAt)))) return null;
  if (timeZone !== null && (typeof timeZone !== "string" || timeZone.length > 64)) return null;
  if (!Number.isFinite(createdAt) || !Number.isFinite(updatedAt) || !Number.isInteger(version) || version < 1) return null;
  return { id, mood, day, intensity, note, recordedAt, timeZone, source, createdAt, updatedAt, version, location: "device",
    uploadedAt: Number.isFinite(record.uploadedAt) ? record.uploadedAt : null };
}

// status: "ready" (missing or readable), "invalid" (not JSON), "unsupported" (JSON this version can't use,
// including a newer format), "unavailable" (the browser refused to read storage).
export function readMoods(accountId, storage) {
  const empty = { checkins: [], unsupported: [], value: null };
  let raw;
  try { raw = storageOf(storage).getItem(moodsKey(accountId)); } catch { return { status: "unavailable", ...empty }; }
  if (raw === null) return { status: "ready", missing: true, ...empty, value: fresh() };
  let value;
  try { value = JSON.parse(raw); } catch { return { status: "invalid", raw, ...empty }; }
  const shaped = value && typeof value === "object" && !Array.isArray(value) && value.format === FORMAT
    && Array.isArray(value.checkins) && (value.removed === undefined || Array.isArray(value.removed));
  if (!shaped || !Number.isInteger(value.version) || value.version > FORMAT_VERSION) {
    return { status: "unsupported", raw, newer: shaped && value.version > FORMAT_VERSION, ...empty };
  }
  const checkins = [];
  const unsupported = [];
  for (const record of value.checkins) {
    const checkin = readableCheckin(record);
    if (checkin) checkins.push(checkin); else unsupported.push(record);
  }
  return { status: "ready", missing: false, raw, value, checkins, unsupported };
}

function write(accountId, value, storage) {
  try {
    assertWritable(moodsKey(accountId), storageOf(storage));
    storageOf(storage).setItem(moodsKey(accountId), JSON.stringify(value));
    return true;
  } catch { return false; }
}

// Reads, lets `edit` change a copy, and writes it. `edit` returns `{ value, ... }` to write, `{ unchanged, ... }`
// to stop without writing, or `{ error, ... }`.
function change(accountId, edit, storage) {
  const store = readMoods(accountId, storage);
  if (store.status !== "ready") return { error: store.status };
  const value = { ...store.value, checkins: store.value.checkins.slice(), removed: (store.value.removed ?? []).slice() };
  if (typeof value.storeId !== "string") value.storeId = crypto.randomUUID();
  const result = edit(value);
  if (!result.value) return result;
  if (!write(accountId, result.value, storage)) return { error: "storage" };
  const { value: written, ...rest } = result;
  if (rest.writes) rest.writes = rest.writes.map(item => ({ ...item, storeId: written.storeId }));
  return rest;
}

const indexOf = (checkins, id) => checkins.findIndex(record => record && typeof record === "object" && record.id === id);
const wasRemoved = (value, id) => value.removed.some(marker => marker?.id === id);

function pruneRemoved(removed, now) {
  const since = now - REMOVED_DAYS * 86_400_000;
  return removed.filter(marker => Number.isFinite(marker?.at) && marker.at >= since).slice(-REMOVED_LIMIT);
}

// Home's quick check-in for a day: its `home` record, or failing that the day's imported legacy record.
export function quickCheckinFor(checkins, day) {
  const readable = checkins.map(record => record?.location ? record : readableCheckin(record)).filter(Boolean);
  return readable.find(item => item.day === day && item.source === "home")
    ?? readable.find(item => item.day === day && item.source === "legacy-home");
}

const moodAllowed = (mood, source) => isMood(mood) && (!isQuickSource(source) || isQuickMood(mood));

function checkFields({ mood, intensity, note }, source, { checkMood = true } = {}) {
  if (checkMood && !moodAllowed(mood, source)) return "mood";
  if (intensity !== null && !isIntensity(intensity)) return "intensity";
  if (typeof note !== "string") return "note";
  if (noteLength(note) > NOTE_CHARS) return "note-too-long";
  return null;
}

const sameContent = (record, fields) =>
  record.mood === fields.mood && (record.intensity ?? null) === fields.intensity && (record.note ?? "") === fields.note;

// Creates a check-in. The same ID with the same content again (a double click or a retry) returns it unchanged.
export function createCheckin(accountId, { id, mood, intensity = null, note = "", source, stamp, now = Date.now() }, storage) {
  if (!SOURCES.includes(source)) return { error: "source" };
  const problem = checkFields({ mood, intensity, note }, source);
  if (problem) return { error: problem };
  if (!stamp || !parseLocalDay(stamp.day)) return { error: "day" };
  return change(accountId, value => {
    const index = indexOf(value.checkins, id);
    if (index >= 0) {
      const current = readableCheckin(value.checkins[index]);
      return current && sameContent(current, { mood, intensity, note }) ? { unchanged: true, checkin: current } : { error: "exists", current };
    }
    if (wasRemoved(value, id)) return { error: "deleted" };
    if (isQuickSource(source)) {
      const taken = quickCheckinFor(value.checkins, stamp.day);
      if (taken) return { error: "home-taken", current: taken };
    }
    const record = { id, mood, intensity, note, recordedAt: stamp.recordedAt, day: stamp.day, timeZone: stamp.timeZone,
      source, createdAt: now, updatedAt: now, version: 1 };
    value.checkins.push(record);
    return { value, checkin: readableCheckin(record), writes: [{ kind: "put", record, base: null }] };
  }, storage);
}

// Changes a check-in's mood, intensity or note, never its ID, date, time or source. `base` is the version the
// change started from, so a change made elsewhere meanwhile is a conflict. `reselect` is for Home only: the
// mood was chosen again just now, so the check-in takes that moment's time.
export function updateCheckin(accountId, id, changes, { base, reselect = null, now = Date.now() } = {}, storage) {
  return change(accountId, value => {
    const index = indexOf(value.checkins, id);
    if (index < 0) return { error: wasRemoved(value, id) ? "deleted" : "missing" };
    const current = readableCheckin(value.checkins[index]);
    if (!current) return { error: "unsupported" };
    if (base !== current.version) return { error: "conflict", current };
    const fields = {
      mood: "mood" in changes ? changes.mood : current.mood,
      intensity: "intensity" in changes ? changes.intensity : current.intensity,
      note: "note" in changes ? changes.note : current.note,
    };
    // A mood this version doesn't know is kept as it is unless the user picks another.
    const problem = checkFields(fields, current.source, { checkMood: fields.mood !== current.mood });
    if (problem) return { error: problem };
    if (reselect && (!isQuickSource(current.source) || reselect.day !== current.day)) return { error: "reselect" };
    if (!reselect && sameContent(current, fields)) return { unchanged: true, checkin: current };
    const record = { ...value.checkins[index], ...fields, updatedAt: Math.max(now, current.updatedAt + 1), version: current.version + 1,
      ...(reselect ? { recordedAt: reselect.recordedAt, timeZone: reselect.timeZone } : {}) };
    value.checkins[index] = record;
    return { value, checkin: readableCheckin(record), writes: [{ kind: "put", record, base: current.version }] };
  }, storage);
}

export function removeCheckin(accountId, id, { base, now = Date.now() } = {}, storage) {
  return change(accountId, value => {
    const index = indexOf(value.checkins, id);
    if (index < 0) return wasRemoved(value, id) ? { unchanged: true, removed: true } : { error: "missing" };
    const current = readableCheckin(value.checkins[index]);
    if (current && base !== undefined && base !== null && current.version !== base) return { error: "conflict", current };
    value.checkins.splice(index, 1);
    const version = current?.version ?? 1;
    value.removed = pruneRemoved([...value.removed, { id, version, at: now }], now);
    return { value, removed: current, writes: [{ kind: "remove", id, version }] };
  }, storage);
}

// Home's quick check-in for `stamp.day`: created, or given the new mood and the moment it was chosen.
export function setQuickMood(accountId, mood, { stamp, id, now = Date.now() }, storage) {
  if (!isQuickMood(mood)) return { error: "mood" };
  return change(accountId, value => {
    const current = quickCheckinFor(value.checkins, stamp.day);
    if (!current) {
      if (indexOf(value.checkins, id) >= 0 || wasRemoved(value, id)) return { error: "exists" };
      const record = { id, mood, intensity: null, note: "", recordedAt: stamp.recordedAt, day: stamp.day, timeZone: stamp.timeZone,
        source: "home", createdAt: now, updatedAt: now, version: 1 };
      value.checkins.push(record);
      return { value, checkin: readableCheckin(record), writes: [{ kind: "put", record, base: null }] };
    }
    if (current.mood === mood) return { unchanged: true, checkin: current };
    const index = indexOf(value.checkins, current.id);
    const record = { ...value.checkins[index], mood, recordedAt: stamp.recordedAt, timeZone: stamp.timeZone,
      updatedAt: Math.max(now, current.updatedAt + 1), version: current.version + 1 };
    value.checkins[index] = record;
    return { value, checkin: readableCheckin(record), writes: [{ kind: "put", record, base: current.version }] };
  }, storage);
}

// Deletes Home's quick check-in for `day` and nothing else from that day.
export function clearQuickMood(accountId, day, { now = Date.now() } = {}, storage) {
  const store = readMoods(accountId, storage);
  if (store.status !== "ready") return { error: store.status };
  const current = quickCheckinFor(store.checkins, day);
  return current ? removeCheckin(accountId, current.id, { base: current.version, now }, storage) : { unchanged: true };
}

// Deletes every check-in kept on this device, after the user confirmed it. The legacy import stays done.
export function clearMoods(accountId, { now = Date.now() } = {}, storage) {
  return change(accountId, value => {
    const ids = value.checkins.map(record => record?.id).filter(id => typeof id === "string");
    const versions = new Map(value.checkins.map(record => [record?.id, record?.version]));
    const removed = ids.map(id => ({ id, version: Number.isInteger(versions.get(id)) ? versions.get(id) : 1, at: now }));
    return { value: { ...value, checkins: [], removed: pruneRemoved([...value.removed, ...removed], now) }, cleared: ids.length,
      writes: removed.map(({ id, version }) => ({ kind: "remove", id, version })) };
  }, storage);
}

// Marks device check-ins as saved to the cloud mood history, so an unchanged copy is shown once.
export function markUploaded(accountId, ids, now = Date.now(), storage) {
  const wanted = new Set(ids);
  return change(accountId, value => ({
    value: { ...value, checkins: value.checkins.map(record => wanted.has(record?.id) ? { ...record, uploadedAt: now } : record) },
  }), storage);
}

// Adds check-ins copied from the cloud. IDs already here, or deleted here, are left alone, and so is a Home
// check-in for a day that already has one here, so a day never has two (`homeTaken` counts those).
export function addCheckins(accountId, records, storage) {
  return change(accountId, value => {
    const present = new Set(value.checkins.map(record => record?.id));
    const fresh = records.filter(record => !present.has(record.id) && !wasRemoved(value, record.id));
    const homeDays = new Set(value.checkins.map(record => readableCheckin(record))
      .filter(item => item && isQuickSource(item.source)).map(item => item.day));
    const added = [];
    let homeTaken = 0;
    for (const record of fresh) {
      if (isQuickSource(record.source) && homeDays.has(record.day)) { homeTaken += 1; continue; }
      if (isQuickSource(record.source)) homeDays.add(record.day);
      added.push(record);
    }
    return added.length ? { value: { ...value, checkins: [...value.checkins, ...added] }, added: added.length, homeTaken }
      : { unchanged: true, added: 0, homeTaken };
  }, storage);
}

export function readBackupCopy(accountId, storage) {
  try { return storageOf(storage).getItem(moodsBackupKey(accountId)); } catch { return null; }
}

export function removeBackupCopy(accountId, storage) {
  try { storageOf(storage).removeItem(moodsBackupKey(accountId)); return true; } catch { return false; }
}

// A file of check-ins for the user to keep, in the same shape as the cloud history's export.
export function backupJson(checkins, now = new Date()) {
  return JSON.stringify({ format: FORMAT, version: FORMAT_VERSION, exportedAt: now.toISOString(), checkins: checkins.map(item => ({
    id: item.location === "cloud" ? item.clientId : item.id, mood: item.mood, intensity: item.intensity, note: item.note ?? "",
    day: item.day, recordedAt: item.recordedAt, timeZone: item.timeZone, source: item.source, createdAt: item.createdAt,
    updatedAt: item.updatedAt, storage: item.location })) }, null, 2);
}

// Starts a new history in place of one that can't be read, after a copy of the old value is kept.
export function replaceUnreadable(accountId, { keepCopy = true } = {}, storage) {
  const store = readMoods(accountId, storage);
  if (store.status !== "invalid" && store.status !== "unsupported") return { error: store.status };
  if (keepCopy) {
    try { assertWritable(moodsBackupKey(accountId), storageOf(storage)); storageOf(storage).setItem(moodsBackupKey(accountId), store.raw); }
    catch { return { error: "backup" }; }
  }
  return write(accountId, fresh(), storage) ? { ok: true } : { error: "storage" };
}

function readLegacyMarker(accountId, storage) {
  try { return JSON.parse(storageOf(storage).getItem(legacyMarkerKey(accountId)) ?? "null"); } catch { return null; }
}

// Brings Home's old one-value check-in into the history, once. The old key is only ever read. The record gets
// a fixed ID, so two tabs importing at once add it once, and it takes no invented time or zone. The import is
// remembered twice, in the store and in its own key, so deleting the record, clearing the history or starting
// a new one never brings it back.
export function importLegacy(accountId, { now = Date.now() } = {}, storage) {
  if (readLegacyMarker(accountId, storage)?.imported) return { skipped: "done" };
  const store = readMoods(accountId, storage);
  if (store.status !== "ready") return { skipped: store.status };
  const markDone = marker => {
    try {
      assertWritable(legacyMarkerKey(accountId), storageOf(storage));
      storageOf(storage).setItem(legacyMarkerKey(accountId), JSON.stringify({ imported: true, ...marker }));
    } catch { /* the store still says so */ }
  };
  if (store.value.legacyHome) { markDone(store.value.legacyHome); return { skipped: "done" }; }
  let legacy;
  try { legacy = JSON.parse(storageOf(storage).getItem(legacyKey(accountId)) ?? "null"); } catch { return { skipped: "unsupported" }; }
  if (legacy === null) return { skipped: "none" };
  if (!legacy || typeof legacy !== "object" || !parseLocalDay(legacy.day) || !isQuickMood(legacy.mood)) return { skipped: "unsupported" };
  const { day, mood } = legacy;
  const id = `legacy-home:${day}`;
  const result = change(accountId, value => {
    if (value.legacyHome) return { unchanged: true };
    const marker = { day, mood, importedAt: now };
    let record = null;
    if (indexOf(value.checkins, id) < 0 && !wasRemoved(value, id) && !quickCheckinFor(value.checkins, day)) {
      record = { id, mood, intensity: null, note: "", recordedAt: null, day, timeZone: null, source: "legacy-home",
        createdAt: now, updatedAt: now, version: 1 };
      value.checkins.push(record);
    }
    return { value: { ...value, legacyHome: marker }, checkin: record && readableCheckin(record),
      writes: record ? [{ kind: "put", record, base: null }] : [], marker };
  }, storage);
  if (result.error) return { skipped: result.error };
  if (result.marker) markDone(result.marker);
  return result;
}

const content = record => JSON.stringify([record.mood, record.intensity ?? null, record.note ?? "", record.recordedAt ?? null]);

// After another tab wrote, checks this tab's recent writes against what is stored. A write that was simply
// lost (the record is as it was before it) is applied again. A clash (another tab changed or deleted the same
// check-in) is returned as a conflict so the user can choose; nothing is overwritten silently.
export function verifyWrites(accountId, writes, { now = Date.now() } = {}, storage) {
  const store = readMoods(accountId, storage);
  const recent = writes.filter(item => now - item.at <= WRITE_WATCH_MS && store.value && item.storeId === store.value.storeId);
  if (store.status !== "ready" || !recent.length) return { writes: recent, conflicts: [], reapplied: 0 };
  const conflicts = [];
  const lost = [];
  const keep = [];
  for (const item of recent) {
    const id = item.kind === "put" ? item.record.id : item.id;
    const index = indexOf(store.value.checkins, id);
    const stored = index >= 0 ? store.value.checkins[index] : null;
    const deleted = wasRemoved(store.value, id);
    if (item.kind === "put") {
      if (stored && stored.version > item.record.version) continue;
      if (stored && stored.version === item.record.version) {
        if (content(stored) !== content(item.record)) conflicts.push({ kind: "changed", mine: item.record, theirs: readableCheckin(stored) });
        continue;
      }
      if (stored && stored.version === item.base) { lost.push(item); keep.push(item); continue; }
      if (!stored && !deleted && item.base === null) { lost.push(item); keep.push(item); continue; }
      conflicts.push({ kind: deleted ? "deleted" : "changed", mine: item.record, theirs: stored && readableCheckin(stored) });
    } else if (item.kind === "remove") {
      if (!stored) continue;
      if (stored.version === item.version) { lost.push(item); keep.push(item); continue; }
      conflicts.push({ kind: "kept", mine: null, theirs: readableCheckin(stored) });
    }
  }
  if (!lost.length) return { writes: keep, conflicts, reapplied: 0 };
  const result = change(accountId, value => {
    for (const item of lost) {
      const id = item.kind === "put" ? item.record.id : item.id;
      const index = indexOf(value.checkins, id);
      if (item.kind === "put") {
        if (index >= 0) value.checkins[index] = item.record; else value.checkins.push(item.record);
      } else if (index >= 0) {
        value.checkins.splice(index, 1);
        value.removed = pruneRemoved([...value.removed, { id, version: item.version, at: now }], now);
      }
    }
    return { value };
  }, storage);
  return { writes: keep, conflicts, reapplied: result.error ? 0 : lost.length, error: result.error };
}
