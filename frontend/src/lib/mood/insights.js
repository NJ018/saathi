// The numbers Mood Insights shows, worked out from check-ins with no model calls (docs/MOOD_INSIGHTS.md#how-the-numbers-are-worked-out).
// Device and cloud check-ins go through the same functions, and the server's summary and calendar use the
// same rules (backend app/services/moods.py), so both give the same answer. Notes are never read here.
import { localDay, parseLocalDay, shiftDay } from "../dates.js";
import { moodIds, moodLabel } from "../moods.js";

export const MIN_FOR_MOST_OFTEN = 3;
export const MIN_FOR_AVERAGE = 3;

const catalogueIndex = new Map(moodIds.map((id, index) => [id, index]));
// Catalogue order first; a mood this version doesn't know comes after, by ID, and keeps its own row.
export const moodOrder = (a, b) => (catalogueIndex.get(a) ?? Infinity) - (catalogueIndex.get(b) ?? Infinity) || (a < b ? -1 : a > b ? 1 : 0);

const deviceId = item => item.clientId ?? item.id;
const timeOf = item => item.recordedAt ? Date.parse(item.recordedAt) : null;

// The order check-ins were made in: one without a time counts as earlier than any with one, then by time,
// then by when it was created, then by its device ID. The last of a day is the day's representative mood.
export function madeOrder(a, b) {
  const ta = timeOf(a), tb = timeOf(b);
  if ((ta === null) !== (tb === null)) return ta === null ? -1 : 1;
  if (ta !== tb) return ta - tb;
  if (a.createdAt !== b.createdAt) return a.createdAt - b.createdAt;
  const ia = deviceId(a), ib = deviceId(b);
  return ia < ib ? -1 : ia > ib ? 1 : 0;
}

export const newestFirst = (a, b) => b.day.localeCompare(a.day) || madeOrder(b, a);

export const inRange = (checkins, from, to) => checkins.filter(item => item.day >= from && item.day <= to);

// Each day's check-ins, oldest first.
export function byDay(checkins) {
  const days = new Map();
  for (const item of checkins) days.set(item.day, [...(days.get(item.day) ?? []), item]);
  for (const list of days.values()) list.sort(madeOrder);
  return days;
}

export const latestOf = dayCheckins => [...dayCheckins].sort(madeOrder).at(-1);

// `total / count` in tenths, rounded half up, in whole numbers (the server does the same).
export const averageTenths = (total, count) => Math.floor((20 * total + count) / (2 * count));
export const formatTenths = tenths => `${Math.floor(tenths / 10)}.${tenths % 10}`;

// Whole-number shares of `total` that add up to 100: each count's exact share rounded down, then the points
// left over go to the largest remainders, ties in catalogue order.
export function shares(rows, total) {
  if (!total) return rows.map(() => 0);
  const exact = rows.map(row => row.count * 100);
  const floors = exact.map(value => Math.floor(value / total));
  let left = 100 - floors.reduce((sum, value) => sum + value, 0);
  const order = rows.map((row, index) => index).sort((a, b) => (exact[b] % total) - (exact[a] % total) || moodOrder(rows[a].mood, rows[b].mood));
  for (const index of order) {
    if (left <= 0) break;
    floors[index] += 1;
    left -= 1;
  }
  return floors;
}

// Counts for a set of check-ins: how many, on how many days, and per mood, with intensity only where given.
export function summarize(checkins) {
  const groups = new Map();
  for (const item of checkins) groups.set(item.mood, [...(groups.get(item.mood) ?? []), item]);
  const rows = [...groups.entries()].sort(([a], [b]) => moodOrder(a, b)).map(([mood, items]) => {
    const rated = items.map(item => item.intensity).filter(value => value !== null && value !== undefined);
    const tenths = rated.length >= MIN_FOR_AVERAGE ? averageTenths(rated.reduce((sum, value) => sum + value, 0), rated.length) : null;
    return { mood, count: items.length, withIntensity: rated.length, notGiven: items.length - rated.length, averageTenths: tenths };
  });
  const percents = shares(rows, checkins.length);
  rows.forEach((row, index) => { row.percent = percents[index]; });
  const top = rows.length ? Math.max(...rows.map(row => row.count)) : 0;
  return {
    checkins: checkins.length,
    days: new Set(checkins.map(item => item.day)).size,
    withIntensity: rows.reduce((sum, row) => sum + row.withIntensity, 0),
    moods: rows,
    // Every mood with the highest count, together; only from enough check-ins to say anything.
    mostOften: checkins.length >= MIN_FOR_MOST_OFTEN ? { moods: rows.filter(row => row.count === top).map(row => row.mood), count: top } : null,
  };
}

// Weeks start on Monday.
export function weekStart(day) {
  const date = parseLocalDay(day);
  return localDay(shiftDay(date, -((date.getDay() + 6) % 7)));
}

export const addDays = (day, days) => localDay(shiftDay(parseLocalDay(day), days));
export const monthOf = day => day.slice(0, 7);

export function monthBounds(month) {
  const first = `${month}-01`;
  const date = parseLocalDay(first);
  const last = localDay(new Date(date.getFullYear(), date.getMonth() + 1, 0, 12));
  return { from: first, to: last };
}

export function addMonths(month, count) {
  const date = parseLocalDay(`${month}-01`);
  return localDay(new Date(date.getFullYear(), date.getMonth() + count, 1, 12)).slice(0, 7);
}

