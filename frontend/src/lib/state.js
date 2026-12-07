export const DEFAULT_PREFERENCES = { voiceReplies: true, remember: true, saveDetails: false, speed: "1" };
export const PERSONA_DETAILS = {
  friend: { title: "Friend", description: "A supportive buddy for casual talks, venting, and everyday life.", greeting: "Hey! 👋 How are you feeling today?", color: "lilac" },
  sibling: { title: "Elder Sibling", description: "A caring, practical presence who listens, guides, and has your back.", greeting: "Hey, you. How’s everything going? I’m here to listen.", color: "sage" },
  parent: { title: "Parent", description: "A warm, nourishing space for reassurance, perspective, and gentle encouragement.", greeting: "It’s good to see you. How has your day been?", color: "peach" },
  counsellor: { title: "Counsellor", description: "A calm, reflective companion to help you explore your thoughts and feelings.", greeting: "Welcome. Take your time. What’s on your mind today?", color: "olive" },
  partner: { title: "Partner", description: "A caring and affectionate companion for deeper, more personal conversations.", greeting: "Hey, I’m glad you’re here. How’s your day going?", color: "rose" },
};
export function readStored(key, fallback, storage = globalThis.localStorage) {
  try { const value = storage.getItem(key); return value ? JSON.parse(value) : fallback; } catch { return fallback; }
}
export function writeStored(key, value, storage = globalThis.localStorage) {
  try { storage.setItem(key, JSON.stringify(value)); return true; } catch { return false; }
}
export function loadPreferences(storage = globalThis.localStorage, key = "saathi_preferences") {
  const value = readStored(key, {}, storage);
  return { voiceReplies: typeof value?.voiceReplies === "boolean" ? value.voiceReplies : true, remember: typeof value?.remember === "boolean" ? value.remember : true, saveDetails: value?.saveDetails === true, speed: ["0.85", "1", "1.15"].includes(value?.speed) ? value.speed : "1" };
}
export function loadChats(storage = globalThis.localStorage, key = "saathi_chats") {
  const value = readStored(key, [], storage);
  return Array.isArray(value) ? value.filter(chat => chat && typeof chat.id === "string" && PERSONA_DETAILS[chat.personaKey] && Array.isArray(chat.messages)).map(chat => ({ ...chat, messages: chat.messages.filter(m => m && ["me", "bot", "system"].includes(m.from) && typeof m.text === "string") })) : [];
}
export function conversationTitle(messages) { const first = messages.find(message => message.from === "me" && message.text.trim()); return first ? first.text.slice(0, 52) : "A little company"; }
export function filterChats(chats, query) { const search = query.trim().toLowerCase(); return chats.filter(chat => chat.messages.some(m => m.from === "me") && `${conversationTitle(chat.messages)} ${PERSONA_DETAILS[chat.personaKey].title}`.toLowerCase().includes(search)).sort((a, b) => b.updatedAt - a.updatedAt); }
export function formatDuration(seconds) { const value = Number.isFinite(seconds) && seconds > 0 ? Math.floor(seconds) : 0; return `${String(Math.floor(value / 60)).padStart(2, "0")}:${String(value % 60).padStart(2, "0")}`; }
