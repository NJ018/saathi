// Scrapbook files for the user to keep, and reading one back in. Made and read in the browser; nothing is sent
// anywhere, and a restore never creates a saved detail.
import { contentOf, readableRecord, TYPES } from "./records.js";
import { FORMAT, FORMAT_VERSION } from "./store.js";

// Every stored record exactly as it is, including ones this version can't show, so nothing is lost on the way.
export function backupJson(value, now = new Date()) {
  return JSON.stringify({ format: FORMAT, version: FORMAT_VERSION, exportedAt: now.toISOString(), records: value.records }, null, 2);
}

const isRecord = item => item && typeof item === "object" && !Array.isArray(item) && typeof item.id === "string"
  && item.id !== "" && item.id.length <= 64 && typeof item.type === "string";

// Checks the whole file before anything changes. Returns `{ records }` or `{ error }`.
export function parseBackup(text) {
  let data;
  try { data = JSON.parse(text); } catch { return { error: "This file isn’t a JoySide AI scrapbook backup (it isn’t valid JSON)." }; }
  if (data?.format !== FORMAT || !Array.isArray(data.records)) return { error: "This file isn’t a JoySide AI scrapbook backup." };
  if (!Number.isInteger(data.version) || data.version > FORMAT_VERSION) return { error: "This backup was made by a newer version of JoySide AI." };
  const ids = new Set();
  for (const [index, item] of data.records.entries()) {
    // A type this version doesn't know is brought in as it is and kept, like it is in storage.
    if (!isRecord(item) || ids.has(item.id) || (TYPES.includes(item.type) && !readableRecord(item))) {
      return { error: `Item ${index + 1} in this backup can’t be read, so nothing was restored.` };
    }
    ids.add(item.id);
  }
  return { records: data.records };
}

// Sorts backup records against what is here: new ones, ones here already (same ID and content), ones with the same
// ID and different content (replaced only if the user chooses), and ones whose content is here under another ID.
export function planRestore(existing, incoming) {
  const byId = new Map(existing.filter(isRecord).map(record => [record.id, record]));
  const contents = new Set(existing.filter(isRecord).map(contentOf));
  const plan = { add: [], same: [], different: [], duplicates: [] };
  for (const record of incoming) {
    const current = byId.get(record.id);
    if (current) (contentOf(current) === contentOf(record) ? plan.same : plan.different).push({ record, current });
    else if (contents.has(contentOf(record))) plan.duplicates.push({ record });
    else plan.add.push({ record });
  }
  return plan;
}
