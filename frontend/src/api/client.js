const API = import.meta.env?.VITE_API_URL ?? "http://localhost:8000";
export const SESSION_CHANGED = "saathi-session-changed";

async function request(path, { accountId, as = "json", ...options } = {}) {
  const headers = new Headers(options.headers);
  if (accountId) headers.set("X-Saathi-Account", accountId);
  const response = await fetch(`${API}${path}`, { ...options, headers, credentials: "include" });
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

export function getGroups(accountId, signal) {
  return request("/groups", { accountId, signal });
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
