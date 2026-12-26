// The status token for following an account deletion (docs/SETTINGS_PRIVACY.md#following-a-deletion). It is
// 32 random bytes made in this browser; the server keeps only their SHA-256. It goes into this tab's
// sessionStorage before the request is sent, so a deletion whose response never arrived can still be
// followed, and never into localStorage or a cookie. A status link carries it in the URL fragment, which
// browsers don't send to any server; the status page moves it into storage and off the address at once.
export const STATUS_KEY = "saathi_deletion_status";
const TOKEN = /^[A-Za-z0-9_-]{43}$/;

export function makeStatusToken(source = globalThis.crypto) {
  const bytes = source.getRandomValues(new Uint8Array(32));
  return btoa(String.fromCharCode(...bytes)).replaceAll("+", "-").replaceAll("/", "_").replace(/=+$/, "");
}

export const validToken = token => typeof token === "string" && TOKEN.test(token);

// Whether the token is kept: deletion isn't started unless it is.
export function keepStatusToken(token, storage = globalThis.sessionStorage) {
  try {
    storage.setItem(STATUS_KEY, token);
    return storage.getItem(STATUS_KEY) === token;
  } catch { return false; }
}

export function readStatusToken(storage = globalThis.sessionStorage) {
  try {
    const token = storage.getItem(STATUS_KEY);
    return validToken(token) ? token : null;
  } catch { return null; }
}

export function forgetStatusToken(storage = globalThis.sessionStorage) {
  try { storage.removeItem(STATUS_KEY); } catch { /* nothing kept */ }
}

// Any fragment on the status page is removed from the address and this history entry, whatever it holds.
export function takeTokenFromFragment(location = globalThis.window?.location, history = globalThis.window?.history,
  storage = globalThis.sessionStorage) {
  if (!location.hash) return null;
  const match = /^#token=([A-Za-z0-9_-]{43})$/.exec(location.hash);
  history.replaceState(null, "", location.pathname + location.search);
  if (!match) return null;
  keepStatusToken(match[1], storage);
  return match[1];
}

export const statusPage = (base = import.meta.env?.BASE_URL ?? "/") => `${base}deletion-status.html`;

export const statusLink = (token, origin = globalThis.window?.location.origin, base) => `${origin}${statusPage(base)}#token=${token}`;

// Leaving for the status page is a full page load, so nothing this tab held for the account stays in memory.
// Tests replace it.
export const leave = { to: href => globalThis.window.location.assign(href) };
