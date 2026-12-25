export const memoryCategories = {
  event: { label: "Life events", cardLabel: "Life event", icon: "calendar", tone: "peach" },
  goal: { label: "Personal goals", cardLabel: "Personal goal", icon: "star", tone: "sage" },
  preference: { label: "Preferences", cardLabel: "Preference", icon: "heart", tone: "lilac" },
  style: { label: "How you like to talk", cardLabel: "How you like to talk", icon: "chat", tone: "rose" },
};

// The server's choices for how long a kept detail lasts (GET /memories/summary also lists them).
export const keepChoices = [{ days: 30, label: "30 days" }, { days: 90, label: "90 days" }, { days: 365, label: "1 year" }];
export const DETAIL_LENGTH = { min: 4, max: 200 };
const longDate = { day: "numeric", month: "long", year: "numeric" };
const shortDate = { day: "numeric", month: "short", year: "numeric" };

export const otherMemoryCategory = { label: "Other details", cardLabel: "Saved detail", icon: "bookmark", tone: "lilac" };

export function memoryDate(timestamp) {
  if (typeof timestamp !== "string" || !timestamp.trim()) return null;
  // SQLite can serialize these UTC timestamps without a zone suffix.
  const utc = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?$/.test(timestamp) ? `${timestamp}Z` : timestamp;
  const date = new Date(utc);
  return Number.isFinite(date.getTime()) ? date : null;
}

export function filterMemories(memories, { companion, category, query }) {
  const search = query.trim().toLocaleLowerCase();
  return memories.filter(memory => {
    const key = Object.hasOwn(memoryCategories, memory.kind) ? memory.kind : "other";
    return (!companion || memory.companion.key === companion) && (!category || key === category)
      && (!search || `${memory.quote}\n${memory.companion.name}`.toLocaleLowerCase().includes(search));
  }).sort((a, b) => (b.savedAt?.getTime() ?? Number.MIN_SAFE_INTEGER) - (a.savedAt?.getTime() ?? Number.MIN_SAFE_INTEGER));
}

export function groupMemoriesByMonth(memories) {
  const groups = new Map();
  for (const memory of memories) {
    const date = memory.savedAt;
    const key = date ? `${date.getFullYear()}-${date.getMonth()}` : "undated";
    if (!groups.has(key)) groups.set(key, {
      key, label: date ? date.toLocaleDateString(undefined, { month: "long", year: "numeric" }) : "Save date unavailable", memories: [],
    });
    groups.get(key).memories.push(memory);
  }
  return [...groups.values()];
}

// A detail from the API with its dates read once.
export function readDetail(item) {
  return { ...item, savedAt: memoryDate(item.created_at), expiresAt: memoryDate(item.expires_at), editedAt: memoryDate(item.edited_at) };
}

export function validDetails(items) {
  if (!Array.isArray(items)) throw new Error("Invalid saved details response");
  return items.filter(item => typeof item?.id === "string" && typeof item.quote === "string").map(readDetail);
}

// Where a detail came from, in words. No source message is stored, so none is quoted. An edited detail is
// never presented as the user's exact words.
export function detailOrigin(detail, companionName) {
  if (detail.editedAt) return `Edited by you on ${detail.editedAt.toLocaleDateString(undefined, shortDate)}`;
  if (detail.origin === "manual") return "Written by you";
  return `Saved from a chat with ${companionName}`;
}

export function detailExpiry(detail) {
  const until = detail.expiresAt?.toLocaleDateString(undefined, longDate);
  if (!until) return "";
  return detail.kept ? `Kept until ${until}` : `Removed on ${until} unless you keep it`;
}

export function keptUntil(days, now = new Date()) {
  return new Date(now.getTime() + days * 86_400_000).toLocaleDateString(undefined, longDate);
}

// The rules the browser can check before sending. The server checks them again, with the sensitive-content
// filter that only it runs.
export function detailProblem(text) {
  const length = [...text.trim()].length;
  if (length < DETAIL_LENGTH.min || length > DETAIL_LENGTH.max) return `A saved detail needs ${DETAIL_LENGTH.min} to ${DETAIL_LENGTH.max} characters.`;
  if (/[\u0000-\u001f\u007f]/.test(text.trim())) return "A saved detail must be one line.";
  return "";
}
