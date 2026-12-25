import { LIMITS, length } from "./records.js";

// Which chat messages can become moments. Only saved companion chats offer it (the caller checks that).

function plainText(message) {
  return (message?.from === "me" || message?.from === "bot") && !message.status && !message.crisis && !message.audio
    && !message.voice && typeof message.text === "string" && message.text.trim() !== "";
}

// A delivered text message in a saved companion chat. Not the greeting, notices, crisis support replies, voice
// notes, or messages still sending or that failed.
export const keepable = message => plainText(message) && message.id !== "welcome";

// The message the kept one answered: the nearest earlier message, if it came from the other side and is plain text.
export function answeredMessage(messages, message) {
  const index = messages.findIndex(item => item.id === message.id);
  const earlier = messages.slice(0, Math.max(index, 0)).findLast(item => item.from !== "system");
  return earlier && earlier.from !== message.from && plainText(earlier) && length(earlier.text) <= LIMITS.text ? earlier : null;
}
