// Exports for the user to keep, and reading a JoySide AI backup back in. Nothing here sends data anywhere.
import { parseLocalDay, formatLocalDay } from "../dates.js";
import { entryTitle, knownMood, readableEntry, sameContent, tagLabel } from "./entries.js";

export const BACKUP_FORMAT = "saathi-diary";
export const BACKUP_VERSION = 1;

function exported(entry) {
  return {
    id: entry.id, title: entry.title, body: entry.body, day: entry.day, mood: entry.mood, tags: entry.tags,
    gratitude: entry.tags.includes("gratitude"), createdAt: entry.createdAt, updatedAt: entry.updatedAt, storage: entry.location,
  };
}

export function backupJson(entries, now = new Date()) {
  return JSON.stringify({ format: BACKUP_FORMAT, version: BACKUP_VERSION, exportedAt: now.toISOString(),
    entries: entries.map(exported) }, null, 2);
}

export function backupMarkdown(entries) {
  return entries.map(entry => {
    const details = [formatLocalDay(entry.day), knownMood(entry.mood)?.label, entry.tags.map(tagLabel).join(", ")].filter(Boolean);
    return `## ${entryTitle(entry)}\n\n_${details.join(" · ")}_\n\n${entry.body}\n`;
  }).join("\n---\n\n");
}

// Checks the whole file before anything changes. Returns the entries or the first problem found.
export function parseBackup(text) {
  let data;
  try { data = JSON.parse(text); } catch { return { error: "This file isn't a JoySide AI diary backup (it isn't valid JSON)." }; }
  if (data?.format !== BACKUP_FORMAT || !Array.isArray(data.entries)) return { error: "This file isn't a JoySide AI diary backup." };
  if (data.version !== BACKUP_VERSION) return { error: "This backup was made by a newer version of JoySide AI." };
  const entries = [];
  const ids = new Set();
  for (const [index, item] of data.entries.entries()) {
    const entry = readableEntry(item);
    if (!entry || !parseLocalDay(item.day) || ids.has(entry.id)) {
      return { error: `Entry ${index + 1} in this backup can't be read, so nothing was imported.` };
    }
    ids.add(entry.id);
    // `gratitude` and `storage` only describe the export. Any other field in the file is kept as it is.
    const { gratitude, storage, ...record } = item;
    entries.push({ ...record, tags: entry.tags, createdAt: entry.createdAt ?? entry.updatedAt, updatedAt: entry.updatedAt });
  }
  return { entries };
}

// Sorts backup entries into new ones, ones already here unchanged, and ones here with different content.
export function planImport(existing, incoming) {
  const byId = new Map(existing.map(entry => [entry.id, entry]));
  const plan = { add: [], same: [], different: [] };
  for (const entry of incoming) {
    const current = byId.get(entry.id);
    if (!current) plan.add.push(entry);
    else if (sameContent(current, entry)) plan.same.push(entry);
    else plan.different.push(entry);
  }
  return plan;
}

// Starts a download of text the user asked for. Returns false where the browser can't save files.
export function download(filename, text, type = "application/json") {
  if (typeof URL.createObjectURL !== "function") return false;
  const url = URL.createObjectURL(new Blob([text], { type }));
  const link = Object.assign(document.createElement("a"), { href: url, download: filename });
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 0);
  return true;
}
