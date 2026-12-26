// Saved chats on this device. `saathi_chats:<account-id>` keeps its array format. Deletions are recorded
// beside it, in `saathi_chats_deleted:<account-id>`, so a tab that hasn't caught up or a reply that arrives
// late can't bring back what this browser deleted (docs/SETTINGS_PRIVACY.md#cross-tab-preferences-and-chats-s1-s2).
//
// Browsers don't make localStorage transactional across tabs: a tab can read a list another tab has already
// replaced. So no tab replaces the stored list with its own copy. Every write and every refresh merges by
// conversation and message ID, the copy of a message that changed last wins, and deletions are applied each
// time. A lost race can leave a status change or a message out until the tab that has it writes again; it
// can't keep anything deleted.
import { readStored } from "./state.js";
import { restoreTurnStatus } from "./turns.js";
import { assertWritable } from "./deviceData.js";

export const chatsKey = accountId => `saathi_chats:${accountId}`;
export const deletionsKey = accountId => `saathi_chats_deleted:${accountId}`;
const MARKER_DAYS = 180;
const MARKER_LIMIT = 500;
const DAY = 86_400_000;
// The greeting a new chat starts with. It has no time of its own, so a clear can't date it.
const GREETING_ID = "welcome";

const isChat = chat => chat && typeof chat.id === "string" && typeof chat.personaKey === "string" && Array.isArray(chat.messages);
const isMessage = message => message && ["me", "bot", "system"].includes(message.from) && typeof message.text === "string";

// The stored chats as another tab left them. Unlike loading after a reload, a message still "sending" stays
// so: that tab may still be waiting for its reply.
export function readChats(accountId, storage = globalThis.localStorage) {
  const value = readStored(chatsKey(accountId), [], storage);
  if (!Array.isArray(value)) return [];
  return value.filter(isChat).map(chat => ({ ...chat, messages: chat.messages.filter(isMessage) }));
}

// After a reload nothing here is waiting any more, so unfinished turns become failed ones (lib/turns.js).
export function loadSavedChats(accountId, storage = globalThis.localStorage) {
  const chats = readChats(accountId, storage).map(chat => ({ ...chat, messages: chat.messages.map(restoreTurnStatus) }));
  return applyDeletions(chats, readDeletions(accountId, storage));
}

// Write the list unless it is already stored as it is. Returns false if the browser refused.
export function writeChats(accountId, chats, storage = globalThis.localStorage) {
  try {
    const text = JSON.stringify(chats);
    assertWritable(chatsKey(accountId), storage);
    if (storage.getItem(chatsKey(accountId)) !== text) storage.setItem(chatsKey(accountId), text);
    return true;
  } catch { return false; }
}

// `generation` goes up each time every saved chat is cleared, at `clearedAt`. `chats` and `messages` map a
// deleted conversation's or message's ID to when it was deleted.
export function readDeletions(accountId, storage = globalThis.localStorage) {
  const value = readStored(deletionsKey(accountId), {}, storage);
  return {
    generation: Number.isSafeInteger(value?.generation) && value.generation > 0 ? value.generation : 0,
    clearedAt: Number.isFinite(value?.clearedAt) ? value.clearedAt : 0,
    chats: times(value?.chats),
    messages: times(value?.messages),
  };
}

function times(value) {
  const result = {};
  if (value && typeof value === "object") for (const [id, at] of Object.entries(value)) if (Number.isFinite(at)) result[id] = at;
  return result;
}

// Keep recent deletions only: a tab or reply older than this can't still be waiting.
function recent(entries, now) {
  return Object.fromEntries(Object.entries(entries).filter(([, at]) => at > now - MARKER_DAYS * DAY)
    .sort((a, b) => b[1] - a[1]).slice(0, MARKER_LIMIT));
}

