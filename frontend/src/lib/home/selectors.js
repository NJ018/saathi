// What Home shows, worked out from data other screens already keep (docs/HOME_DASHBOARD.md). Pure functions:
// nothing here reads storage, asks the server or keeps a copy.
import { parseLocalDay } from "../dates.js";
import { gameById, games } from "../games.js";
import { activityById } from "../relax/catalog.js";
import { sections } from "../scrapbook/records.js";
import { dayNumber } from "./copy.js";

export const LIMITS = { chats: 3, games: 3, groups: 3, events: 3, goals: 3 };

// --- Conversations -----------------------------------------------------------------------------

// A voice note's text is "Voice note" until it is transcribed, so that word isn't repeated after the label.
export function previewOf(message) {
  const voice = Boolean(message.voice || message.audio);
  const text = voice && message.text === "Voice note" ? "" : message.text;
  const state = message.from === "me" && message.status === "sending" ? "sending"
    : message.from === "me" && message.status === "failed" ? "failed" : "sent";
  return { voice, text, state, fromMe: message.from === "me" };
}

// The latest companions with a message, each with the thread Chats opens for them (the one previewed).
// Unread as Chats' list counts it: any of the companion's threads.
export function recentConversations(rows, limit = LIMITS.chats) {
  return rows.filter(row => row.lastMessage).slice(0, limit).map(row => ({
    row, character: row.character, threadId: row.threads[0]?.chat.id, timestamp: row.timestamp,
    unread: row.threads.some(({ chat }) => chat.unread), ...previewOf(row.lastMessage),
  }));
}

// Stored favourites as canonical character keys: a legacy category key becomes its character, and repeats go.
export function favouriteKeys(favourites, characters) {
  const keys = [];
  for (const key of favourites ?? []) {
    const canonical = characters?.get(key)?.key ?? key;
    if (!keys.includes(canonical)) keys.push(canonical);
  }
  return keys;
}

// Favourites first, in the order chosen, then everyone else as Chats orders them. Each companion once.
export function orderedCompanions(rows, favourites = []) {
  const chosen = favourites.map(key => rows.find(row => row.character.key === key)).filter(Boolean);
  const keys = new Set(chosen.map(row => row.character.key));
  return [...chosen.map(row => ({ row, favourite: true })),
    ...rows.filter(row => !keys.has(row.character.key)).map(row => ({ row, favourite: false }))];
}

// --- Activities ----------------------------------------------------------------------------------

// Saved (active or paused) matches the account can still open, with every companion still available to it.
export function resumableGames(matches, rows, limit = LIMITS.games) {
  const available = new Map(rows.map(row => [row.character.key, row.character]));
  return (matches ?? []).filter(match => ["active", "paused"].includes(match.status) && gameById.has(match.game)
    && match.companions?.length && match.companions.every(key => available.has(key)))
    .slice(0, limit)
    .map(match => ({ id: match.id, game: gameById.get(match.game), status: match.status, updatedAt: match.updated_at,
      companions: match.companions.map(key => available.get(key)) }));
}

// Rooms that have a conversation, newest first. Only the members the account can talk to are listed; no line
// of the conversation is used.
export function recentGroups(groups, rows, limit = LIMITS.groups) {
  const available = new Map(rows.map(row => [row.character.key, row.character]));
  return (groups ?? []).filter(group => group.last_message_at && Number.isFinite(Date.parse(group.last_message_at)))
    .sort((a, b) => Date.parse(b.last_message_at) - Date.parse(a.last_message_at))
    .slice(0, limit)
    .map(group => ({ id: group.id, name: group.name, group, unread: Math.max(0, Number(group.unread) || 0), at: group.last_message_at,
      members: (group.members ?? []).map(member => available.get(member.companion)).filter(Boolean) }));
}

const SESSION_NAMES = { breathing: "Guided breathing", story: "Bedtime story", ambient: "Ambient sounds", relaxation: "Guided relaxation",
  gratitude: "Gratitude reflection", quiet: "Quiet conversation", focus: "Focus session", study: "Study Together" };
