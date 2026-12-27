// What a scrapbook record holds, its limits and labels (docs/MEMORY_LANE.md#personal-scrapbook).
//
// Records stay on this device. Text is kept exactly as typed, in any script, and never translated; only titles,
// captions and tags lose surrounding spaces. Lengths count characters as people see them (code points), so an
// emoji or a Devanagari letter is one, and text over a limit is refused, never cut.
import { formatLocalDay, parseLocalDay } from "../dates.js";

export const TYPES = ["event", "goal", "achievement", "moment", "keepsake"];
export const LIMITS = { title: 120, description: 1_000, reflection: 1_000, text: 2_000, caption: 280, tag: 32, tags: 5 };
export const EVENT_CATEGORIES = ["interview", "exam", "birthday", "meeting", "deadline", "trip", "milestone", "other"];
export const EVENT_STATUSES = ["upcoming", "done", "cancelled"];
export const GOAL_STATUSES = ["not_started", "in_progress", "completed", "paused", "archived"];
export const AUTHORS = ["me", "companion"];
export const ORIGINS = ["manual", "diary", "mood", "memory"];

export const length = text => [...text].length;
const TIME = /^(?:[01]\d|2[0-3]):[0-5]\d$/;
const isText = (value, max, { required = false } = {}) => typeof value === "string" && length(value) <= max && (!required || value.trim() !== "");
const isShort = (value, max = 64) => typeof value === "string" && value !== "" && value.length <= max;
const isOptional = (value, check) => value === null || value === undefined || check(value);
const isDay = value => Boolean(parseLocalDay(value));
const isInstant = value => typeof value === "string" && value.length <= 40 && Number.isFinite(Date.parse(value));

// English, Roman Hinglish and Hindi, following the profile's language. Waiting for a native speaker's review.
const words = {
  interview: ["Interview", "Interview", "इंटरव्यू"], exam: ["Exam", "Exam", "परीक्षा"], birthday: ["Birthday", "Birthday", "जन्मदिन"],
  meeting: ["Meeting", "Meeting", "मीटिंग"], deadline: ["Deadline", "Deadline", "आख़िरी तारीख़"], trip: ["Trip", "Trip", "यात्रा"],
  milestone: ["Milestone", "Khaas pal", "ख़ास पड़ाव"], other: ["Other", "Kuch aur", "अन्य"],
  upcoming: ["Upcoming", "Aane wala", "आने वाला"], done: ["Done", "Ho gaya", "हो गया"], cancelled: ["Cancelled", "Cancel ho gaya", "रद्द"],
  not_started: ["Not started", "Shuru nahi hua", "शुरू नहीं हुआ"], in_progress: ["In progress", "Chal raha hai", "चल रहा है"],
  completed: ["Completed", "Poora hua", "पूरा हुआ"], paused: ["Paused", "Ruka hua", "रुका हुआ"], archived: ["Archived", "Archive kiya", "संग्रह में"],
  event: ["Event", "Event", "इवेंट"], goal: ["Goal", "Goal", "लक्ष्य"], achievement: ["Achievement", "Achievement", "उपलब्धि"],
  moment: ["Moment", "Pal", "पल"], keepsake: ["Keepsake", "Yaadgaar", "यादगार"],
  events: ["Events", "Events", "इवेंट"], goals: ["Goals", "Goals", "लक्ष्य"], achievements: ["Achievements", "Achievements", "उपलब्धियाँ"],
  moments: ["Moments", "Pal", "पल"], keepsakes: ["Keepsakes", "Yaadgaar", "यादगार"],
  goals_and_achievements: ["Goals and achievements", "Goals aur achievements", "लक्ष्य और उपलब्धियाँ"],
};
const column = language => ({ hinglish: 1, hindi: 2 })[language] ?? 0;
// A value this version doesn't know is shown as it is stored.
export const label = (key, language) => words[key]?.[column(language)] ?? key;
export const labelLanguage = language => language === "hindi" ? "hi" : language === "hinglish" ? "hi-Latn" : undefined;

const common = record => record && typeof record === "object" && !Array.isArray(record) && isShort(record.id)
  && TYPES.includes(record.type) && Number.isFinite(record.createdAt) && Number.isFinite(record.updatedAt)
  && Number.isInteger(record.version) && record.version >= 1;

