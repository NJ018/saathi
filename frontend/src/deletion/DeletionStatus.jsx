import { useCallback, useEffect, useState } from "react";
import { getDeletionStatus } from "../api/client";
import { forgetStatusToken, readStatusToken, statusLink, takeTokenFromFragment } from "../lib/accountDeletion";

const STEPS = {
  received: "We’ve received your request. Your account is closed, and no one can sign in to it.",
  erasing: "Deleting what JoySide AI’s server keeps for your account.",
  signing_in: "Removing your sign-in from the service JoySide AI uses for sign-in.",
  finishing: "Finishing up.",
};
const CHECK_EVERY_MS = 60_000;

const when = iso => new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });

// Following an account deletion, signed out (docs/SETTINGS_PRIVACY.md#following-a-deletion). The token comes
// from this tab's storage or a saved status link, and is sent only in a header to JoySide AI's own server.
export default function DeletionStatus() {
  const [token, setToken] = useState(() => takeTokenFromFragment() ?? readStatusToken());
  const [status, setStatus] = useState(null);
  const [error, setError] = useState("");
  const [checking, setChecking] = useState(false);
  const [copied, setCopied] = useState("");

  const check = useCallback(async () => {
    if (!token) return;
    setChecking(true);
    try {
      setStatus(await getDeletionStatus(token, AbortSignal.timeout(10_000)));
      setError("");
    } catch (issue) {
      if (issue.status === 404) { setStatus(null); setError("This status link isn’t valid, or has expired."); }
      else if (issue.status === 429) setError(issue.retryAfter ? `Checked too often. Try again in ${issue.retryAfter} seconds.` : "Checked too often. Try again later.");
      else setError(issue.status ? "JoySide AI couldn’t look this up just now. Try again." : "Couldn’t reach JoySide AI. Check your connection and try again.");
    } finally {
      setChecking(false);
    }
  }, [token]);

  useEffect(() => { check(); }, [check]);
  useEffect(() => {
    if (status?.state !== "in_progress") return;
    const timer = setInterval(() => { if (document.visibilityState === "visible") check(); }, CHECK_EVERY_MS);
    return () => clearInterval(timer);
  }, [status?.state, check]);

  async function copy() {
    try { await navigator.clipboard.writeText(statusLink(token)); setCopied("Link copied."); }
    catch { setCopied("This browser didn’t allow copying. Select the link and copy it yourself."); }
  }

  function forget() {
    forgetStatusToken();
    setToken(null);
    setStatus(null);
    setError("");
  }

  const done = status?.state === "completed";
  return <main className="deletion-page">
    <section className="deletion-card" aria-labelledby="deletion-heading" aria-busy={checking}>
      <p className="deletion-brand">JoySide AI</p>
      <h1 id="deletion-heading">{done ? "Your account was deleted" : "Deleting your account"}</h1>
      {!token && <p>There’s no account deletion to follow in this tab. Open the status link you saved when you asked for it.</p>}
      {token && !status && !error && <p role="status">Checking…</p>}
      {status && !done && <>
        <p role="status">{STEPS[status.step] ?? STEPS.received}</p>
        <p className="deletion-note">Asked for on {when(status.requested_at)}. This usually takes a few minutes. If a service JoySide AI
          uses isn’t answering, it takes longer: JoySide AI keeps trying, and your account stays closed meanwhile.</p>
      </>}
      {done && <>
        <p role="status">Deleted on {when(status.completed_at)}. JoySide AI’s server no longer keeps your account, its conversations or
          anything saved for it, and your sign-in was removed.</p>
        <p className="deletion-note">Backups of JoySide AI’s database made before your request may hold a copy until they expire. If one is
          ever restored, your deletion is applied again before JoySide AI reopens. Copies in other browsers and files you downloaded are
          yours to remove.{status.available_until ? ` This status can be checked until ${when(status.available_until)}.` : ""}</p>
      </>}
      {error && <p className="deletion-error" role="alert">{error}</p>}
      {token && !done && status && <div className="deletion-link">
        <label htmlFor="deletion-link">Save this link to check later, from another tab or device. It shows only how this deletion is going.</label>
        <div><input id="deletion-link" readOnly value={statusLink(token)} onFocus={event => event.target.select()}/>
          <button type="button" onClick={copy}>Copy</button></div>
        {copied && <p role="status">{copied}</p>}
      </div>}
      <div className="deletion-actions">
        {token && <button type="button" disabled={checking} onClick={check}>{checking ? "Checking…" : "Check again"}</button>}
        {token && <button type="button" className="quiet" onClick={forget}>Forget this status in this tab</button>}
        <a href={import.meta.env?.BASE_URL ?? "/"}>Go to JoySide AI</a>
      </div>
    </section>
  </main>;
}
