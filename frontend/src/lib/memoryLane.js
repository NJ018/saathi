export const memoryCategories = {
  event: { label: "Life events", cardLabel: "Life event", icon: "calendar", tone: "peach" },
  goal: { label: "Personal goals", cardLabel: "Personal goal", icon: "star", tone: "sage" },
  preference: { label: "Preferences", cardLabel: "Preference", icon: "heart", tone: "lilac" },
};

export const otherMemoryCategory = { label: "Other details", cardLabel: "Saved detail", icon: "bookmark", tone: "lilac" };

export const scrapbookPreviews = {
  upcoming: { title: "Upcoming events", icon: "calendar", tone: "peach", summary: "Give the things you’re looking forward to a place of their own.",
    example: "A Saturday pottery class", detail: "Example date · 16 January 2027", note: "The current memory service stores when a detail was saved. Event dates and reminders are a preview." },
  achievement: { title: "Achievements", icon: "trophy", tone: "sage", summary: "Keep a little record of something you’re proud of.",
    example: "Finished the first sketchbook", detail: "Example date · 3 June 2026", note: "You can review saved goals in the timeline. Marking a goal as an achievement is a preview." },
  favourite: { title: "Favourite conversation moments", icon: "heart", tone: "lilac", summary: "A place for the messages you choose to keep.",
    example: "That tea had three minutes to steep and somehow you planned a whole new hobby.", detail: "Fictional message from Aarav", note: "The favourite button here works with this fictional message for the preview. Chat messages are unaffected." },
};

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