const isSource = value => value && typeof value === "object" && isShort(value.threadId, 200) && isShort(value.messageId, 200);
const isExchange = value => Array.isArray(value) && value.length === 1
  && value.every(item => item && AUTHORS.includes(item.author) && isText(item.text, LIMITS.text, { required: true }));
const isTags = value => Array.isArray(value) && value.length <= LIMITS.tags && value.every(tag => isText(tag, LIMITS.tag, { required: true }));

// Shape checks for what is stored. Values from a list (a category or status) may be ones a newer version added;
// they're shown as stored and kept until the user picks another.
const shapes = {
  event: r => isText(r.title, LIMITS.title, { required: true }) && isOptional(r.description, v => isText(v, LIMITS.description))
    && isDay(r.date) && isOptional(r.time, v => TIME.test(v)) && isOptional(r.timeZone, v => isShort(v) && Boolean(r.time))
    && isShort(r.category, 32) && isOptional(r.companion, v => isShort(v, 32)) && isShort(r.status, 32),
  goal: r => isText(r.title, LIMITS.title, { required: true }) && isOptional(r.description, v => isText(v, LIMITS.description))
    && isOptional(r.targetDate, isDay) && isShort(r.status, 32) && isOptional(r.completedAt, Number.isFinite),
  achievement: r => isText(r.title, LIMITS.title, { required: true }) && isDay(r.date)
    && isOptional(r.reflection, v => isText(v, LIMITS.reflection)) && isOptional(r.goalId, v => isShort(v)),
  moment: r => isShort(r.companion, 32) && AUTHORS.includes(r.author) && isText(r.text, LIMITS.text, { required: true })
    && isOptional(r.messageDate, isInstant) && isOptional(r.source, isSource) && isOptional(r.exchange, isExchange)
    && isOptional(r.caption, v => isText(v, LIMITS.caption)) && isOptional(r.tags, isTags),
  keepsake: r => isOptional(r.title, v => isText(v, LIMITS.title)) && isText(r.text, LIMITS.text, { required: true })
    && isOptional(r.day, isDay) && isShort(r.origin, 32) && isOptional(r.mood, v => isShort(v, 32)),
};

const defaults = {
  event: { description: "", time: null, timeZone: null, companion: null },
  goal: { description: "", targetDate: null, completedAt: null },
  achievement: { reflection: "", goalId: null },
  moment: { messageDate: null, source: null, exchange: null, caption: "", tags: [] },
  keepsake: { title: "", day: null, mood: null },
};

// Every field of a new record, so what is stored says what each one holds.
export const withDefaults = (type, fields) => ({ ...defaults[type], ...fields });

// A stored record as the app shows it, or null if this version can't show it.
export function readableRecord(record) {
  if (!common(record) || !shapes[record.type](record)) return null;
  return { ...defaults[record.type], ...record };
}

// The fields a user may set for each type, and the checks for a create or an edit. Returns a problem code.
export const FIELDS = {
  event: ["title", "description", "date", "time", "timeZone", "category", "companion", "status"],
  goal: ["title", "description", "targetDate", "status", "completedAt"],
  achievement: ["title", "date", "reflection", "goalId"],
  moment: ["companion", "author", "text", "messageDate", "source", "exchange", "caption", "tags"],
  keepsake: ["title", "text", "day", "origin", "mood"],
};

export function tidy(type, fields) {
  const result = {};
  for (const key of FIELDS[type] ?? []) if (key in fields) result[key] = fields[key];
  for (const key of ["title", "caption"]) if (typeof result[key] === "string") result[key] = result[key].trim();
  if (Array.isArray(result.tags)) result.tags = [...new Set(result.tags.map(tag => String(tag).trim()).filter(Boolean))];
  if (type === "event" && !result.time) { result.time = null; result.timeZone = null; }
  return result;
}

