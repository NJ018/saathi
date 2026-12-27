import { useCallback, useEffect, useState } from "react";
import { listSessions, revokeOtherSessions, revokeSession, signOutEverywhere } from "../../api/client";
import { useConfirmed } from "./ConfirmCode";
import { SettingsPanel } from "./SettingsPanels";

function when(value) {
  if (!value) return "unknown";
  const date = new Date(value);
  return Number.isFinite(date.getTime()) ? date.toLocaleString([], { dateStyle: "medium", timeStyle: "short" }) : "unknown";
}

// Where this account is signed in. Ending another session, or every session, needs a fresh email code.
// Sessions from before JoySide AI kept these details show their start and browser as unknown.
export default function AccountSessions({ accountId, email, onSignedOut }) {
  const [sessions, setSessions] = useState(null);
  const [loadError, setLoadError] = useState("");
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");
  const [error, setError] = useState("");
  const [confirmed, confirmDialog] = useConfirmed();

  const load = useCallback(async () => {
    setLoadError("");
    try { setSessions((await listSessions(accountId)).sessions); }
    catch (issue) { setLoadError(issue.message); }
  }, [accountId]);

  useEffect(() => { load(); }, [load]);

  async function act(action, run, done) {
    if (busy) return;
    setBusy(true);
    setError("");
    setStatus("");
    try {
      const result = await confirmed("sessions", action, run);
      if (result !== undefined) await done(result);
    } catch (issue) {
      setError(issue.message);
    } finally {
      setBusy(false);
    }
  }

  const others = sessions?.filter(item => !item.current) ?? [];
  return <SettingsPanel title="Where you’re signed in" icon="lock" description="Browsers and devices signed in to this account.">
    {loadError && <p className="settings-error" role="alert">{loadError} <button className="text-button" onClick={load}>Try again</button></p>}
    {!sessions && !loadError && <p role="status">Loading sessions…</p>}
    {sessions && <ul className="settings-sessions">
      {sessions.map(item => <li key={item.id} className="settings-option">
        <div><strong>{item.current ? "This browser" : item.client || "Another browser"}{item.current && item.client ? ` · ${item.client}` : ""}</strong>
          <p>Signed in: {when(item.created_at)} · Last active: {when(item.last_seen_at)}</p></div>
        {!item.current && <button className="button soft settings-action settings-danger" disabled={busy}
          aria-label={`Sign out ${item.client || "another browser"}, last active ${when(item.last_seen_at)}`}
          onClick={() => act("sign out that session", () => revokeSession(accountId, item.id), async () => {
            setStatus("That session was signed out.");
            await load();
          })}>Sign out</button>}
      </li>)}
    </ul>}
    <div className="settings-actions">
      <button className="button soft settings-action" disabled={busy || !others.length}
        onClick={() => act("sign out your other sessions", () => revokeOtherSessions(accountId), async ({ revoked }) => {
          setStatus(revoked === 1 ? "1 other session was signed out." : `${revoked} other sessions were signed out.`);
          await load();
        })}>Sign out other sessions</button>
      <button className="button soft settings-action settings-danger" disabled={busy || !sessions}
        onClick={() => act("sign out everywhere", () => signOutEverywhere(accountId), async () => onSignedOut())}>Sign out everywhere</button>
    </div>
    <p className="settings-caption">A signed-out browser can’t reach your account again without a new sign-in code. Anything it already saved on that device stays there until it’s cleared.</p>
    {status && <p className="settings-saved" role="status">{status}</p>}
    {error && <p className="settings-error" role="alert">{error}</p>}
    {confirmDialog(accountId, email)}
  </SettingsPanel>;
}