// Record deleted conversations or messages, or that every saved chat was cleared. Returns the new record, or
// null if the browser refused the write (and then nothing may be removed).
export function recordDeletion(accountId, { chats = [], messages = [], all = false, now = Date.now() } = {},
  storage = globalThis.localStorage) {
  const current = readDeletions(accountId, storage);
  const next = {
    generation: current.generation + (all ? 1 : 0),
    clearedAt: all ? Math.max(now, current.clearedAt) : current.clearedAt,
    chats: recent({ ...current.chats, ...Object.fromEntries(chats.map(id => [id, now])) }, now),
    messages: recent({ ...current.messages, ...Object.fromEntries(messages.map(id => [id, now])) }, now),
  };
  try { assertWritable(deletionsKey(accountId), storage); storage.setItem(deletionsKey(accountId), JSON.stringify(next)); return next; }
  catch { return null; }
}

// Chats without deleted conversations or messages, and without anything from before the last clear. A
// conversation continued after the clear in a tab that hadn't heard of it keeps only the newer messages, and
// goes if none of them is the user's.
export function applyDeletions(chats, deletions) {
  return chats.flatMap(chat => {
    if (Object.hasOwn(deletions.chats, chat.id)) return [];
    const messages = chat.messages.filter(message => !Object.hasOwn(deletions.messages, message.id)
      && (!deletions.clearedAt || message.id === GREETING_ID || (message.createdAt ?? 0) > deletions.clearedAt));
    if (deletions.clearedAt && !messages.some(message => message.from === "me")) return [];
    return [messages.length === chat.messages.length ? chat : { ...chat, messages }];
  });
}

const changedAt = message => message.changedAt ?? message.createdAt ?? 0;

// One conversation from this tab's copy and the stored one. A message in both is the copy that changed last
// (this tab's on a tie); a message only in the stored copy goes after the message it followed. Returns this
// tab's copy itself when the stored one adds nothing.
function mergeChat(stored, mine) {
  const storedById = new Map(stored.messages.map(message => [message.id, message]));
  const mineIds = new Set(mine.messages.map(message => message.id));
  let newer = false;
  const messages = mine.messages.map(message => {
    const other = storedById.get(message.id);
    if (other && changedAt(other) > changedAt(message)) { newer = true; return other; }
    return message;
  });
  let added = false;
  stored.messages.forEach((message, index) => {
    if (mineIds.has(message.id)) return;
    added = true;
    const before = stored.messages.slice(0, index).findLast(item => messages.some(kept => kept.id === item.id));
    messages.splice(before ? messages.findIndex(kept => kept.id === before.id) + 1 : 0, 0, message);
  });
  const storedLacks = mine.messages.some(message => !storedById.has(message.id));
  // Reading a conversation is the newest thing that can happen to the messages both copies have, so it wins;
  // a new message keeps the conversation unread in the copy that brought it.
  const unread = Boolean((mine.unread && stored.unread) || (added && stored.unread) || (storedLacks && mine.unread));
  // The server context's generation only goes up (a tab started the chat fresh), so the higher one is current.
  const generation = Math.max(contextGeneration(mine), contextGeneration(stored));
  const laterGeneration = generation > contextGeneration(mine);
  if (!newer && !added && !laterGeneration && unread === Boolean(mine.unread)) return mine;
  return { ...mine, messages, unread, updatedAt: Math.max(mine.updatedAt ?? 0, stored.updatedAt ?? 0),
    ...(generation > 1 ? { contextGeneration: generation } : {}) };
}

// The generation of a chat's server context it last heard of. Chats saved before generations existed are on 1.
export const contextGeneration = chat => Number.isSafeInteger(chat?.contextGeneration) && chat.contextGeneration > 0
  ? chat.contextGeneration : 1;

// This tab's chats with what other tabs stored, minus deletions: this tab's conversations in its order, then
// conversations only another tab has. Returns `mine` itself when nothing changes.
export function mergeChats(stored, mine, deletions) {
  const storedById = new Map(stored.map(chat => [chat.id, chat]));
  const mineIds = new Set(mine.map(chat => chat.id));
  const merged = [...mine.map(chat => storedById.has(chat.id) ? mergeChat(storedById.get(chat.id), chat) : chat),
    ...stored.filter(chat => !mineIds.has(chat.id))];
  const result = applyDeletions(merged, deletions);
  return sameChats(result, mine) ? mine : result;
}

export const sameChats = (a, b) => a.length === b.length && a.every((chat, index) => chat === b[index]);
