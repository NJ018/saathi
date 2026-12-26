const API = import.meta.env?.VITE_API_URL ?? "http://localhost:8000";
export const SESSION_CHANGED = "saathi-session-changed";

async function request(path, { accountId, as = "json", ...options } = {}) {
  const headers = new Headers(options.headers);
  if (accountId) headers.set("X-Saathi-Account", accountId);
  const response = await fetch(`${API}${path}`, { credentials: "include", ...options, headers });
  if (!response.ok) {
    if (response.status === 401 && accountId) window.dispatchEvent(new Event(SESSION_CHANGED));
    const body = await response.json().catch(() => ({}));
    const message = typeof body.detail === "string" ? body.detail : `request failed (${response.status})`;
    const retryAfter = Number.parseInt(response.headers.get("Retry-After") ?? "", 10);
    throw Object.assign(new Error(message), {
      status: response.status,
      code: typeof body.code === "string" ? body.code : null,
      requestId: body.request_id ?? response.headers.get("X-Request-ID"),
      retryAfter: Number.isFinite(retryAfter) ? retryAfter : null,
      // Game conflicts (409) carry the latest match so the board can be redrawn.
      match: body.match && typeof body.match === "object" ? body.match : null,
      // Group Chats conflicts carry the latest group the same way.
      group: body.group && typeof body.group === "object" ? body.group : null,
      // Relax Together conflicts carry the latest session, or the session that is still open.
      session: body.session && typeof body.session === "object" ? body.session : null,
      // A story that isn't written in the language asked for lists the languages it has.
      languages: Array.isArray(body.languages) ? body.languages : null,
      // My Diary conflicts carry the cloud's version of the entry; a changed journal carries its settings.
      entry: body.entry && typeof body.entry === "object" ? body.entry : null,
      diarySettings: body.settings && typeof body.settings === "object" ? body.settings : null,
      limit: Number.isFinite(body.limit) ? body.limit : null,
      // Mood Insights conflicts carry the cloud's check-in; a changed mood history carries its settings.
      checkin: body.checkin && typeof body.checkin === "object" ? body.checkin : null,
      moodSettings: body.settings && typeof body.settings === "object" ? body.settings : null,
      // Saved details: a stale edit carries the current detail, a refused one its reason, a full limit its size.
      current: body.current && typeof body.current === "object" ? body.current : null,
      reason: typeof body.reason === "string" ? body.reason : null,
      max: Number.isFinite(body.max) ? body.max : null,
      // A sensitive action that needs a fresh email code says what the code is for.
      purpose: typeof body.purpose === "string" ? body.purpose : null,
      // A deleted or restarted conversation says which generation of its server context is current.
      contextGeneration: Number.isSafeInteger(body.context_generation) ? body.context_generation : null,
    });
  }
  return as === "blob" ? response.blob() : response.json();
}

function jsonRequest(method, data, accountId) {
  return { method, accountId, headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) };
}

export function getPersonas() {
  return request("/personas");
}

export async function getAccount() {
  try {
    return await request("/auth/me", { signal: AbortSignal.timeout(8000) });
  } catch (error) {
    if (error.status === 401) return null;
    throw error;
  }
}

export function requestCode(email) {
  return request("/auth/request-code", jsonRequest("POST", { email }));
}

export function verifyCode(email, code) {
  return request("/auth/verify-code", jsonRequest("POST", { email, code }));
}

export function signOut(accountId) {
  return request("/auth/logout", { method: "POST", accountId });
}

// Confirming a sensitive action with a fresh email code, and the account's sign-in sessions (S11, S12).
export function requestRecentCode(accountId, purpose) {
  return request("/auth/recent/request", jsonRequest("POST", { purpose }, accountId));
}

export function verifyRecentCode(accountId, purpose, code) {
  return request("/auth/recent/verify", jsonRequest("POST", { purpose, code }, accountId));
}

export function listSessions(accountId) {
  return request("/auth/sessions", { accountId, signal: AbortSignal.timeout(8000) });
}

export function revokeSession(accountId, id) {
  return request(`/auth/sessions/${encodeURIComponent(id)}`, { method: "DELETE", accountId });
}

export function revokeOtherSessions(accountId) {
  return request("/auth/sessions/revoke-others", { method: "POST", accountId });
}

export function signOutEverywhere(accountId) {
  return request("/auth/logout-all", { method: "POST", accountId });
}

