// Helpers for one conversation turn: retry rules, friendly failures, interrupted
// turns after a reload, and the device-side history sent with temporary chats.

export const CLIENT_TIMEOUT_MS = 150_000;
export const SLOW_REPLY_MS = 15_000;
export const BUSY_RETRY_LIMIT = 10;
export const NETWORK_RETRY_DELAY_MS = 1_500;
const HISTORY_ITEMS = 12;
const HISTORY_ITEM_CHARS = 2_000;
const HISTORY_CHARS = 6_000;

export const INTERRUPTED = "This message wasn’t sent because the page closed or reloaded.";
export const VOICE_LOST = "This voice note wasn’t sent, and the recording isn’t available after reloading. Record it again.";

export function failureFor(error, { offline = false } = {}) {
  if (error?.reason === "cancelled") return { text: "You stopped waiting for this reply.", retryable: true };
  if (error?.reason === "timeout") return { text: "The reply is taking too long. Check your connection and try again.", retryable: true };
  const status = error?.status;
  if (status == null) {
    return { text: offline ? "You’re offline. Reconnect, then try again." : "Couldn’t reach JoySide AI. Check your connection and try again.", retryable: true };
  }
  if (error.code === "turn_in_progress") {
    return { text: "Your previous message is still being answered. Try again in a moment.", retryable: true };
  }
  if (error.code === "usage_limit_reached") return { text: error.message, retryable: false };
  // The server context of this chat was deleted (here, in another tab or on another device). Only the
  // user's choice starts it again, and nothing from this browser's copy is sent back.
  if (error.code === "conversation_deleted") {
    return { text: "This chat’s context on JoySide AI’s server was deleted. Start fresh to keep talking: the companion won’t remember what came before.",
      retryable: true, restart: true };
  }
  if (error.code === "conversation_outdated") {
    return { text: "This chat was started fresh in another tab or on another device. Retry to carry on from there.", retryable: true };
  }
  if (status === 429) {
    return { text: error.retryAfter ? `Too many messages at once. Try again in ${error.retryAfter} seconds.`
      : "Too many messages at once. Wait a moment and try again.", retryable: true };
  }
  if (status === 401) return { text: "Your session ended. Sign in again to continue.", retryable: false };
  const readable = error.message && !/^request failed \(\d+\)$/.test(error.message) ? error.message : "";
  if (status >= 500) return { text: readable || "JoySide AI couldn’t reply just now. Try again.", retryable: true };
  return { text: readable || "This message couldn’t be sent.", retryable: false };
}

// Automatic retries: a busy conversation (409) is retried after Retry-After; a
// network failure is retried once. Everything else waits for the user.
export function automaticRetry(error, { busyAttempts, networkRetried }) {
  if (error?.code === "turn_in_progress" && busyAttempts < BUSY_RETRY_LIMIT) {
    return { kind: "busy", delay: Math.min(Math.max(error.retryAfter ?? 2, 1), 10) * 1000 };
  }
  if (error?.status == null && !error?.reason && !networkRetried) return { kind: "network", delay: NETWORK_RETRY_DELAY_MS };
  return null;
}

export function abortError(reason) {
  return Object.assign(new Error("The request was stopped."), { name: "AbortError", reason });
}

// Settle as soon as the signal aborts, even if the underlying request ignores it.
export function abortable(promise, signal) {
  if (signal.aborted) return Promise.reject(abortError(signal.reason));
  return new Promise((resolve, reject) => {
    const stop = () => reject(abortError(signal.reason));
    signal.addEventListener("abort", stop, { once: true });
    promise.then(resolve, reject).finally(() => signal.removeEventListener("abort", stop));
  });
}

export function sleep(milliseconds, signal) {
  return abortable(new Promise(resolve => setTimeout(resolve, milliseconds)), signal);
}

export function isOffline() {
  return globalThis.navigator?.onLine === false;
}

export function whenOnline(signal) {
  if (!isOffline()) return Promise.resolve();
  return abortable(new Promise(resolve => window.addEventListener("online", resolve, { once: true })), signal);
}

// Turns still marked "sending" when the page closed never received a reply here.
// Text turns keep their id, so retrying recovers a reply the server already made.
export function restoreTurnStatus(message) {
  if (message.from !== "me" || !message.status) return message;
  const { status, failure, ...rest } = message;
  if (status === "sending") {
    return { ...rest, status: "failed", failure: message.voice
      ? { text: VOICE_LOST, retryable: false } : { text: INTERRUPTED, retryable: Boolean(message.turnId) } };
  }
  if (status === "failed") {
    const text = typeof failure?.text === "string" && failure.text ? failure.text : INTERRUPTED;
    const retryable = failure?.retryable === true && Boolean(message.turnId);
    return { ...rest, status, failure: { text, retryable, ...(retryable && failure.restart === true ? { restart: true } : {}) } };
  }
  return rest;
}

// Earlier turns of a temporary chat, for the server's context. Failed, pending and
// system messages are left out; newest turns win when the budget is tight.
export function conversationHistory(messages, beforeId) {
  const end = beforeId ? messages.findIndex(message => message.id === beforeId) : -1;
  const earlier = (end === -1 ? messages : messages.slice(0, end))
    .filter(message => (message.from === "me" || message.from === "bot") && !message.status
      && typeof message.text === "string" && message.text.trim());
  const history = [];
  let used = 0;
  for (const message of earlier.reverse()) {
    const text = message.text.trim().slice(0, HISTORY_ITEM_CHARS);
    if (history.length >= HISTORY_ITEMS || used + text.length > HISTORY_CHARS) break;
    history.unshift({ role: message.from === "me" ? "user" : "assistant", text });
    used += text.length;
  }
  return history;
}

// Place a reply after its message. A fresh reply to a retried older message moves
// that message to the end, where the conversation now continues; a reply the
// server had already given stays beside the original message.
export function placeReply(messages, sentId, sent, replies, { replayed = false } = {}) {
  const index = messages.findIndex(message => message.id === sentId);
  if (index === -1) return [...messages, sent, ...replies];
  if (replayed || index === messages.length - 1) {
    return [...messages.slice(0, index), sent, ...replies, ...messages.slice(index + 1)];
  }
  return [...messages.slice(0, index), ...messages.slice(index + 1), sent, ...replies];
}
