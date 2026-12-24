// The cloud journal as the browser sees it: entries from the server in the same shape as device entries,
// one list of both, and what can be sent. Only the fields an entry is known to have are ever sent; any
// other detail a device record holds stays on the device.
import { codePoints, isBlank } from "./entries.js";

export const CLIENT_ID = /^[\x21-\x7e]{1,64}$/;
const KNOWN = new Set(["id", "title", "body", "day", "mood", "tags", "createdAt", "updatedAt", "uploadedAt"]);

export function cloudEntry(item) {
  return {
    id: item.id, clientId: item.client_id, title: item.title, body: item.body, day: item.day, mood: item.mood,
    tags: item.tags, version: item.version, bytes: item.bytes, createdAt: Date.parse(item.created_at),
    updatedAt: Date.parse(item.updated_at), uploadedAt: null, location: "cloud",
  };
}

// A device copy that hasn't changed since it was saved to the cloud is shown once, as the cloud entry.
export function mergeJournals(device, cloud) {
  const byClient = new Map(cloud.map(entry => [entry.clientId, entry]));
  const kept = new Set();
  const local = device.filter(entry => {
    const twin = byClient.get(entry.id);
    if (!twin || entry.uploadedAt === null || entry.updatedAt > entry.uploadedAt) return true;
    kept.add(twin.id);
    return false;
  });
  return [...local, ...cloud.map(entry => kept.has(entry.id) ? { ...entry, copyKept: true } : entry)];
}

// Why an entry can't be saved in the cloud journal as it is, or "". Nothing is ever shortened to fit.
export function cloudProblem(entry, limits) {
  if (!CLIENT_ID.test(entry.id)) return "its ID can't be used in the cloud";
  if (isBlank(entry.body)) return "it has no writing";
  if (codePoints(entry.body) > limits.body_chars) return `it’s longer than ${limits.body_chars.toLocaleString()} characters`;
  if (codePoints(entry.title) > 120) return "its title is longer than 120 characters";
  if (codePoints(entry.mood) > 32) return "its mood can’t be saved in the cloud";
  if (entry.tags.length > 10 || entry.tags.some(tag => codePoints(tag) > 24)) return "it has more tags, or longer ones, than the cloud allows";
  return "";
}

export function deviceOnlyFields(record) {
  return record && typeof record === "object" ? Object.keys(record).filter(key => !KNOWN.has(key)) : [];
}

export function toCloud(entry) {
  return { client_id: entry.id, title: entry.title, body: entry.body, day: entry.day, mood: entry.mood, tags: entry.tags,
    ...(Number.isFinite(entry.createdAt) ? { created_ms: entry.createdAt } : {}) };
}

// Import requests stay within the batch size and well under the server's request-size limit.
export function importBatches(entries, size, maxBytes = 768 * 1024) {
  const batches = [];
  let current = [];
  let bytes = 0;
  for (const entry of entries) {
    const length = new TextEncoder().encode(JSON.stringify(toCloud(entry))).length;
    if (current.length && (current.length >= size || bytes + length > maxBytes)) {
      batches.push(current);
      current = [];
      bytes = 0;
    }
    current.push(entry);
    bytes += length;
  }
  if (current.length) batches.push(current);
  return batches;
}

// A cloud entry kept on this device too, marked as saved so the two show as one until either changes.
export function deviceCopy(entry, now = Date.now()) {
  return { id: entry.clientId, title: entry.title, body: entry.body, day: entry.day, mood: entry.mood, tags: entry.tags,
    createdAt: entry.createdAt, updatedAt: entry.updatedAt, uploadedAt: Math.max(now, entry.updatedAt) };
}