// The account's server export (S16), one description and then one page of a category at a time.
export function exportDescription(accountId, signal) {
  return request("/account/export", { accountId, signal });
}

export function exportCategory(accountId, category, cursor, signal) {
  const query = cursor ? `?${new URLSearchParams({ cursor })}` : "";
  return request(`/account/export/${encodeURIComponent(category)}${query}`, { accountId, signal });
}

// Conversation context the server keeps for remembered chats: how much, deleting it, starting a chat again
// after its context was deleted (docs/SETTINGS_PRIVACY.md#conversation-generations).
export function getConversationContext(accountId, signal) {
  return request("/chat/conversations", { accountId, signal: signal ?? AbortSignal.timeout(8000) });
}

export function deleteConversationContext(accountId, body) {
  return request("/chat/conversations/delete", jsonRequest("POST", body, accountId));
}

export function restartConversation(accountId, persona, conversationId) {
  return request("/chat/conversations/restart", jsonRequest("POST", { persona, conversation_id: conversationId }, accountId));
}

// Deleting the account (docs/SETTINGS_PRIVACY.md#account-deletion). The status lookup sends no cookie: the
// account can't sign in any more, and the token the browser made is the only key to it.
export function getDeletionAvailability(accountId) {
  return request("/account/deletion", { accountId, signal: AbortSignal.timeout(8000) });
}

export function startAccountDeletion(accountId, confirmation, statusToken) {
  return request("/account/deletion", jsonRequest("POST", { confirmation, status_token: statusToken }, accountId));
}

export function getDeletionStatus(statusToken, signal) {
  return request("/account/deletion/status", { credentials: "omit", cache: "no-store", signal,
    headers: { "X-Saathi-Deletion-Token": statusToken } });
}

export function getProfile(accountId) {
  return request("/profile", { accountId, signal: AbortSignal.timeout(8000) });
}

export function saveProfile(accountId, profile) {
  return request("/profile", jsonRequest("PUT", profile, accountId));
}

export function sendText(payload, accountId, signal) {
  return request("/chat", { ...jsonRequest("POST", payload, accountId), signal });
}

export function sendVoice(blob, fields, accountId, signal) {
  const form = new FormData();
  const format = blob.type.split(";")[0].split("/")[1];
  const extension = ["mp4", "ogg", "wav", "webm"].includes(format) ? format : "webm";
  form.append("audio", blob, `note.${extension}`);
  for (const [key, value] of Object.entries(fields)) {
    if (value === undefined) continue;
    form.append(key, typeof value === "object" ? JSON.stringify(value) : String(value));
  }
  return request("/chat/voice", { method: "POST", body: form, accountId, signal });
}

export function getMemories(accountId, persona, signal) {
  return request(`/memories?persona=${encodeURIComponent(persona)}`, { accountId, signal });
}

export function forgetMemory(accountId, persona, memoryId) {
  const path = memoryId ? `/memories/${encodeURIComponent(memoryId)}` : "/memories";
  return request(path, jsonRequest("DELETE", { persona }, accountId));
}

export function setMemorySharing(accountId, persona, memoryId, shared) {
  return request(`/memories/${encodeURIComponent(memoryId)}/sharing`, jsonRequest("PUT", { persona, shared }, accountId));
}

// body: { persona, kind, quote, shared, keep_days }. Answers 201 with a new detail, or 200 with the same one.
export function createMemory(accountId, body) {
  return request("/memories", jsonRequest("POST", body, accountId));
}

// change: { version, quote?, kind?, shared?, keep_days? }, made against the version the user saw.
export function updateMemory(accountId, persona, memoryId, change) {
  return request(`/memories/${encodeURIComponent(memoryId)}`, jsonRequest("PATCH", { persona, ...change }, accountId));
}

export function getMemorySummary(accountId, signal) {
  return request("/memories/summary", { accountId, signal });
}

export function setMemoryPause(accountId, paused) {
  return request("/memories/settings", jsonRequest("PUT", { paused }, accountId));
}

export function forgetAllMemories(accountId) {
  return request("/memories/forget-all", jsonRequest("POST", { confirm: "forget-all" }, accountId));
}

export function exportMemories(accountId) {
  return request("/memories/export", { accountId });
}

export function getUsage(accountId, signal) {
  return request("/usage", { accountId, signal });
}

export function getGames(accountId, signal) {
  return request("/games", { accountId, signal });
}

export function getGameStats(accountId, game, signal) {
  return request(`/games/stats?game=${encodeURIComponent(game)}`, { accountId, signal });
}