export function fieldProblem(type, fields, current = null) {
  const value = { ...defaults[type], ...current, ...fields };
  const keep = key => current && current[key] === value[key];        // an unknown stored value, left as it is
  if (["event", "goal", "achievement"].includes(type) && !isText(value.title, LIMITS.title, { required: true })) {
    return typeof value.title === "string" && value.title.trim() ? "title-too-long" : "title";
  }
  if (type === "keepsake" && !isText(value.title, LIMITS.title)) return "title-too-long";
  for (const [key, max] of [["description", LIMITS.description], ["reflection", LIMITS.reflection], ["caption", LIMITS.caption]]) {
    if (value[key] !== undefined && value[key] !== null && !isText(value[key], max)) return `${key}-too-long`;
  }
  if (type === "moment" || type === "keepsake") {
    if (typeof value.text !== "string" || !value.text.trim()) return "text";
    if (length(value.text) > LIMITS.text) return "text-too-long";
  }
  if (type === "event") {
    if (!isDay(value.date)) return "date";
    if (value.time !== null && !TIME.test(value.time)) return "time";
    if (value.timeZone !== null && (!value.time || !isShort(value.timeZone) || !validZone(value.timeZone))) return "time-zone";
    if (!EVENT_CATEGORIES.includes(value.category) && !keep("category")) return "category";
    if (!EVENT_STATUSES.includes(value.status) && !keep("status")) return "status";
    if (!isOptional(value.companion, v => isShort(v, 32))) return "companion";
  }
  if (type === "goal") {
    if (!isOptional(value.targetDate, isDay)) return "date";
    if (!GOAL_STATUSES.includes(value.status) && !keep("status")) return "status";
  }
  if (type === "achievement" && !isDay(value.date)) return "date";
  if (type === "moment") {
    if (!isShort(value.companion, 32)) return "companion";
    if (!AUTHORS.includes(value.author)) return "author";
    if (!isOptional(value.source, isSource) || !isOptional(value.exchange, isExchange) || !isOptional(value.messageDate, isInstant)) return "source";
    if (!isOptional(value.tags, tags => Array.isArray(tags) && tags.length <= LIMITS.tags)) return "tags";
    if (!isOptional(value.tags, isTags)) return "tag-too-long";
  }
  if (type === "keepsake") {
    if (!isOptional(value.day, isDay)) return "date";
    if (!ORIGINS.includes(value.origin) && !keep("origin")) return "origin";
  }
  return null;
}

function validZone(zone) {
  try { new Intl.DateTimeFormat("en", { timeZone: zone }); return true; } catch { return false; }
}

// Same content, ignoring the bookkeeping fields: a repeated save of the same thing is not a change.
const BOOKKEEPING = new Set(["id", "type", "createdAt", "updatedAt", "version"]);
export function contentOf(record) {
  const readable = readableRecord(record) ?? record;
  return JSON.stringify([readable.type, ...(FIELDS[readable.type] ?? Object.keys(readable).filter(key => !BOOKKEEPING.has(key)).sort())
    .map(key => readable[key] ?? null)]);
}

// The moment kept from the same message (or the same piece of it) already, if any.
export function findMoment(records, { source, text }) {
  if (!source) return null;
  return records.find(record => record.type === "moment" && record.source?.threadId === source.threadId
    && record.source?.messageId === source.messageId && record.text === text) ?? null;
}

export const goalAchievementId = goalId => `goal:${goalId}`;

// Whole calendar days from `today` to `day`, both local `YYYY-MM-DD`. UTC day numbers, so a time-zone or
// daylight-saving change never moves the count.
export function daysUntil(day, today) {
  const number = value => {
    const [year, month, date] = value.split("-").map(Number);
    return Date.UTC(year, month - 1, date) / 86_400_000;
  };
  return isDay(day) && isDay(today) ? number(day) - number(today) : null;
}

export function daysLeftLabel(days) {
  if (days === null) return "";
  if (days === 0) return "Today";
  if (days === 1) return "Tomorrow";
  if (days > 1) return `In ${days} days`;
  return "Date passed";
}

export const deviceZone = () => {
  try { return Intl.DateTimeFormat().resolvedOptions().timeZone ?? null; } catch { return null; }
};

// One zone can have two names (Asia/Kolkata and Asia/Calcutta), and browsers differ on which they report.
const canonicalZone = zone => {
  try { return new Intl.DateTimeFormat("en-US", { timeZone: zone }).resolvedOptions().timeZone; } catch { return zone; }
};
export const sameZone = (a, b) => a === b || canonicalZone(a) === canonicalZone(b);

