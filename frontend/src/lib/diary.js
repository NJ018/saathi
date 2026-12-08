import { parseLocalDay } from "./dates.js";
import { moods } from "./moods.js";
import { readStored } from "./state.js";

export const diaryTags = [
  { id: "work", label: "Work" }, { id: "relationships", label: "Relationships" },
  { id: "family", label: "Family" }, { id: "gratitude", label: "Gratitude" }, { id: "goals", label: "Personal goals" },
];

const writingPrompts = [
  "What did you notice today that you usually walk past?",
  "What would you tell a friend who had the day you just had?",
  "What moment would you keep if you could put one in your pocket?",
  "When did you feel most like yourself today?",
  "What made today feel a little lighter?",
  "What could you set aside until tomorrow?",
  "Who made your day easier, and how?",
  "What surprised you about how you felt today?",
  "What would make tomorrow morning a little gentler?",
  "What’s one thing you did today that you want to give yourself credit for?",
  "What thought keeps coming back? What happens when you write it down?",
  "What’s something ordinary you’d like to remember?",
  "When did you give yourself a moment to slow down?",
  "What would you like to make more room for this week?",
];

export const gratitudePrompt = "Name one small thing you’re glad happened. What made it matter?";

export function dailyWritingPrompt(day) {
  const dayNumber = Math.floor(Date.parse(day) / 86_400_000);
  return writingPrompts[((dayNumber % writingPrompts.length) + writingPrompts.length) % writingPrompts.length];
}

export function readDiaryEntries(key) {
  const entries = readStored(key, []);
  if (!Array.isArray(entries)) return [];
  return entries.filter(entry => entry && typeof entry.id === "string" && typeof entry.title === "string"
    && typeof entry.body === "string" && parseLocalDay(entry.day)).map(entry => ({
    id: entry.id, title: entry.title, body: entry.body, day: entry.day,
    mood: moods.some(mood => mood.id === entry.mood) ? entry.mood : "",
    tags: diaryTags.filter(tag => Array.isArray(entry.tags) && entry.tags.includes(tag.id)).map(tag => tag.id),
    updatedAt: Number.isFinite(entry.updatedAt) ? entry.updatedAt : 0,
  }));
}

export function entryTitle(entry) {
  return entry.title || (entry.tags.includes("gratitude") ? "Gratitude note" : "Untitled entry");
}

export function filterDiaryEntries(entries, { day, query, mood, tag, gratitude }) {
  const search = query.trim().toLowerCase();
  return entries.filter(entry => (!day || entry.day === day) && (!mood || entry.mood === mood)
    && (!tag || entry.tags.includes(tag)) && (!gratitude || entry.tags.includes("gratitude"))
    && (!search || `${entryTitle(entry)}\n${entry.body}`.toLowerCase().includes(search)))
    .sort((a, b) => b.day.localeCompare(a.day) || b.updatedAt - a.updatedAt);
}
