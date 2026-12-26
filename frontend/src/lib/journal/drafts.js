// Unfinished writing kept on this device only, in `saathi_diary_drafts:<account-id>`, until it is saved,
// discarded or cleared. Each open editor has its own draft ID, so two tabs editing the same entry keep
// two drafts instead of overwriting each other's.
import { parseLocalDay } from "../dates.js";
import { loadPreferences, preferencesKeyFor } from "../state.js";
import { assertWritable } from "../deviceData.js";

export const draftsKey = accountId => `saathi_diary_drafts:${accountId}`;
export const DRAFT_LIMIT = 20;

const storageOf = storage => storage ?? globalThis.localStorage;

function validDraft(draft) {
  const fields = draft?.fields;
  return typeof draft?.id === "string" && (draft.entryId === null || typeof draft.entryId === "string")
    && ["device", "cloud"].includes(draft.location) && Number.isFinite(draft.savedAt)
    && typeof fields?.title === "string" && typeof fields.body === "string" && typeof fields.mood === "string"
    && Array.isArray(fields.tags) && (fields.day === "" || Boolean(parseLocalDay(fields.day)))
    && (draft.state === undefined || ["failed", "conflict"].includes(draft.state));
}

// `ok` is false when the stored drafts can't be read; then nothing is written over them.
function readStoredDrafts(accountId, storage) {
  let raw;
  try { raw = storageOf(storage).getItem(draftsKey(accountId)); } catch { return { ok: false, drafts: [] }; }
  if (raw === null) return { ok: true, drafts: [] };
  try {
    const drafts = JSON.parse(raw);
    return Array.isArray(drafts) ? { ok: true, drafts } : { ok: false, drafts: [] };
  } catch { return { ok: false, drafts: [] }; }
}

export function readDrafts(accountId, storage) {
  return readStoredDrafts(accountId, storage).drafts.filter(validDraft).sort((a, b) => b.savedAt - a.savedAt);
}

function writeDrafts(accountId, drafts, storage) {
  try {
    assertWritable(draftsKey(accountId), storageOf(storage));
    if (drafts.length) storageOf(storage).setItem(draftsKey(accountId), JSON.stringify(drafts));
    else storageOf(storage).removeItem(draftsKey(accountId));
    return true;
  } catch { return false; }
}

// Drafts are off when the stored preference says so, even if a tab opened earlier still has them on.
export const draftsAllowed = (accountId, storage) =>
  loadPreferences(storageOf(storage), preferencesKeyFor(accountId)).diaryDrafts;

// Returns "kept", "off" (drafts are turned off), "full" (the limit is reached and this draft is new) or
// "failed".
export function keepDraft(accountId, draft, storage) {
  if (!draftsAllowed(accountId, storage)) return "off";
  const stored = readStoredDrafts(accountId, storage);
  if (!stored.ok) return "failed";
  const others = stored.drafts.filter(item => item?.id !== draft.id);
  if (others.length === stored.drafts.length && others.length >= DRAFT_LIMIT) return "full";
  return writeDrafts(accountId, [...others, draft], storage) ? "kept" : "failed";
}

export function dropDrafts(accountId, match, storage) {
  const stored = readStoredDrafts(accountId, storage);
  if (!stored.ok) return false;
  const kept = stored.drafts.filter(draft => !match(draft));
  return kept.length === stored.drafts.length || writeDrafts(accountId, kept, storage);
}

export const dropDraft = (accountId, id, storage) => dropDrafts(accountId, draft => draft?.id === id, storage);
export const dropDraftsFor = (accountId, entryId, storage) => dropDrafts(accountId, draft => draft?.entryId === entryId, storage);

export function clearDrafts(accountId, storage) {
  try { storageOf(storage).removeItem(draftsKey(accountId)); return true; } catch { return false; }
}