const goalOrder = Object.fromEntries(["in_progress", "not_started", "paused", "completed", "archived"].map((status, index) => [status, index]));

// Each section's records in the order they're shown.
export function sections(records, today) {
  const of = type => records.filter(record => record.type === type);
  const events = of("event");
  const soon = (a, b) => a.date.localeCompare(b.date) || (a.time ?? "").localeCompare(b.time ?? "") || a.createdAt - b.createdAt;
  const coming = events.filter(event => event.status === "upcoming" && daysUntil(event.date, today) >= 0).sort(soon);
  const passed = events.filter(event => event.status === "upcoming" && daysUntil(event.date, today) < 0).sort((a, b) => soon(b, a));
  const settled = events.filter(event => event.status !== "upcoming").sort((a, b) => soon(b, a));
  const newest = (a, b) => b.updatedAt - a.updatedAt || b.createdAt - a.createdAt;
  return {
    events: { coming, passed, settled },
    goals: of("goal").sort((a, b) => (goalOrder[a.status] ?? 5) - (goalOrder[b.status] ?? 5) || newest(a, b)),
    achievements: of("achievement").sort((a, b) => b.date.localeCompare(a.date) || b.createdAt - a.createdAt),
    moments: of("moment").sort((a, b) => (Date.parse(b.messageDate ?? "") || b.createdAt) - (Date.parse(a.messageDate ?? "") || a.createdAt)),
    keepsakes: of("keepsake").sort((a, b) => (b.day ?? "").localeCompare(a.day ?? "") || b.createdAt - a.createdAt),
  };
}

const shortDay = day => formatLocalDay(day, { day: "numeric", month: "long", year: "numeric" });
const quoteBlock = text => text.split("\n").map(line => `> ${line}`).join("\n");

// A readable copy of the scrapbook, made in the browser. User text is copied exactly; only labels follow the language.
export function scrapbookMarkdown(records, { unsupported = 0, companionName = key => key, language = "english", today } = {}) {
  const parts = ["# Memory Lane scrapbook", "", "Kept on one device. This file holds readable private text.", ""];
  const { events, goals, achievements, moments, keepsakes } = sections(records, today);
  const section = (key, items, line) => {
    if (!items.length) return;
    parts.push(`## ${label(key, language)}`, "");
    for (const item of items) parts.push(line(item), "");
  };
  section("events", [...events.coming, ...events.passed, ...events.settled], event => [
    `### ${event.title}`,
    `${shortDay(event.date)}${event.time ? `, ${event.time}${event.timeZone ? ` (${event.timeZone})` : ""}` : ""} · ${label(event.category, language)} · ${label(event.status, language)}`,
    ...(event.description ? ["", event.description] : []),
  ].join("\n"));
  section("goals", goals, goal => [`### ${goal.title}`, `${label(goal.status, language)}${goal.targetDate ? ` · target ${shortDay(goal.targetDate)}` : ""}`,
    ...(goal.description ? ["", goal.description] : [])].join("\n"));
  section("achievements", achievements, item => [`### ${item.title}`, shortDay(item.date), ...(item.reflection ? ["", item.reflection] : [])].join("\n"));
  section("moments", moments, moment => [
    `### ${moment.author === "me" ? "You" : companionName(moment.companion)}${moment.messageDate ? `, ${new Date(moment.messageDate).toLocaleDateString(undefined, { day: "numeric", month: "long", year: "numeric" })}` : ""}`,
    ...(moment.exchange ? moment.exchange.map(item => `${quoteBlock(item.text)}\n`) : []), quoteBlock(moment.text),
    ...(moment.caption ? ["", moment.caption] : []), ...(moment.tags.length ? ["", `Tags: ${moment.tags.join(", ")}`] : []),
  ].join("\n"));
  section("keepsakes", keepsakes, item => [`### ${item.title || label("keepsake", language)}`, ...(item.day ? [shortDay(item.day)] : []), "", item.text].join("\n"));
  if (unsupported) parts.push(`${unsupported} ${unsupported === 1 ? "item" : "items"} this version of JoySide AI can't show are in the JSON backup only.`, "");
  return parts.join("\n");
}
