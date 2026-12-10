import { SPEEDS } from "./games/ludoPace.js";
import { restoreTurnStatus } from "./turns.js";

export function readStored(key, fallback, storage = globalThis.localStorage) {
  try { const value = storage.getItem(key); return value ? JSON.parse(value) : fallback; } catch { return fallback; }
}

export function writeStored(key, value, storage = globalThis.localStorage) {
  try { storage.setItem(key, JSON.stringify(value)); return true; } catch { return false; }
}

export function loadPreferences(storage = globalThis.localStorage, key = "saathi_preferences") {
  const value = readStored(key, {}, storage);
  const remember = value?.remember !== false;
  return {
    voiceReplies: value?.voiceReplies !== false,
    remember,
    saveDetails: remember && value?.saveDetails === true,
    speed: ["0.85", "1", "1.15"].includes(value?.speed) ? value.speed : "1",
    loungeVoice: ["companion", "default", "text"].includes(value?.loungeVoice) ? value.loungeVoice : "companion",
    relaxReduceMotion: value?.relaxReduceMotion === true,
    theme: ["light", "dark", "system"].includes(value?.theme) ? value.theme : "light",
    gameSpeed: Object.hasOwn(SPEEDS, value?.gameSpeed) ? value.gameSpeed : "normal",
    partner: typeof value?.partner === "string" ? value.partner : "",
  };
}

export function loadChats(storage = globalThis.localStorage, key = "saathi_chats") {
  const value = readStored(key, [], storage);
  if (!Array.isArray(value)) return [];
  return value.filter(chat => chat && typeof chat.id === "string" && typeof chat.personaKey === "string" && Array.isArray(chat.messages))
    .map(chat => ({ ...chat, messages: chat.messages.filter(m => m && ["me", "bot", "system"].includes(m.from) && typeof m.text === "string")
      .map(restoreTurnStatus) }));
}

export function indexCharacters(categories) {
  const characters = new Map();
  for (const category of categories) {
    for (const character of category.characters) {
      const entry = { ...character, category };
      characters.set(entry.key, entry);
      if (entry.key === category.default_character) characters.set(category.key, entry);
    }
  }
  return characters;
}

export function suggestedPartner(category, profile) {
  if (!category?.adults_only || !profile || profile.age < 18) return undefined;
  const suggestedGender = { woman: "man", man: "woman" }[profile.gender];
  return category.characters.find(character => character.gender === suggestedGender)?.key;
}

export function buildCompanionList(categories, profile, chats, partnerPreference) {
  const characters = indexCharacters(categories);
  const threadsByCharacter = new Map();

  for (const chat of chats) {
    const character = characters.get(chat.personaKey);
    if (!character) continue;
    const firstMessage = chat.messages.find(message => message.from === "me");
    const lastMessage = firstMessage && chat.messages.findLast(message => message.from !== "system");
    const threads = threadsByCharacter.get(character.key) ?? [];
    threads.push({ chat, firstMessage, lastMessage, timestamp: lastMessage?.createdAt ?? chat.updatedAt });
    threadsByCharacter.set(character.key, threads);
  }

  function byActivity(a, b) {
    return Number(Boolean(b.lastMessage)) - Number(Boolean(a.lastMessage))
      || (b.timestamp || 0) - (a.timestamp || 0);
  }

  for (const threads of threadsByCharacter.values()) threads.sort(byActivity);

  const partner = profile?.age >= 18 ? categories.find(category => category.key === "partner") : undefined;
  const partnerOptions = partner?.characters ?? [];
  const recentPartner = partnerOptions.flatMap(option => threadsByCharacter.get(option.key) ?? [])
    .filter(thread => thread.lastMessage).sort(byActivity)[0];
  const partnerKey = partnerOptions.find(option => option.key === partnerPreference)?.key
    ?? characters.get(recentPartner?.chat.personaKey)?.key
    ?? suggestedPartner(partner, profile)
    ?? partner?.default_character;

  const rows = categories.flatMap(category => {
    if (category.adults_only && !(profile?.age >= 18)) return [];
    return category.characters
      .filter(character => category.key !== "partner" || character.key === partnerKey)
      .map(({ key }) => {
        const threads = threadsByCharacter.get(key) ?? [];
        return { character: characters.get(key), threads, lastMessage: threads[0]?.lastMessage,
          timestamp: threads[0]?.lastMessage ? threads[0].timestamp : undefined };
      });
  }).sort(byActivity);

  return { rows, partnerOptions, partnerKey };
}

export function formatChatTimestamp(timestamp, { dayOnly = false, now = new Date() } = {}) {
  if (timestamp == null) return "";
  const date = new Date(timestamp);
  if (!Number.isFinite(date.getTime())) return "";
  if (date.toDateString() === now.toDateString()) {
    return dayOnly ? "Today" : date.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
  }
  const yesterday = new Date(now);
  yesterday.setDate(now.getDate() - 1);
  if (date.toDateString() === yesterday.toDateString()) return "Yesterday";
  return date.toLocaleDateString([], { month: "short", day: "numeric",
    ...(date.getFullYear() !== now.getFullYear() ? { year: "numeric" } : {}) });
}

export function formatDuration(seconds) { const value = Number.isFinite(seconds) && seconds > 0 ? Math.floor(seconds) : 0; return `${String(Math.floor(value / 60)).padStart(2, "0")}:${String(value % 60).padStart(2, "0")}`; }
