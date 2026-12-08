import { localDay, parseLocalDay, shiftDay } from "./dates.js";

export const insightMoods = [
  { id: "happy", label: "Happy", eyes: "M6.5 10.5c.6-1.4 2.4-1.4 3 0m5 0c.6-1.4 2.4-1.4 3 0", mouth: "M8.5 14h7c-.6 3.8-6.4 3.8-7 0Z" },
  { id: "calm", label: "Calm", eyes: "M7 10.5c.6 1 1.4 1 2 0m6 0c.6 1 1.4 1 2 0", mouth: "M9 14.5c1.6 1.7 4.4 1.7 6 0" },
  { id: "neutral", label: "Neutral", eyes: "M8 10.5h.01m8 0h.01", mouth: "M9.5 15h5" },
  { id: "sad", label: "Sad", eyes: "M8 10.5h.01m8 0h.01m1 2 1 1.5", mouth: "M9 16c1.4-2 4.6-2 6 0" },
  { id: "anxious", label: "Anxious", eyes: "m7 10 2-1m6 0 2 1M8 11.5h.01m8 0h.01", mouth: "m9 15 2 1 2-1 2 1" },
  { id: "frustrated", label: "Frustrated", eyes: "m7 9 3 1m7-1-3 1M8 11.5h.01m8 0h.01", mouth: "M9 16c1.4-1.8 4.6-1.8 6 0" },
];

export const insightMoodById = Object.fromEntries(insightMoods.map(mood => [mood.id, mood]));
export const intensityLabels = ["Very mild", "Mild", "Moderate", "Strong", "Very strong"];

const diary = { to: "my-diary", action: "Open My Diary", icon: "book" };
const relax = { to: "relax-together", action: "Explore relaxation previews", icon: "leaf" };
export const moodActivities = {
  happy: { ...diary, title: "Keep a little of the good", text: "Write down one detail from today you’d like to remember." },
  calm: { ...diary, title: "Notice what helped you settle", text: "Take a moment to write about what made today feel unhurried." },
  neutral: { to: "play-together", action: "Explore game previews", icon: "gamepad", title: "Make time for a little play", text: "Pick a game that sounds fun, even if you have only a few minutes." },
  sad: { ...diary, title: "Write yourself a kind line", text: "Try writing the words you’d offer a friend having a similar day." },
  anxious: { ...relax, title: "Take a minute to pause", text: "If it feels right, look away from the screen and notice something near you." },
  frustrated: { ...diary, title: "Write it down as it is", text: "Give yourself a page to say what bothered you in your own words." },
};

export const reflectionPrompts = [
  { icon: "sun", title: "What felt lighter?", text: "Think of a moment that asked a little less of you. What made the difference?" },
  { icon: "heart", title: "What could you make room for?", text: "Name one small thing you’d like to give yourself more time for this week." },
];

export const sampleMoodEntries = [
  ["2026-05-26", "calm", 2, "Made breakfast with the windows open."],
  ["2026-05-28", "anxious", 3, "Had a busy morning with a lot to keep track of."],
  ["2026-05-30", "happy", 4, "Ran into someone I hadn’t seen in months."],
  ["2026-06-01", "neutral", 2, "An ordinary Monday."],
  ["2026-06-02", "calm", 3, "Listened to an old favourite album."],
  ["2026-06-04", "frustrated", 4, "Several small plans fell through at once."],
  ["2026-06-06", "happy", 4, "Made dinner with friends."],
  ["2026-06-07", "calm", 3, "Took the long way home after the rain."],
  ["2026-06-08", "sad", 3, "Missed being with family this morning."],
  ["2026-06-10", "neutral", 2, "Finished a few errands and read on the bus."],
  ["2026-06-12", "happy", 4, "Found time for a long lunch outdoors."],
  ["2026-06-13", "calm", 3, "Put my phone away while I made tea."],
  ["2026-06-15", "anxious", 3, "I had a difficult conversation on my mind."],
  ["2026-06-16", "neutral", 2, "An easy evening after a full day."],
  ["2026-06-18", "happy", 5, "A friend sent a voice note that made me laugh."],
  ["2026-06-19", "calm", 3, "The house was quiet for a while."],
  ["2026-06-21", "calm", 4, "Went for a walk without a plan."],
  ["2026-06-22", "calm", 3, "A slow breakfast before the day got busy."],
  ["2026-06-23", "anxious", 4, "I kept thinking about tomorrow’s meeting."],
  ["2026-06-24", "neutral", 2, "Things went about as I expected today."],
  ["2026-06-25", "happy", 5, "Laughed so much over dinner that we forgot the time."],
  ["2026-06-26", "frustrated", 3, "Needed a break after being interrupted a few times."],
  ["2026-06-28", "calm", 4, "Read a few pages by the window before anyone was up."],
].map(([day, mood, intensity, note]) => ({ day, mood, intensity, note }));

export const firstSampleWeek = "2026-05-25";
export const lastSampleWeek = "2026-06-22";
export const firstSampleMonth = "2026-05";
export const lastSampleMonth = "2026-06";

export function weekDays(start, entries) {
  const first = parseLocalDay(start);
  const entriesByDay = new Map(entries.map(entry => [entry.day, entry]));
  return Array.from({ length: 7 }, (_, index) => {
    const day = localDay(shiftDay(first, index));
    return { day, entry: entriesByDay.get(day) };
  });
}