export function getMatches(accountId, view, { game, limit = 5, cursor, signal } = {}) {
  const query = new URLSearchParams({ view, limit: String(limit) });
  if (game) query.set("game", game);
  if (cursor) query.set("cursor", cursor);
  return request(`/games/matches?${query}`, { accountId, signal });
}

export function createMatch(accountId, body, signal) {
  return request("/games/matches", { ...jsonRequest("POST", body, accountId), signal });
}

export function getMatch(accountId, matchId, signal) {
  return request(`/games/matches/${encodeURIComponent(matchId)}`, { accountId, signal });
}

export function deleteMatch(accountId, matchId, signal) {
  return request(`/games/matches/${encodeURIComponent(matchId)}`, { method: "DELETE", accountId, signal });
}

export function playMove(accountId, matchId, body, signal) {
  return request(`/games/matches/${encodeURIComponent(matchId)}/moves`, { ...jsonRequest("POST", body, accountId), signal });
}

export function companionMove(accountId, matchId, version, signal) {
  return request(`/games/matches/${encodeURIComponent(matchId)}/companion-move`,
    { ...jsonRequest("POST", { version }, accountId), signal });
}

// Truth or Dare: the next line a companion owes the game. The match comes back with it.
export function speakMatch(accountId, matchId, version, signal) {
  return request(`/games/matches/${encodeURIComponent(matchId)}/speak`,
    { ...jsonRequest("POST", { version }, accountId), signal });
}

// action: "pause", "resume" or "abandon".
export function changeMatch(accountId, matchId, action, signal) {
  return request(`/games/matches/${encodeURIComponent(matchId)}/${action}`, { method: "POST", accountId, signal });
}

export function restartMatch(accountId, matchId, body, signal) {
  return request(`/games/matches/${encodeURIComponent(matchId)}/restart`, { ...jsonRequest("POST", body, accountId), signal });
}

export function getPgn(accountId, matchId, signal) {
  return request(`/games/matches/${encodeURIComponent(matchId)}/pgn`, { accountId, signal });
}

export function sendTableChat(accountId, matchId, body, signal) {
  return request(`/games/matches/${encodeURIComponent(matchId)}/chat`, { ...jsonRequest("POST", body, accountId), signal });
}

// Group Chats. Only sendGroupMessage asks companions for anything; the rest read or change the group.
const groupPath = (groupId, rest = "") => `/groups/${encodeURIComponent(groupId)}${rest}`;

// Home passes `presets: false`: only rooms that already exist, and the four preset rooms aren't created.
export function getGroups(accountId, signal, { presets = true } = {}) {
  return request(presets ? "/groups" : "/groups?presets=false", { accountId, signal });
}

export function getGroup(accountId, groupId, signal) {
  return request(groupPath(groupId), { accountId, signal });
}

export function createGroup(accountId, body) {
  return request("/groups", jsonRequest("POST", body, accountId));
}

export function updateGroup(accountId, groupId, body) {
  return request(groupPath(groupId), jsonRequest("PATCH", body, accountId));
}

export function deleteGroup(accountId, groupId) {
  return request(groupPath(groupId), { method: "DELETE", accountId });
}

export function setGroupMembers(accountId, groupId, body) {
  return request(groupPath(groupId, "/members"), jsonRequest("PUT", body, accountId));
}

export function setGroupImage(accountId, groupId, file, revision) {
  const form = new FormData();
  form.append("image", file, file.name || "picture");
  form.append("revision", String(revision));
  return request(groupPath(groupId, "/image"), { method: "PUT", body: form, accountId });
}

export function removeGroupImage(accountId, groupId, revision) {
  return request(groupPath(groupId, `/image?revision=${revision}`), { method: "DELETE", accountId });
}

export function getGroupImage(accountId, groupId, signal) {
  return request(groupPath(groupId, "/image"), { accountId, signal, as: "blob" });
}

export function getGroupMessages(accountId, groupId, { cursor, limit = 50, signal } = {}) {
  const query = new URLSearchParams({ limit: String(limit) });
  if (cursor) query.set("cursor", cursor);
  return request(groupPath(groupId, `/messages?${query}`), { accountId, signal });
}

export function sendGroupMessage(accountId, groupId, body, signal) {
  return request(groupPath(groupId, "/messages"), { ...jsonRequest("POST", body, accountId), signal });
}