export const sessionName = id => SESSION_NAMES[id] ?? activityById(id).name;
const SESSION_STATES = { running: "In progress", paused: "Paused", waiting: "Waiting for you", ready: "Ready to start" };

export function openSession(session, rows) {
  if (!session || !SESSION_STATES[session.status]) return null;
  const companion = rows.find(row => row.character.key === session.companion)?.character ?? null;
  return { id: session.id, activity: session.activity, name: sessionName(session.activity), state: SESSION_STATES[session.status], companion };
}

// The latest session that ran to its end, with the time its timer recorded (focus time for focus and study).
// Ended-early sessions are skipped. Recorded time says how long the timer ran, nothing more.
export function lastCompleted(items) {
  const item = (items ?? []).find(entry => entry.status === "completed" && entry.completed_at);
  if (!item) return null;
  const focused = item.activity === "focus" || item.activity === "study";
  const recorded = focused ? item.focus_ms : item.duration_ms;
  return { id: item.id, activity: item.activity, name: sessionName(item.activity), recordedMs: Number.isFinite(recorded) && recorded > 0 ? recorded : null,
    completedAt: item.completed_at };
}

// The day's featured game, the same all day. Love Talk only when the account may have a Partner, which Home
// decides from the profile's age so the pick doesn't change once the companions arrive.
export function featuredGame(day, partnerAllowed = false) {
  const eligible = games.filter(game => game.playable && (game.opens !== "love-talk" || partnerAllowed));
  return eligible[((dayNumber(day) % eligible.length) + eligible.length) % eligible.length];
}

// --- Personal ----------------------------------------------------------------------------------

// Upcoming events (from today), active goals and the latest achievement, ordered as Memory Lane orders them.
export function scrapbookSummary(records, today) {
  const shown = sections(records, today);
  return {
    events: shown.events.coming,
    goals: shown.goals.filter(goal => goal.status === "in_progress" || goal.status === "not_started"),
    achievement: shown.achievements[0] ?? null,
    achievements: shown.achievements.length,
  };
}

// Whether there's an entry for today and the latest entry day up to today, from this device's saved entries
// (never drafts) and, when the cloud journal is shown, the cloud's counts for this month. Days, not counts,
// so a device copy of a cloud entry is never counted twice.
export function journalSummary(entries, cloudDays, today) {
  const days = new Set((entries ?? []).map(entry => entry.day));
  for (const [day, count] of Object.entries(cloudDays ?? {})) if (count > 0) days.add(day);
  const past = [...days].filter(day => parseLocalDay(day) && day <= today).sort();
  return { wroteToday: days.has(today), last: past.at(-1) ?? null, deviceEmpty: !(entries ?? []).length };
}

// --- What the cache keeps ------------------------------------------------------------------------
// Only the fields Home uses. A match's board, a session's settings and a room's last line never stay in memory.

export const trimMatches = page => (page?.items ?? []).map(match => ({ id: match.id, game: match.game,
  companions: match.companions ?? [], status: match.status, updated_at: match.updated_at }));

export const trimSession = body => {
  const session = body?.session;
  return session ? { id: session.id, activity: session.activity, companion: session.companion, status: session.status } : null;
};

export const trimHistory = page => (page?.items ?? []).map(item => ({ id: item.id, activity: item.activity, status: item.status,
  duration_ms: item.duration_ms, focus_ms: item.focus_ms, completed_at: item.completed_at }));

export const trimGroups = list => (Array.isArray(list) ? list : []).map(group => ({ id: group.id, name: group.name, icon: group.icon,
  tone: group.tone, members: (group.members ?? []).map(member => ({ companion: member.companion })), unread: group.unread,
  last_message_at: group.last_message_at }));

export const trimCalendar = body => {
  const days = {};
  for (const [day, count] of Object.entries(body?.days ?? {})) if (parseLocalDay(day) && Number.isInteger(count)) days[day] = count;
  return days;
};
