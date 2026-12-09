const API = import.meta.env?.VITE_API_URL ?? "http://localhost:8000";
export const SESSION_CHANGED = "saathi-session-changed";

async function request(path, { accountId, ...options } = {}) {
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
    });
  }
  return response.json();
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
