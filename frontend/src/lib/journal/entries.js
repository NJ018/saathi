// What a journal entry is, wherever it is kept: reading a stored record, tags, search and counting.
import { parseLocalDay } from "../dates.js";
import { moods } from "../moods.js";

export const PRESET_TAGS = [
  { id: "work", label: "Work" }, { id: "relationships", label: "Relationships" },
  { id: "family", label: "Family" }, { id: "gratitude", label: "Gratitude" }, { id: "goals", label: "Personal goals" },
];
export const TITLE_CHARS = 120;
export const TAGS_PER_ENTRY = 10;
export const CUSTOM_TAG_CHARS = 24;
// The cloud journal's limit. Entries on this device may be longer and are never cut.
export const CLOUD_BODY_CHARS = 50_000;

const presetIds = new Set(PRESET_TAGS.map(tag => tag.id));

// Counted as Unicode code points, the same way the server counts them.
export const codePoints = text => [...text].length;
export const utf8Bytes = text => new TextEncoder().encode(text).length;
export const isBlank = text => !text.trim();

export function wordCount(text) {
  if (isBlank(text)) return 0;
  if (typeof Intl?.Segmenter === "function") {
    let words = 0;
    for (const part of new Intl.Segmenter(undefined, { granularity: "word" }).segment(text)) if (part.isWordLike) words += 1;
    return words;
  }
  return text.trim().split(/\s+/u).length;
}

export const knownMood = id => moods.find(mood => mood.id === id);
export const tagLabel = tag => PRESET_TAGS.find(preset => preset.id === tag)?.label ?? tag;
export const isPresetTag = tag => presetIds.has(tag);

// A tag typed by the user. Returns the preset ID when it names one, "" when it can't be used.
export function cleanTag(text) {
  const tag = text.trim().replace(/\s+/gu, " ");
  const preset = PRESET_TAGS.find(item => item.id === tag.toLowerCase() || item.label.toLowerCase() === tag.toLowerCase());
  if (preset) return preset.id;
  return tag && codePoints(tag) <= CUSTOM_TAG_CHARS ? tag : "";
}

// A stored record as an entry that can be shown, or null. Missing optional fields read as empty; anything
// that can't be shown is left to the caller to keep as it is. Unknown moods and tags stay on the entry.
export function readableEntry(record) {
  if (!record || typeof record !== "object" || Array.isArray(record)) return null;
  const { id, title = "", body, day, mood = "", tags = [] } = record;
  if (typeof id !== "string" || !id || typeof body !== "string" || !parseLocalDay(day)
    || typeof title !== "string" || typeof mood !== "string" || !Array.isArray(tags)) return null;
  return {
    id, title, body, day, mood, tags: tags.filter(tag => typeof tag === "string" && tag),
    createdAt: Number.isFinite(record.createdAt) ? record.createdAt : null,
    updatedAt: Number.isFinite(record.updatedAt) ? record.updatedAt : 0,
    uploadedAt: Number.isFinite(record.uploadedAt) ? record.uploadedAt : null,
    location: "device",
  };
}

export function entryTitle(entry) {
  return entry.title.trim() || (entry.tags.includes("gratitude") ? "Gratitude note" : "Untitled entry");
}

export const searchable = text => text.normalize("NFC").toLowerCase();

export const emptyFilters = { day: "", from: "", to: "", query: "", mood: "", tags: [], gratitude: false, location: "" };

// Deterministic matching: the same rule runs here and on the server for cloud entries.
export function matchesEntry(entry, filters) {
  const { day, from, to, query, mood, tags, gratitude, location } = { ...emptyFilters, ...filters };
  if ((day && entry.day !== day) || (from && entry.day < from) || (to && entry.day > to)) return false;
  if ((mood && entry.mood !== mood) || (gratitude && !entry.tags.includes("gratitude"))) return false;
  if (tags.some(tag => !entry.tags.includes(tag)) || (location && entry.location !== location)) return false;
  const search = searchable(query.trim());
  if (!search) return true;
  const fields = [entryTitle(entry), entry.body, ...entry.tags.map(tagLabel), knownMood(entry.mood)?.label ?? ""];
  return searchable(fields.join("\n")).includes(search);
}

export const newestFirst = (a, b) => b.day.localeCompare(a.day) || b.updatedAt - a.updatedAt || a.id.localeCompare(b.id);

export function filterEntries(entries, filters) {
  return entries.filter(entry => matchesEntry(entry, filters)).sort(newestFirst);
}

export function dayCounts(entries) {
  const counts = new Map();
  for (const entry of entries) counts.set(entry.day, (counts.get(entry.day) ?? 0) + 1);
  return counts;
}

const sortedTags = tags => [...tags].sort().join("\n");

export function sameContent(a, b) {
  return a.title === b.title && a.body === b.body && a.day === b.day && a.mood === b.mood && sortedTags(a.tags) === sortedTags(b.tags);
}

// The fields an editor works with, from an entry or for a new one.
export function editableFields(entry, { day, gratitude = false } = {}) {
  return entry ? { title: entry.title, body: entry.body, day: entry.day, mood: entry.mood, tags: [...entry.tags] }
    : { title: "", body: "", day, mood: "", tags: gratitude ? ["gratitude"] : [] };
}

export function changedFields(before, after) {
  const changes = {};
  for (const field of ["title", "body", "day", "mood"]) if (before[field] !== after[field]) changes[field] = after[field];
  if (sortedTags(before.tags) !== sortedTags(after.tags)) changes.tags = after.tags;
  return changes;
}
