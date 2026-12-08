const art = `${import.meta.env.BASE_URL}images/relax/`;

export const relaxEnvironments = [
  ["rainy-window", "Rainy window"],
  ["peaceful-garden", "Peaceful garden"],
  ["cozy-cafe", "Cozy café"],
  ["mountain-sunset", "Mountain sunset"],
  ["moonlit-sky", "Moonlit sky"],
].map(([id, name]) => ({ id, name, image: `${art}${id}.jpg`, thumbnail: `${art}${id}-thumb.jpg` }));

export const relaxActivities = [
  { id: "breathing", name: "Guided breathing", icon: "wind", tone: "sage", description: "A gentle pause to come back to your breath.", duration: 300, elapsed: 45 },
  { id: "bedtime", name: "Bedtime stories", icon: "moon", tone: "lilac", description: "A softly told story to end the day.", duration: 720, elapsed: 185 },
  { id: "ambient", name: "Ambient sounds", icon: "volume", tone: "blue", description: "Soft background sounds for a quiet moment.", duration: 1200, elapsed: 245 },
  { id: "relaxation", name: "Guided relaxation", icon: "leaf", tone: "sage", description: "Take a little time to slow down and settle in.", duration: 480, elapsed: 100 },
  { id: "gratitude", name: "Gratitude reflections", icon: "heart", tone: "peach", description: "Make room for one small thing you’re glad happened.", duration: 300, elapsed: 90 },
  { id: "quiet", name: "Quiet conversation", icon: "chat", tone: "rose", description: "Sit with a familiar companion and talk at your pace.", duration: 600, elapsed: 170 },
  { id: "focus", name: "Focus sessions", icon: "sun", tone: "honey", description: "Give one thing your attention for a little while.", duration: 900, elapsed: 350 },
  { id: "study", name: "Study Together", icon: "book", tone: "lilac", description: "Preview a Pomodoro layout for studying alongside a companion.", duration: 1500, elapsed: 450, breakMinutes: 5 },
];
