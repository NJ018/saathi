// Fixed suggestions for a mood: things the user might try, never advice (docs/MOOD_INSIGHTS.md#suggestions).
// Choosing one opens the activity and nothing more. A Relax Together link carries only the activity's ID,
// never the mood, and Relax Together opens that activity's setup without starting it.
const relax = (activity, title, icon) => ({ id: activity, title, icon, to: "relax-together", search: `?activity=${activity}` });
const diary = (title, prompt = false) => ({ id: prompt ? "diary-prompt" : "diary", title, icon: "book", to: "my-diary", diaryPrompt: prompt });
const play = { id: "play", title: "Play Together", icon: "gamepad", to: "play-together" };

const breathing = relax("breathing", "Guided breathing", "wind");
const relaxation = relax("relaxation", "Guided relaxation", "leaf");
const ambient = relax("ambient", "Ambient sounds", "volume");

export const SUGGESTIONS = {
  great: [relax("gratitude", "Gratitude reflections", "heart"), play],
  happy: [relax("gratitude", "Gratitude reflections", "heart"), play],
  good: [relaxation, diary("My Diary")],
  calm: [relaxation, diary("My Diary")],
  okay: [relax("focus", "Focus sessions", "sun"), play],
  low: [ambient, relax("quiet", "Quiet conversation", "chat"), diary("A gentle diary prompt", true)],
  sad: [ambient, relax("quiet", "Quiet conversation", "chat"), diary("A gentle diary prompt", true)],
  tense: [breathing, relaxation],
  anxious: [breathing, relaxation],
  frustrated: [ambient, { ...breathing, title: "A short pause with guided breathing" }, diary("Write it down in My Diary")],
};

// Nothing is suggested for a mood this version doesn't know.
export const suggestionsFor = mood => SUGGESTIONS[mood] ?? [];

// Which kind of companion is marked "You might like" for a mood. The others stay listed.
export const COMPANION_HINTS = {
  great: "friend", happy: "friend", good: "friend", calm: "friend", okay: "sibling",
  low: "parent", sad: "parent", tense: "counsellor", anxious: "counsellor", frustrated: "sibling",
};

// A short line for each kind of companion, from the registry's categories.
export const COMPANION_LINES = {
  friend: "For everyday stories",
  sibling: "For a little perspective",
  parent: "For steady encouragement",
  counsellor: "For talking things through. Not a licensed therapist.",
  partner: "For affectionate company. Adults only.",
};