export function markGroupRead(accountId, groupId, seq) {
  return request(groupPath(groupId, "/read"), jsonRequest("POST", { seq }, accountId));
}

// body: { conversation, memories }
export function clearGroup(accountId, groupId, body) {
  return request(groupPath(groupId, "/clear"), jsonRequest("POST", body, accountId));
}

export function getGroupMemories(accountId, groupId, signal) {
  return request(groupPath(groupId, "/memories"), { accountId, signal });
}

export function deleteGroupMemory(accountId, groupId, memoryId) {
  return request(groupPath(groupId, `/memories/${encodeURIComponent(memoryId)}`), { method: "DELETE", accountId });
}

// Relax Together. Sessions, history and statistics never ask a model for anything; the server keeps the
// time, so these send what the user did and the version last seen, never elapsed times.
const relaxPath = (sessionId, rest = "") => `/relax/sessions/${encodeURIComponent(sessionId)}${rest}`;

export function getRelaxCatalog(accountId, signal) {
  return request("/relax/catalog", { accountId, signal });
}

export function getCurrentRelax(accountId, signal) {
  return request("/relax/sessions/current", { accountId, signal });
}

export function getRelaxSession(accountId, sessionId, signal) {
  return request(relaxPath(sessionId), { accountId, signal });
}

// body: { request_id, activity, environment, companion, language, config, start }
export function createRelaxSession(accountId, body) {
  return request("/relax/sessions", jsonRequest("POST", body, accountId));
}

export function relaxAction(accountId, sessionId, type, version) {
  return request(relaxPath(sessionId, "/actions"), jsonRequest("POST", { type, version }, accountId));
}

// body: { version, environment?, language?, sound?, bookmark?, step? }: nothing here touches the timer.
export function updateRelaxSession(accountId, sessionId, body) {
  return request(relaxPath(sessionId), jsonRequest("PATCH", body, accountId));
}

export function relaxEncouragement(accountId, sessionId, version) {
  return request(relaxPath(sessionId, "/encourage"), jsonRequest("POST", { version }, accountId));
}

export function deleteRelaxSession(accountId, sessionId) {
  return request(relaxPath(sessionId), { method: "DELETE", accountId });
}

export function getRelaxHistory(accountId, { cursor, limit = 20, signal } = {}) {
  const query = new URLSearchParams({ limit: String(limit) });
  if (cursor) query.set("cursor", cursor);
  return request(`/relax/sessions?${query}`, { accountId, signal });
}

export function deleteRelaxHistory(accountId) {
  return request("/relax/sessions", { method: "DELETE", accountId });
}

export function getRelaxStats(accountId, signal) {
  return request("/relax/stats", { accountId, signal });
}

// Bedtime stories. Reading and listing ask no model. Writing a story is one explicit request (the server
// asks a writer and a reviewer) and reading aloud is one explicit request by story ID; both draw on the
// account's daily allowance, and retrying with the same request ID never writes a second story.
const storyPath = storyId => `/relax/stories/${encodeURIComponent(storyId)}`;

export function getRelaxStories(accountId, signal) {
  return request("/relax/stories", { accountId, signal });
}

export function getRelaxStory(accountId, storyId, language, signal) {
  return request(`${storyPath(storyId)}?${new URLSearchParams({ language })}`, { accountId, signal });
}

export function writeRelaxStory(accountId, body) {
  return request("/relax/stories", jsonRequest("POST", body, accountId));
}

export function deleteRelaxStory(accountId, storyId) {
  return request(storyPath(storyId), { method: "DELETE", accountId });
}

export function narrateRelaxStory(accountId, { story, language, companion }) {
  return request("/relax/narration", jsonRequest("POST", { story, language, companion: companion || null }, accountId));
}

// Talking with the companion: Quiet Conversation, a gratitude reflection the user chose to share, or words
// of encouragement on request. Each is one budgeted chat turn; the server keeps none of it.
export function relaxTalk(accountId, sessionId, { message, turnId, history = [] }) {
  return request(relaxPath(sessionId, "/talk"), jsonRequest("POST", { message, turn_id: turnId, history }, accountId));
}

export function relaxWords(accountId, sessionId, turnId) {
  return request(relaxPath(sessionId, "/words"), jsonRequest("POST", { turn_id: turnId }, accountId));
}

// --- My Diary's cloud journal (docs/MY_DIARY.md) ---------------------------------------------------
// Only used once this device shows the cloud journal, or in Settings › My Diary. Search terms never leave
// the device: the web client filters the entries it has loaded.

