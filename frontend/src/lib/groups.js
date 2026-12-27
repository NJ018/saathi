// Group Chats on the page: names, mentions, room previews, merging the server's messages, and pacing.
// The server decides who answers and saves every message; nothing here calls a model.
import { vary } from "./games/ludoPace.js";

// How replies to one message are paced on screen, in milliseconds. Presentation only: the server has
// already saved every reply, and the page only holds them back. Each goes up a while after the one
// before it, somewhere in `gap`, from its own number rather than Math.random.
export const GROUP_PACE = { gap: [900, 2200], recheck: 2500 };
export const replyDelay = seq => vary(GROUP_PACE.gap, seq);
// How often the page checks back while replies it didn't ask for here (another tab's, or its own from
// before a reload) are still being written.
export const recheckDelay = () => GROUP_PACE.recheck;

export const MAX_COMPANIONS = 6;
export const MIN_COMPANIONS = 2;
export const NAME_LIMIT = 48;
export const DESCRIPTION_LIMIT = 160;
export const MESSAGE_LIMIT = 2000;
export const IMAGE_BYTES = 512 * 1024;
export const IMAGE_TYPES = ["image/png", "image/jpeg", "image/webp"];

// A turn ID the server accepts: letters, digits, "-" and "_", 8 to 64 of them.
export function newTurnId(prefix = "turn") {
  return `${prefix}-${crypto.randomUUID()}`;
}

export function mentionHandle(member) {
  return member.name.split(/\s+/)[0];
}

export function mentionAtCaret(text, caret) {
  const match = text.slice(0, caret).match(/(?:^|[\s(])@([\p{L}\p{N}_-]*)$/u);
  if (!match) return null;
  const remaining = text.slice(caret).match(/^[\p{L}\p{N}_-]*/u)[0];
  return { start: caret - match[1].length - 1, end: caret + remaining.length, query: match[1].toLowerCase() };
}

// A group's members with their names and pictures. `roster` maps keys to every companion, including
// ones the account can no longer talk to, so they can be shown as unavailable rather than vanish.
export function membersOf(group, roster) {
  return group.members.map(member => {
    const character = roster.get(member.companion);
    return { key: member.companion, name: character?.name ?? "Companion", role: character?.role ?? "",
      image: character?.image, available: member.available, seesFrom: member.sees_from_seq };
  });
}

export function nameOf(key, roster) {
  return roster.get(key)?.name ?? "A companion";
}

export function joinNames(names) {
  if (names.length < 2) return names[0] ?? "";
  return `${names.slice(0, -1).join(", ")} and ${names.at(-1)}`;
}

// The line under a room's name in the list.
export function previewText(group, roster) {
  const last = group.last_message;
  if (!last) return group.description || `${group.members.length} companions`;
  if (last.sender === "safety") return "JoySide AI shared support resources";
  const who = last.sender === "user" ? "You" : nameOf(last.companion, roster).split(/\s+/)[0];
  return `${who}: ${last.text}`;
}

export function matchesSearch(group, query, roster) {
  const words = query.trim().toLowerCase();
  if (!words) return true;
  const text = [group.name, group.description, ...group.members.map(member => nameOf(member.companion, roster))]
    .join(" ").toLowerCase();
  return words.split(/\s+/).every(word => text.includes(word));
}

// The server's messages merged into what the page has, by ID, in message-number order. A message sent
// from this page is first shown under a local ID and replaced when the server's copy arrives.
// Tells this account's other tabs in the same browser that a group changed, so they ask the server again.
// A notice names the group and nothing else: no text, settings or members. Tabs signed in to another account
// listen on another channel, and a notice for a different account is ignored.
export function groupSignals(accountId, onNotice) {
  if (!accountId || typeof BroadcastChannel === "undefined") return { notify() {}, close() {} };
  const channel = new BroadcastChannel(`saathi-groups:${accountId}`);
  channel.onmessage = ({ data }) => {
    if (data?.account === accountId) onNotice(typeof data.group === "string" ? data.group : null);
  };
  return { notify: group => channel.postMessage({ account: accountId, group: group ?? null }), close: () => channel.close() };
}

export function mergeMessages(current, incoming) {
  const byId = new Map(current.map(message => [message.id, message]));
  for (const message of incoming) {
    if (message.sender === "user" && message.turn_id) {
      for (const [id, existing] of byId) if (existing.local && existing.turn_id === message.turn_id) byId.delete(id);
    }
    byId.set(message.id, message);
  }
  return [...byId.values()].sort((a, b) => (a.seq ?? Infinity) - (b.seq ?? Infinity));
}

const FAILURES = {
  no_reply: "The companions couldn’t answer this one.",
  reply_failed: "The companions couldn’t answer this one.",
  interrupted: "This message wasn’t answered.",
  usage_limit: "Today’s message limit is reached.",
  usage_limit_reached: "Today’s message limit is reached.",
  provider_error: "JoySide AI couldn’t reach the companions.",
  provider_timeout: "The companions took too long to answer.",
  busy: "Companions are busy right now. Try again in a moment.",
  ai_paused: "Companion replies are paused for now. Try again later.",
  members_changed: "The members changed before anyone replied.",
  settings_changed: "The settings changed before anyone replied.",
  memories_cleared: "Saved details changed before anyone replied.",
  conversation_cleared: "The conversation was cleared.",
  cancelled: "The group changed before anyone replied.",
  turn_cancelled: "The group changed before anyone replied.",
  network: "Couldn’t send. Check your connection.",
};

export function failureText(code) {
  return FAILURES[code] ?? "This message wasn’t sent.";
}

// What the user is told when a send is refused outright, rather than failing on its message.
export function sendErrorText(error) {
  if (error.code === "turn_in_progress") return "The companions are still answering your last message.";
  if (error.code === "too_many_generations") return "Your companions are answering in another group. Try again in a moment.";
  if (error.code === "not_enough_companions") return error.message;
  if (error.code === "rate_limited") return "That’s a lot of messages at once. Wait a moment and try again.";
  return "";
}

// Who is being waited on: the next reply held back for pacing, or anyone while the server works.
export function typingText(next, roster) {
  if (!next) return "Companions are replying…";
  if (next.sender === "safety") return "";
  return `${nameOf(next.companion, roster).split(/\s+/)[0]} is typing…`;
}

export function imageProblem(file) {
  if (!IMAGE_TYPES.includes(file.type)) return "Choose a PNG, JPEG or WebP picture.";
  if (file.size > IMAGE_BYTES) return "Choose a picture up to 512 KB.";
  return "";
}

// Whether a member list can be saved: two to six, at most one Partner, everyone allowed to be added.
export function membersProblem(keys, roster) {
  if (keys.length < MIN_COMPANIONS) return `Choose at least ${MIN_COMPANIONS} companions.`;
  if (keys.length > MAX_COMPANIONS) return `A group can have up to ${MAX_COMPANIONS} companions.`;
  if (keys.filter(key => roster.get(key)?.adultsOnly).length > 1) return "A group can include one Partner companion.";
  return "";
}
