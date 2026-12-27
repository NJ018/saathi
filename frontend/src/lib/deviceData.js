// Removing this account's data from this browser (S20; docs/SETTINGS_PRIVACY.md#removing-data-from-this-browser-s20).
// Only this account's keys are removed, never the whole of localStorage, and a marker with the time is left
// behind. A tab that was already open for the account when its data was removed can't write it back: every
// writer checks the marker against the time this tab began using the account, and that tab reloads as soon
// as it notices. A tab that signs in afresh afterwards starts after the marker and saves as usual.

// Every key JoySide AI keeps for an account, as `<prefix>:<account id>` (docs/SETTINGS_PRIVACY.md#browser-storage).
export const ACCOUNT_KEYS = ["saathi_preferences", "saathi_chats", "saathi_chats_deleted", "saathi_diary", "saathi_diary_drafts",
  "saathi_diary_backup", "saathi_moods", "saathi_moods_backup", "saathi_daily_mood", "saathi_moods_legacy", "saathi_scrapbook",
  "saathi_scrapbook_backup", "saathi_relax", "saathi_name"];

export const removedKey = accountId => `saathi_account_removed:${accountId}`;

const began = new Map();

export function beginAccount(accountId, now = Date.now()) {
  began.set(accountId, now);
}

export function removedAt(accountId, storage = globalThis.localStorage) {
  try {
    const at = Number(storage.getItem(removedKey(accountId)));
    return Number.isFinite(at) && at > 0 ? at : 0;
  } catch { return 0; }
}

// Whether the account's data was removed from this browser after this tab began using it.
export function removedSinceStart(accountId, storage = globalThis.localStorage) {
  const at = removedAt(accountId, storage);
  return at > 0 && at >= (began.get(accountId) ?? 0);
}

// Writers call this inside their own try, so a refused write fails the way a full or blocked storage does.
export function assertWritable(key, storage = globalThis.localStorage) {
  const split = key.indexOf(":");
  if (split > 0 && removedSinceStart(key.slice(split + 1), storage)) {
    throw Object.assign(new Error("This account's data was removed from this browser."), { name: "RemovedError" });
  }
}

// The marker goes first, so a tab that writes while the keys are being removed is already refused. If the
// browser refused the marker (a full storage, say), it is tried again once the keys have made room.
export function removeDeviceData(accountId, storage = globalThis.localStorage, now = Date.now()) {
  const mark = () => {
    try { storage.setItem(removedKey(accountId), String(now)); return true; } catch { return false; }
  };
  let marked = mark();
  const failed = [];
  for (const prefix of ACCOUNT_KEYS) {
    try { storage.removeItem(`${prefix}:${accountId}`); } catch { failed.push(prefix); }
  }
  if (!marked) marked = mark();
  return { marked, failed };
}

// Reloading drops everything this tab still holds in memory: open chats, cached pictures and audio, conflict
// notices and requests that haven't answered yet. Tests replace it.
export const page = { reload: () => globalThis.location.reload() };
