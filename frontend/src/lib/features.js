// Build-time switches from frontend/.env. Vite gives browser code only variables that start with VITE_,
// which also keeps server settings out of the bundle. A switch is on only when set to a true-like value.
// The app reads `features` while it renders; only tests change it.
const on = value => ["1", "true", "yes", "on"].includes(String(value ?? "").trim().toLowerCase());

export const features = {
  // Deferred to a later release (docs/VOICE_LOUNGE.md). The backend has its own VOICE_LOUNGE_ENABLED.
  voiceLounge: on(import.meta.env?.VITE_VOICE_LOUNGE_ENABLED),
};