// Columns for consecutive days from `from` to `to`: every check-in of the day, oldest first, and the latest.
export function dayColumns(checkins, from, to) {
  const days = byDay(inRange(checkins, from, to));
  const columns = [];
  for (let day = from; day <= to; day = addDays(day, 1)) {
    const list = days.get(day) ?? [];
    columns.push({ day, checkins: list, latest: list.at(-1) ?? null });
  }
  return columns;
}

// A month for the calendar: each day with check-ins, its latest mood, its count and every mood it had.
export function calendarMonth(checkins, month) {
  const { from, to } = monthBounds(month);
  const days = {};
  for (const [day, list] of [...byDay(inRange(checkins, from, to)).entries()].sort(([a], [b]) => a.localeCompare(b))) {
    days[day] = { mood: list.at(-1).mood, count: list.length, moods: [...new Set(list.map(item => item.mood))].sort(moodOrder) };
  }
  return days;
}

// --- Sentences ----------------------------------------------------------------------------------------
// Fixed templates, each stating only what the counted check-ins show, for the range named. Never trends,
// comparisons, causes, scores or anything about the person. The Hinglish and Hindi wording still needs a
// native speaker's review.

const RANGES = {
  week: ["this week", "is hafte", "इस हफ़्ते"],
  month: ["this month", "is mahine", "इस महीने"],
  days30: ["in the last 30 days", "pichhle 30 din mein", "पिछले 30 दिनों में"],
  year: ["in the past year", "pichhle ek saal mein", "पिछले एक साल में"],
};
const column = language => ({ hinglish: 1, hindi: 2 })[language] ?? 0;

const join = (labels, language) => {
  const and = ["and", "aur", "और"][column(language)];
  return labels.length < 2 ? labels.join("") : `${labels.slice(0, -1).join(", ")} ${and} ${labels.at(-1)}`;
};

const en = {
  empty: () => "Your mood history will take shape as you check in.",
  total: (n, d, range) => `You recorded ${n} ${n === 1 ? "check-in" : "check-ins"} on ${d} ${d === 1 ? "day" : "days"} ${range}.`,
  appeared: (mood, k, n) => `${mood} appeared in ${k} of your ${n} ${n === 1 ? "check-in" : "check-ins"}.`,
  most: (moods, k, n, range, tie) => tie ? `${moods} came up most often ${range}, ${k} each.`
    : `${moods} came up most often ${range}: ${k} of ${n} check-ins.`,
  average: (mood, value, count) => `When you chose ${mood}, you rated it ${value} of 5 on average (${count} check-ins).`,
};
const hinglish = {
  empty: () => "Aap jaise-jaise check in karenge, aapki mood history banti jayegi.",
  total: (n, d, range) => `${range[0].toUpperCase()}${range.slice(1)} aapne ${d} din mein ${n} check-in ${n === 1 ? "kiya" : "kiye"}.`,
  appeared: (mood, k, n) => `Aapke ${n} check-ins mein se ${k} mein ${mood} tha.`,
  most: (moods, k, n, range, tie) => tie ? `${range[0].toUpperCase()}${range.slice(1)} sabse zyada ${moods} aaye, har ek ${k} baar.`
    : `${range[0].toUpperCase()}${range.slice(1)} sabse zyada ${moods} aaya: ${n} mein se ${k} check-ins.`,
  average: (mood, value, count) => `Jab aapne ${mood} chuna, aapne use average ${value}/5 diya (${count} check-ins).`,
};
const hindi = {
  empty: () => "जैसे-जैसे आप चेक-इन करेंगे, आपकी मूड हिस्ट्री बनती जाएगी।",
  total: (n, d, range) => `${range} आपने ${d === 1 ? "1 दिन" : `${d} दिनों`} में ${n} चेक-इन ${n === 1 ? "किया" : "किए"}।`,
  appeared: (mood, k, n) => `आपके ${n} चेक-इन में से ${k} में ${mood} था।`,
  most: (moods, k, n, range, tie) => tie ? `${range} सबसे ज़्यादा ${moods} आए, हर एक ${k} बार।`
    : `${range} सबसे ज़्यादा ${moods} आया: ${n} में से ${k} चेक-इन।`,
  average: (mood, value, count) => `जब आपने ${mood} चुना, तो औसतन ${value}/5 तीव्रता दी (${count} चेक-इन)।`,
};
const templates = [en, hinglish, hindi];

// The sentences for a summary over a named range ("week", "month", "days30" or "year").
export function sentences(summary, range, language) {
  const words = templates[column(language)];
  if (!summary.checkins) return [words.empty()];
  const named = RANGES[range][column(language)];
  const label = mood => moodLabel(mood, language);
  const lines = [words.total(summary.checkins, summary.days, named)];
  if (summary.mostOften) {
    const { moods, count } = summary.mostOften;
    lines.push(words.most(join(moods.map(label), language), count, summary.checkins, named, moods.length > 1));
  }
  for (const row of summary.moods) {
    if (row.averageTenths !== null) lines.push(words.average(label(row.mood), formatTenths(row.averageTenths), row.withIntensity));
  }
  return lines;
}

// One mood's line for a distribution row ("Calm appeared in 5 of your 12 check-ins.").
export const appearedLine = (row, total, language) => templates[column(language)].appeared(moodLabel(row.mood, language), row.count, total);
