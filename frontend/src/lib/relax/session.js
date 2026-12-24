// Relax Together in this browser: notices between tabs, settings kept on this device, and saving a
// gratitude reflection to My Diary. Reflections, focus intentions and conversations stay here; none of
// them is ever sent with a session.
import { localDay } from "../dates.js";
import { readJournal, saveLocalEntry } from "../journal/local.js";
import { readStored, writeStored } from "../state.js";

// Tells this account's other tabs that a Relax session changed, so they ask the server again. A notice
// names the session and nothing else. `audio` notices say which tab is playing sound, so two tabs never
// play at once.
export function relaxSignals(accountId, onNotice) {
  if (!accountId || typeof BroadcastChannel === "undefined") return { notify() {}, playing() {}, close() {} };
  const channel = new BroadcastChannel(`saathi-relax:${accountId}`);
  const tab = Math.random().toString(36).slice(2);
  channel.onmessage = ({ data }) => {
    if (data?.account !== accountId || data.tab === tab) return;
    if (data.kind === "session") onNotice({ kind: "session", session: typeof data.session === "string" ? data.session : null });
    if (data.kind === "audio") onNotice({ kind: "audio" });
  };
  const post = fields => channel.postMessage({ account: accountId, tab, ...fields });
  return {
    notify: session => post({ kind: "session", session: session ?? null }),
    playing: () => post({ kind: "audio" }),
    close: () => channel.close(),
  };
}

const MAX_SEEN = 10;

export const relaxKey = accountId => `saathi_relax:${accountId}`;

export function readRelaxLocal(accountId) {
  const value = readStored(relaxKey(accountId), {});
  const volume = Number.isFinite(value?.volume) ? Math.min(1, Math.max(0, value.volume)) : 0.6;
  const intentions = value?.intentions && typeof value.intentions === "object" ? value.intentions : {};
  const seen = value?.seen && typeof value.seen === "object" ? value.seen : {};
  return { volume, muted: value?.muted === true, intentions, seen, last: typeof value?.last === "string" ? value.last : null };
}

export function writeRelaxLocal(accountId, fields) {
  const next = { ...readRelaxLocal(accountId), ...fields };
  // Only the latest few sessions' encouragement numbers are worth keeping.
  next.seen = Object.fromEntries(Object.entries(next.seen).slice(-MAX_SEEN));
  return writeStored(relaxKey(accountId), next) ? next : null;
}

export function intentionFor(accountId, sessionId) {
  const text = readRelaxLocal(accountId).intentions[sessionId];
  return typeof text === "string" ? text : "";
}

// A focus intention lives here only while its session is unfinished. Each account has its own key, and
// an account only ever reads its own. The page forgets an intention as soon as it learns the session
// finished, was discarded or deleted, and keeps only the open session's when the server says which that is.
// A session forgotten on this page stays forgotten, so a save still waiting to run can't bring it back.
const forgotten = new Set();

export function forgetIntention(accountId, sessionId) {
  forgotten.add(`${accountId}:${sessionId}`);
  const { intentions } = readRelaxLocal(accountId);
  if (!(sessionId in intentions)) return;
  writeRelaxLocal(accountId, { intentions: Object.fromEntries(Object.entries(intentions).filter(([id]) => id !== sessionId)) });
}

export function keepOnlyIntention(accountId, openSessionId) {
  const { intentions } = readRelaxLocal(accountId);
  const kept = Object.fromEntries(Object.entries(intentions).filter(([id]) => id === openSessionId));
  if (Object.keys(kept).length !== Object.keys(intentions).length) writeRelaxLocal(accountId, { intentions: kept });
}

export function saveIntention(accountId, sessionId, text) {
  if (forgotten.has(`${accountId}:${sessionId}`)) return false;
  const { intentions } = readRelaxLocal(accountId);
  const rest = Object.fromEntries(Object.entries(intentions).filter(([id]) => id !== sessionId));
  return Boolean(writeRelaxLocal(accountId, { intentions: text.trim() ? { ...rest, [sessionId]: text.trim().slice(0, 200) } : rest }));
}

// Whether the companion line numbered `seq` in this session has been shown already (in any tab).
export function seenLine(accountId, sessionId, seq) {
  return (readRelaxLocal(accountId).seen[sessionId] ?? 0) >= seq;
}

export function markSeen(accountId, sessionId, seq) {
  const { seen } = readRelaxLocal(accountId);
  if ((seen[sessionId] ?? 0) >= seq) return;
  const rest = Object.fromEntries(Object.entries(seen).filter(([id]) => id !== sessionId));
  writeRelaxLocal(accountId, { seen: { ...rest, [sessionId]: seq } });
}

// Saves a reflection as a gratitude entry in My Diary, on this device only, through the same journal store
// My Diary uses. `entryId` is chosen once per reflection, so saving again after an edit updates the same
// entry instead of adding another. The text is kept exactly as written; an entry edited in My Diary keeps
// its title, date, mood and other tags.
export function saveReflection(accountId, { entryId, prompt, body, now = new Date() }) {
  const journal = readJournal(accountId);
  if (journal.status !== "ready") return null;
  const existing = journal.entries.find(entry => entry.id === entryId);
  const fields = existing ? { body, tags: [...new Set([...existing.tags, "gratitude"])] }
    : { title: (prompt ?? "").slice(0, 120), body, day: localDay(now), mood: "", tags: ["gratitude"] };
  const saved = saveLocalEntry(accountId, { id: entryId, fields, base: existing ? existing.updatedAt : null, now: now.getTime() });
  return saved.entry ?? null;
}

export const newRequestId = () => crypto.randomUUID();

// What went wrong, in words someone can act on.
export function relaxErrorText(error) {
  const known = {
    session_open: "Another Relax Together session is still open. Resume it or end it first.",
    version_conflict: "This session changed in another tab. It now shows the latest.",
    session_finished: "This session has already finished.",
    session_not_found: "This session has ended or was deleted.",
    companion_unavailable: "That companion isn't available for this account.",
    language_unavailable: "This isn't available in that language yet.",
    story_unavailable: "This story is no longer available.",
    script_unavailable: "That relaxation isn't available.",
    invalid_settings: "Those settings aren't allowed. Please adjust them.",
    rate_limited: "Too many changes at once. Please wait a moment.",
  };
  if (error?.code && known[error.code]) return known[error.code];
  // A daily allowance (usage_limit_reached) explains itself; only request bursts get the generic text.
  if (error?.status === 429 && !error.code) return known.rate_limited;
  if (error instanceof TypeError) return "You seem to be offline. Your session is safe and will catch up when you're back.";
  return error?.message || "Something went wrong. Please try again.";
}
