import { SPEEDS } from "./games/ludoPace.js";
import { restoreTurnStatus } from "./turns.js";
import { assertWritable } from "./deviceData.js";

export function readStored(key, fallback, storage = globalThis.localStorage) {
  try { const value = storage.getItem(key); return value ? JSON.parse(value) : fallback; } catch { return fallback; }
}

export function writeStored(key, value, storage = globalThis.localStorage) {
  try { assertWritable(key, storage); storage.setItem(key, JSON.stringify(value)); return true; } catch { return false; }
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
    // My Diary, per device: drafts kept here, autosave, card previews, whether this device shows the
    // account's cloud journal, and where new entries go by default.
    diaryDrafts: value?.diaryDrafts !== false,
    diaryAutosave: value?.diaryAutosave === true,
    diaryPreviews: value?.diaryPreviews !== false,
    diaryCloud: value?.diaryCloud === true,
    diaryNewEntries: value?.diaryNewEntries === "cloud" ? "cloud" : "device",
    // Mood Insights, per device: whether this device shows the account's cloud mood history, and where new
    // check-ins go by default.
    moodCloud: value?.moodCloud === true,
    moodNewCheckins: value?.moodNewCheckins === "cloud" ? "cloud" : "device",
    // Home, per device: favourite companions the user starred in Settings (canonical character keys, in the
    // order chosen), whether Home shows chat previews (on, as before), and whether it shows Memory Lane
    // titles and details (off: Home shows counts instead).
    favourites: favouriteList(value?.favourites),
    homeChatPreviews: value?.homeChatPreviews !== false,
    homeScrapbookDetails: value?.homeScrapbookDetails === true,
    // Motion across the app: follow the device's setting, or always reduce it.
    reduceMotion: value?.reduceMotion === "reduce" ? "reduce" : "system",
  };
}

export const FAVOURITE_LIMIT = 9;
const CHARACTER_KEY = /^[a-z][a-z0-9-]{0,39}$/;

function favouriteList(value) {
  if (!Array.isArray(value)) return [];
  return [...new Set(value.filter(key => typeof key === "string" && CHARACTER_KEY.test(key)))].slice(0, FAVOURITE_LIMIT);
}

export const preferencesKeyFor = accountId => `saathi_preferences:${accountId}`;

// Every tab keeps the preferences in memory. If it wrote them back whole, a tab opened earlier would switch
// a choice back after another tab changed it: "Remember our conversations" or saved details back on, a
// removed favourite back. So a tab writes a key only when it changed that key itself, keeps what is stored
// for every other key, and follows other tabs' changes (docs/SETTINGS_PRIVACY.md#cross-tab-preferences-and-chats-s1-s2).
export const PREFERENCE_KEYS = Object.keys(loadPreferences({ getItem: () => null }));

export function withStoredChoices(preferences, stored, changedHere = new Set()) {
  const next = { ...preferences };
  for (const key of PREFERENCE_KEYS) if (!changedHere.has(key)) next[key] = stored[key];
  return next;
}

const sameValue = (a, b) => Array.isArray(a) && Array.isArray(b)
  ? a.length === b.length && a.every((item, index) => item === b[index]) : a === b;
export const sameChoices = (a, b) => PREFERENCE_KEYS.every(key => sameValue(a[key], b[key]));

// What a chat request may claim, read again from storage when it is sent: a tab that hasn't yet heard that
// another tab turned remembering or saved details off still sends them off.
export function consentForRequest(preferences, stored) {
  const remember = preferences.remember && stored.remember;
  return { remember, saveDetails: remember && preferences.saveDetails && stored.saveDetails };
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