export function getDiarySettings(accountId, signal) {
  return request("/diary/settings", { accountId, signal });
}

export function setDiaryCloud(accountId, enabled, consent = false) {
  return request("/diary/settings", jsonRequest("PUT", { enabled, consent }, accountId));
}

export function getDiaryEntries(accountId, { cursor, limit = 100, signal } = {}) {
  const query = new URLSearchParams({ limit: String(limit) });
  if (cursor) query.set("cursor", cursor);
  return request(`/diary/entries?${query}`, { accountId, signal });
}

// How many cloud entries each day of a month has (`YYYY-MM`). Counts only, never an entry's words.
export function getDiaryCalendar(accountId, month, signal) {
  return request(`/diary/calendar?${new URLSearchParams({ month })}`, { accountId, signal });
}

export function createDiaryEntry(accountId, body) {
  return request("/diary/entries", jsonRequest("POST", body, accountId));
}

export function updateDiaryEntry(accountId, entryId, body) {
  return request(`/diary/entries/${encodeURIComponent(entryId)}`, jsonRequest("PUT", body, accountId));
}

export function deleteDiaryEntry(accountId, entryId, version, generation) {
  const query = new URLSearchParams({ version: String(version), generation: String(generation) });
  return request(`/diary/entries/${encodeURIComponent(entryId)}?${query}`, { method: "DELETE", accountId });
}

export function deleteDiaryCloud(accountId, generation) {
  return request(`/diary/entries?generation=${generation}`, { method: "DELETE", accountId });
}

export function importDiaryEntries(accountId, body) {
  return request("/diary/import", jsonRequest("POST", body, accountId));
}

export function exportDiaryCloud(accountId) {
  return request("/diary/export", { accountId });
}

// One reply about an excerpt the user confirmed sharing. Temporary and text-only; the server keeps nothing.
export function discussDiary(accountId, { companion, excerpt, message, turnId, history = [] }, signal) {
  return request("/diary/discuss", { ...jsonRequest("POST", { companion, excerpt, message, turn_id: turnId, history }, accountId), signal });
}

// --- Mood Insights' cloud mood history (docs/MOOD_INSIGHTS.md) ----------------------------------------
// Only used once this device shows the cloud mood history, or in Settings › Mood Insights. Lists carry no
// notes: a note is fetched only when the user opens that check-in. Filters run on the device.

export function getMoodSettings(accountId, signal) {
  return request("/moods/settings", { accountId, signal });
}

export function setMoodCloud(accountId, enabled, consent = false) {
  return request("/moods/settings", jsonRequest("PUT", { enabled, consent }, accountId));
}

export function getMoodCheckins(accountId, { from, to, cursor, limit = 200, signal } = {}) {
  const query = new URLSearchParams({ from, to, limit: String(limit) });
  if (cursor) query.set("cursor", cursor);
  return request(`/moods/checkins?${query}`, { accountId, signal });
}

export function getMoodCheckin(accountId, checkinId, signal) {
  return request(`/moods/checkins/${encodeURIComponent(checkinId)}`, { accountId, signal });
}

export function createMoodCheckin(accountId, body) {
  return request("/moods/checkins", jsonRequest("POST", body, accountId));
}

export function updateMoodCheckin(accountId, checkinId, body) {
  return request(`/moods/checkins/${encodeURIComponent(checkinId)}`, jsonRequest("PATCH", body, accountId));
}

export function deleteMoodCheckin(accountId, checkinId, version, generation) {
  const query = new URLSearchParams({ version: String(version), generation: String(generation) });
  return request(`/moods/checkins/${encodeURIComponent(checkinId)}?${query}`, { method: "DELETE", accountId });
}

export function deleteMoodCloud(accountId, generation) {
  return request(`/moods/checkins?generation=${generation}`, { method: "DELETE", accountId });
}

export function importMoodCheckins(accountId, body) {
  return request("/moods/import", jsonRequest("POST", body, accountId));
}

export function exportMoodCloud(accountId) {
  return request("/moods/export", { accountId });
}

// One reply about a check-in the user chose to share: exactly the text they previewed. Temporary and
// text-only; the server reads no check-in and keeps nothing. Works whether or not the cloud history is on.
export function discussMood(accountId, { companion, excerpt, message, turnId, history = [] }, signal) {
  return request("/moods/discuss", { ...jsonRequest("POST", { companion, excerpt, message, turn_id: turnId, history }, accountId), signal });
}
