import { useEffect, useState } from "react";
import { getDeletionAvailability, getDeletionStatus, startAccountDeletion } from "../../api/client";
import { forgetStatusToken, keepStatusToken, leave, makeStatusToken, statusPage } from "../../lib/accountDeletion";
import { removeDeviceData } from "../../lib/deviceData";
import Dialog from "../Dialog";
import { useConfirmed } from "./ConfirmCode";
import { SettingsPanel } from "./SettingsPanels";

// Deleting the account (docs/SETTINGS_PRIVACY.md#account-deletion). The server says whether it can; the
// user confirms with a fresh single-use email code and by typing the confirmation. This browser makes the
// status token and keeps it in this tab before asking, so a deletion whose answer was lost can still be
// followed. Once it's accepted, this account's data leaves this browser and the tab opens the status page.
export default function DeleteAccount({ accountId, email }) {
  const [availability, setAvailability] = useState(null);
  const [loadError, setLoadError] = useState("");
  const [asking, setAsking] = useState(false);
  const [typed, setTyped] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  // The request may have arrived without an answer: the status page can tell.
  const [unsure, setUnsure] = useState(false);
  const [confirmed, confirmDialog] = useConfirmed();

  useEffect(() => {
    let current = true;
    getDeletionAvailability(accountId).then(value => { if (current) setAvailability(value); },
      issue => { if (current) setLoadError(issue.message); });
    return () => { current = false; };
  }, [accountId]);

  const phrase = availability?.confirmation ?? "delete my account";
  const matches = typed.trim().replace(/\s+/g, " ").toLowerCase() === phrase;

  function finish() {
    removeDeviceData(accountId);
    leave.to(statusPage());
  }

  // After a request whose answer never came: whether JoySide AI has it (true), certainly hasn't (false), or can't say.
  async function arrived(token) {
    try { await getDeletionStatus(token, AbortSignal.timeout(10_000)); return true; }
    catch (issue) { return issue.status === 404 ? false : null; }
  }

  async function remove() {
    if (busy || !matches) return;
    setBusy(true);
    setError("");
    setUnsure(false);
    const token = makeStatusToken();
    if (!keepStatusToken(token)) {
      setError("This browser wouldn’t keep the status of your request in this tab, so nothing was started. Allow this site to store data, then try again.");
      setBusy(false);
      return;
    }
    try {
      const started = await confirmed("delete_account", "delete your account", () => startAccountDeletion(accountId, typed, token));
      if (started === undefined) { forgetStatusToken(); return; }        // the code dialog was closed: nothing started
      finish();
    } catch (issue) {
      if (issue.status == null) {
        const known = await arrived(token);
        if (known) { finish(); return; }
        if (known === false) {
          forgetStatusToken();
          setError("JoySide AI didn’t get your request, so nothing was deleted. Check your connection and try again.");
        } else {
          setUnsure(true);
          setError("JoySide AI didn’t answer, so we can’t tell yet whether your request arrived. Open the status page to check before trying again.");
        }
        return;
      }
      forgetStatusToken();
      setError(issue.code === "deletion_started"
        ? "Deleting this account has already started, from another tab or device. Follow it with the status link saved there."
        : issue.message);
    } finally {
      setBusy(false);
    }
  }

  if (loadError) return <SettingsPanel title="Delete your account" icon="lock">
    <p className="settings-error" role="alert">Couldn’t check whether this server can delete accounts: {loadError}</p>
  </SettingsPanel>;
  if (!availability) return <SettingsPanel title="Delete your account" icon="lock"><p role="status">Checking…</p></SettingsPanel>;
  if (!availability.available) return <SettingsPanel title="Delete your account" icon="lock"
    description="Permanently delete your JoySide AI account and what JoySide AI’s server keeps for it.">
    <p className="settings-info">Deleting accounts isn’t switched on for this JoySide AI server yet: the people running it still have to set it up.
      Until then you can download your data above, delete what each feature keeps, and remove this account’s data from this browser.</p>
  </SettingsPanel>;

  return <SettingsPanel title="Delete your account" icon="lock" description="Permanently delete your JoySide AI account and what JoySide AI’s server keeps for it.">
    <div className="settings-option"><div><strong>Delete your account</strong>
      <p>Deletes your profile, saved details, conversation context, group chats, games, cloud diary and mood history, Relax Together
        records, sign-in sessions and usage records, then your sign-in. It can’t be undone.</p></div>
      <button className="button soft settings-action settings-danger" onClick={() => { setError(""); setTyped(""); setAsking(true); }}>Delete account</button></div>
    {error && !asking && <p className="settings-error" role="alert">{error}</p>}
    {asking && <Dialog title="Delete your account?" className="settings-confirm" onClose={() => { if (!busy) setAsking(false); }}>
      <p>This permanently deletes the JoySide AI account for {email} and everything JoySide AI’s server keeps for it, and signs you out everywhere.
        It can’t be stopped once it starts. Download your data first if you want a copy.</p>
      <p>Other browsers can’t sign in to remove their copies afterwards, so remove this account’s data from them first. Files you
        downloaded, and copies kept by the services JoySide AI uses for sign-in and replies, aren’t deleted. Database backups made before
        now may keep a copy until they expire; if one is restored, your deletion is applied again before JoySide AI reopens.</p>
      <form onSubmit={event => { event.preventDefault(); remove(); }}>
        <label className="setting-field">Type “{phrase}” to confirm
          <input value={typed} onChange={event => setTyped(event.target.value)} autoComplete="off" spellCheck={false}
            maxLength={64} disabled={busy} required/></label>
        <p className="settings-caption">We’ll email a code to {email} first.</p>
        {error && <p className="settings-error" role="alert">{error}</p>}
        <div className="settings-actions">
          <button className="button soft" type="button" disabled={busy} onClick={() => setAsking(false)}>Cancel</button>
          <button className="button soft settings-danger" type="submit" disabled={busy || !matches}>{busy ? "Deleting…" : "Delete my account"}</button>
          {unsure && <a className="button soft" href={statusPage()}>Open the status page</a>}
        </div>
      </form>
    </Dialog>}
    {confirmDialog(accountId, email)}
  </SettingsPanel>;
}
