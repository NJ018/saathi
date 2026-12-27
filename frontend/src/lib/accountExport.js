// Downloads of the account's data (S15–S17; docs/SETTINGS_PRIVACY.md#exports-s15-s17). The device export reads
// this account's keys in this browser. The server export fetches every page of every category, after a
// recent email-code confirmation. The combined file is put together here, in the browser: nothing kept on
// this device is uploaded, and nothing is stored on the server. Every file has a manifest that says what is
// in it, where each part came from, what is left out and what couldn't be read.
import { exportCategory, exportDescription } from "../api/client.js";

export const DEVICE_FORMAT = "saathi-device-export";
export const ACCOUNT_FORMAT = "saathi-account-export";

// This account's keys in this browser (docs/SETTINGS_PRIVACY.md#browser-storage).
const DEVICE_KEYS = [
  ["preferences", "saathi_preferences", "Settings chosen in this browser"],
  ["chats", "saathi_chats", "Saved chats"],
  ["diary", "saathi_diary", "Diary entries kept in this browser"],
  ["diary_drafts", "saathi_diary_drafts", "Unsaved diary drafts"],
  ["diary_unreadable", "saathi_diary_backup", "An earlier diary copy this browser couldn’t read"],
  ["moods", "saathi_moods", "Mood check-ins kept in this browser"],
  ["moods_unreadable", "saathi_moods_backup", "An earlier mood copy this browser couldn’t read"],
  ["daily_mood", "saathi_daily_mood", "Home’s older daily mood value"],
  ["moods_imported", "saathi_moods_legacy", "Whether that older value was imported"],
  ["scrapbook", "saathi_scrapbook", "Memory Lane: events, goals, achievements and kept moments"],
  ["scrapbook_unreadable", "saathi_scrapbook_backup", "An earlier scrapbook copy this browser couldn’t read"],
  ["relax", "saathi_relax", "Relax Together: sound settings and focus intentions"],
  ["name", "saathi_name", "A name saved before profiles moved to your account"],
];
const DEVICE_EXCLUDED = ["Records of chats deleted in this browser (IDs and times only), kept so other tabs can’t restore them",
  "The sidebar’s open or closed state, which isn’t tied to an account", "Anything kept for other accounts in this browser"];
const DEVICE_LIMITATIONS = ["Only this browser: each browser or device you use keeps its own copy.",
  "The time in this file comes from this device’s clock."];

export function deviceExport(accountId, storage = globalThis.localStorage, now = new Date()) {
  const categories = [];
  const failures = [];
  for (const [name, prefix, description] of DEVICE_KEYS) {
    const key = `${prefix}:${accountId}`;
    let raw;
    try { raw = storage.getItem(key); }
    catch {
      failures.push({ category: name, source: "this browser", reason: "This browser wouldn’t let JoySide AI read it." });
      categories.push({ name, description, source: "this browser", included: false, complete: false });
      continue;
    }
    if (raw === null) { categories.push({ name, description, source: "this browser", included: false, complete: true, empty: true }); continue; }
    let data;
    let readable = true;
    try { data = JSON.parse(raw); } catch { data = raw; readable = false; }
    categories.push({ name, description, source: "this browser", included: true, complete: true, ...(readable ? {} : { unreadable: true }), data });
  }
  return { format: DEVICE_FORMAT, version: 1, generated_at: now.toISOString(), account: { id: accountId },
    manifest: { categories: categories.map(({ data: _data, ...entry }) => entry), excluded: DEVICE_EXCLUDED,
      limitations: DEVICE_LIMITATIONS, partial_failures: failures },
    data: Object.fromEntries(categories.filter(entry => entry.included).map(entry => [entry.name, entry.data])) };
}

// Every page of every category. A category that fails part-way keeps what arrived, is marked incomplete and
// listed under partial failures; the rest go on. `onProgress` hears each category's name as it starts.
export async function serverExport(accountId, { onProgress = () => {}, signal } = {}) {
  const description = await exportDescription(accountId, signal);
  const data = {};
  const categories = [];
  const failures = [];
  for (const { name, description: about } of description.categories) {
    onProgress(name);
    const items = [];
    const notIncluded = [];
    let cursor = null;
    let complete = true;
    try {
      do {
        const page = await exportCategory(accountId, name, cursor, signal);
        items.push(...page.items);
        notIncluded.push(...(page.not_included ?? []));
        cursor = page.next_cursor;
      } while (cursor);
    } catch (error) {
      if (signal?.aborted || error.code === "recent_auth_required") throw error;
      complete = false;
      failures.push({ category: name, source: "account", reason: error.message || "It couldn’t be downloaded." });
    }
    data[name] = items;
    categories.push({ name, description: about, source: "account", included: items.length > 0 || complete, complete,
      items: items.length, ...(notIncluded.length ? { not_included: notIncluded } : {}) });
  }
  return { format: description.format, version: description.version, generated_at: description.generated_at,
    account: description.account, manifest: { categories, excluded: description.excluded,
      limitations: description.limitations, partial_failures: failures }, data };
}

export function combinedExport(server, device, now = new Date()) {
  const manifest = {
    categories: [...server.manifest.categories, ...device.manifest.categories],
    excluded: [...server.manifest.excluded, ...device.manifest.excluded],
    limitations: [...server.manifest.limitations, ...device.manifest.limitations,
      "This file was put together in this browser. Nothing kept only in this browser was sent to JoySide AI’s server."],
    partial_failures: [...server.manifest.partial_failures, ...device.manifest.partial_failures],
  };
  return { format: ACCOUNT_FORMAT, version: 1, generated_at: now.toISOString(), server_generated_at: server.generated_at,
    account: server.account, manifest, account_data: server.data, this_browser: device.data };
}

export const exportFilename = (kind, now = new Date()) =>
  `joyside-ai-${kind}-export-${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}.json`;
