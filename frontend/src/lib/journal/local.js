// The journal kept on this device, in `saathi_diary:<account-id>`.
//
// Every stored record is kept as it was. Only the fields being changed are written, so unknown fields,
// moods and tags, and records this version can't show, survive every save. A value that can't be read is
// never treated as an empty journal: nothing is written until the user chooses what to do with it.
//
// Browser storage has no transactions. Each change reads the stored list again just before writing it,
// so tabs don't undo each other's different entries, and an entry changed in another tab since it was
// opened is reported as a conflict instead of being overwritten. Two tabs writing at the very same moment
// can still lose one change; the `storage` event then shows each tab what is stored.
import { readableEntry } from "./entries.js";
import { assertWritable } from "../deviceData.js";

export const journalKey = accountId => `saathi_diary:${accountId}`;
export const backupKey = accountId => `saathi_diary_backup:${accountId}`;

const storageOf = storage => storage ?? globalThis.localStorage;

// status: "ready" (missing or a list), "invalid" (not JSON), "unsupported" (JSON but not a list),
// "unavailable" (the browser refused to read storage).
export function readJournal(accountId, storage) {
  let raw;
  try { raw = storageOf(storage).getItem(journalKey(accountId)); }
  catch { return { status: "unavailable", entries: [], unsupported: [], records: [] }; }
  if (raw === null) return { status: "ready", missing: true, entries: [], unsupported: [], records: [] };
  let records;
  try { records = JSON.parse(raw); } catch { return { status: "invalid", raw, entries: [], unsupported: [], records: [] }; }
  if (!Array.isArray(records)) return { status: "unsupported", raw, entries: [], unsupported: [], records: [] };
  const entries = [];
  const unsupported = [];
  for (const record of records) {
    const entry = readableEntry(record);
    if (entry) entries.push(entry); else unsupported.push(record);
  }
  return { status: "ready", missing: false, raw, entries, unsupported, records };
}

function write(accountId, records, storage) {
  try {
    assertWritable(journalKey(accountId), storageOf(storage));
    storageOf(storage).setItem(journalKey(accountId), JSON.stringify(records));
    return true;
  } catch { return false; }
}

// Reads, applies `edit` to a copy of the stored records and writes the result. `edit` returns
// `{ records, entry }` or a reason it stopped (`conflict`, `missing`).
function change(accountId, edit, storage) {
  const journal = readJournal(accountId, storage);
  if (journal.status !== "ready") return { error: journal.status };
  const result = edit(journal.records.slice());
  if (!result.records) return result;
  if (!write(accountId, result.records, storage)) return { error: "storage" };
  return result;
}

const indexOf = (records, id) => records.findIndex(record => readableEntry(record)?.id === id);

// Creates the entry, or updates it if this editor saved it before. `base` is the `updatedAt` the editor
// started from (null for a new entry), so a change made elsewhere in the meantime is a conflict.
export function saveLocalEntry(accountId, { id, fields, base = null, now = Date.now() }, storage) {
  return change(accountId, records => {
    const index = indexOf(records, id);
    if (index < 0) {
      if (base !== null) return { missing: true };
      const record = { id, ...fields, createdAt: now, updatedAt: now };
      return { records: [...records, record], entry: readableEntry(record) };
    }
    const current = readableEntry(records[index]);
    if (current.updatedAt !== base) return { conflict: current };
    const record = { ...records[index], ...fields, updatedAt: Math.max(now, current.updatedAt + 1) };
    records[index] = record;
    return { records, entry: readableEntry(record) };
  }, storage);
}

export function removeLocalEntry(accountId, id, { base } = {}, storage) {
  return change(accountId, records => {
    const index = indexOf(records, id);
    if (index < 0) return { missing: true };
    const current = readableEntry(records[index]);
    if (base !== undefined && base !== null && current.updatedAt !== base) return { conflict: current };
    records.splice(index, 1);
    return { records, entry: current };
  }, storage);
}

// Adds entries from a backup or a cloud download. IDs already here are left alone.
export function addLocalEntries(accountId, entries, storage) {
  return change(accountId, records => {
    const present = new Set(records.map(record => readableEntry(record)?.id).filter(Boolean));
    const added = entries.filter(entry => !present.has(entry.id));
    return { records: [...records, ...added], entry: null, added: added.length };
  }, storage);
}

export function markUploaded(accountId, ids, now = Date.now(), storage) {
  const wanted = new Set(ids);
  return change(accountId, records => ({
    records: records.map(record => wanted.has(readableEntry(record)?.id) ? { ...record, uploadedAt: now } : record),
  }), storage);
}

// Removes every record kept on this device, after the user has confirmed it.
export function clearLocalJournal(accountId, storage) {
  try { storageOf(storage).removeItem(journalKey(accountId)); return true; } catch { return false; }
}

// The copy of unreadable data kept by `replaceUnreadable`, if there is one.
export function readBackupCopy(accountId, storage) {
  try { return storageOf(storage).getItem(backupKey(accountId)); } catch { return null; }
}

export function removeBackupCopy(accountId, storage) {
  try { storageOf(storage).removeItem(backupKey(accountId)); return true; } catch { return false; }
}

// Starts a new journal in place of one that can't be read. A copy of the old value goes to the backup key
// first unless the user, told it couldn't be kept, chose to replace it anyway.
export function replaceUnreadable(accountId, { keepCopy = true } = {}, storage) {
  const journal = readJournal(accountId, storage);
  if (journal.status !== "invalid" && journal.status !== "unsupported") return { error: journal.status };
  if (keepCopy) {
    try { assertWritable(backupKey(accountId), storageOf(storage)); storageOf(storage).setItem(backupKey(accountId), journal.raw); }
    catch { return { error: "backup" }; }
  }
  return write(accountId, [], storage) ? { ok: true } : { error: "storage" };
}
