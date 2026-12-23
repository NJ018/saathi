// What the Relax Together page shows about each activity, scene and sound. Content (stories, scripts,
// prompts, cues) and every limit come from the server's catalogue (GET /relax/catalog).
const base = import.meta.env?.BASE_URL ?? "/";
const art = `${base}images/relax/`;
const audio = `${base}audio/relax/`;

export const environments = [
  ["rainy-window", "Rainy window"],
  ["peaceful-garden", "Peaceful garden"],
  ["cozy-cafe", "Cozy café"],
  ["mountain-sunset", "Mountain sunset"],
  ["moonlit-sky", "Moonlit sky"],
].map(([id, name]) => ({ id, name, image: `${art}${id}.jpg`, thumbnail: `${art}${id}-thumb.jpg` }));

export const activities = [
  { id: "breathing", name: "Guided breathing", icon: "wind", tone: "sage", description: "Slow, comfortable breathing with a guide that follows the timer." },
  { id: "story", name: "Bedtime stories", icon: "moon", tone: "lilac", description: "A gentle story to read, or to hear read aloud." },
  { id: "ambient", name: "Ambient sounds", icon: "volume", tone: "blue", description: "Rain, waves, wind or a fire, looping softly for as long as you like." },
  { id: "relaxation", name: "Guided relaxation", icon: "leaf", tone: "sage", description: "Short, gentle steps to help you slow down, to read or hear aloud." },
  { id: "gratitude", name: "Gratitude reflections", icon: "heart", tone: "peach", description: "Write about one good thing. Nothing is saved unless you choose." },
  { id: "quiet", name: "Quiet conversation", icon: "chat", tone: "rose", description: "Sit with a companion and talk only if you want to." },
  { id: "focus", name: "Focus sessions", icon: "sun", tone: "honey", description: "A calm timer for giving one thing your attention." },
  { id: "study", name: "Study Together", icon: "book", tone: "lilac", description: "Focus rounds and breaks you start yourself, with a companion nearby." },
];

// Original synthesized loops (public/audio/relax/manifest.json says how each was made). `seconds` is the
// loop's length and `priming` the encoder's lead-in, so playback can loop exactly the sound and nothing else.
export const sounds = [
  ["rain", "Gentle rain", 45],
  ["forest", "Forest", 60],
  ["ocean", "Ocean waves", 60],
  ["fireplace", "Fireplace", 45],
  ["wind", "Soft wind", 60],
  ["brown-noise", "Brown noise", 30],
].map(([id, name, seconds]) => ({ id, name, seconds, priming: 2112, file: `${audio}${id}.m4a` }));

export const languages = [
  { id: "english", name: "English" },
  { id: "hinglish", name: "Hinglish" },
  { id: "hindi", name: "हिंदी (Hindi)" },
];

export const storyThemes = {
  forest: "A sleepy forest", sea: "The calm sea", moon: "The moon and stars", rain: "A rainy evening",
  garden: "A quiet garden", mountain: "A mountain hut", train: "A night train", "animal-friend": "A kind animal friend",
};

export const storyCategories = {
  nature: "Nature", animals: "Friendly animals", cozy: "Cozy evenings", fantasy: "Gentle fantasy",
  adventure: "Quiet adventures", village: "Sleepy villages",
};

export const activityById = id => activities.find(item => item.id === id) ?? activities[0];
export const environmentById = id => environments.find(item => item.id === id) ?? environments[0];
export const soundById = id => sounds.find(item => item.id === id) ?? null;
export const languageName = id => languages.find(item => item.id === id)?.name ?? id;

// The account's saved language preference as a content language. Hindi stays Hindi here (unlike games);
// a story without a Hindi version offers the languages it has instead.
export function contentLanguage(preference) {
  return ["english", "hinglish", "hindi"].includes(preference) ? preference : "english";
}

// A curated text in the session's language, or null if it hasn't been written in it.
export function inLanguage(text, language) {
  return text?.[language] ?? null;
}
