import { useCallback, useEffect, useState } from "react";
import { deleteConversationContext, getConversationContext } from "../../api/client";
import Dialog from "../Dialog";
import { useConfirmed } from "./ConfirmCode";
import { SettingsPanel } from "./SettingsPanels";

const conversations = count => `${count} ${count === 1 ? "conversation" : "conversations"}`;

// The conversation context JoySide AI's server keeps for remembered chats, by companion, and deleting it
// (docs/SETTINGS_PRIVACY.md#conversation-generations). Chats saved in this browser and saved details are
// separate. A deleted chat's next message asks the user to start fresh; nothing is sent back from here.
// Deleting needs a fresh email code on this session, which then covers further deletions for ten minutes.
export default function ServerContext({ accountId, email, characters }) {
  const [summary, setSummary] = useState(null);
  const [loadError, setLoadError] = useState("");
  const [asking, setAsking] = useState(null);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");
  const [error, setError] = useState("");
  const [confirmed, confirmDialog] = useConfirmed();

  const load = useCallback(async () => {
    setLoadError("");
    try { setSummary(await getConversationContext(accountId)); }
    catch (issue) { setLoadError(issue.message); }
  }, [accountId]);
  useEffect(() => { load(); }, [load]);

  const name = key => characters?.get(key)?.name;

  async function remove() {
    if (busy || !asking) return;
    setBusy(true);
    setError("");
    try {
      const body = asking.persona ? { scope: "companion", persona: asking.persona } : { scope: "all", confirm: "delete-all" };
      const result = await confirmed("conversations", "delete conversation context",
        () => deleteConversationContext(accountId, body));
      if (result === undefined) return;                     // the code dialog was closed: nothing deleted
      setStatus(`Deleted the server context of ${conversations(result.deleted)}${asking.persona && name(asking.persona) ? ` with ${name(asking.persona)}` : ""}.`
        + (result.pending ? " Some of it is still being removed from storage, and that finishes on its own." : ""));
      setAsking(null);
      await load();
    } catch (issue) {
      setError(issue.message);
    } finally {
      setBusy(false);
    }
  }

  const rows = Object.entries(summary?.companions ?? {}).filter(([, count]) => count > 0);
  return <SettingsPanel title="Conversation context on JoySide AI’s server" icon="chat"
    description="When remembering is on, JoySide AI’s server keeps each chat’s messages, with notes on its mood and topic, so companions can follow on. It has no time limit; delete it here.">
    {!summary && !loadError && <p role="status">Loading…</p>}
    {loadError && <p className="settings-error" role="alert">{loadError} <button className="text-button" onClick={load}>Try again</button></p>}
    {summary && !summary.total && <p className="settings-caption">JoySide AI’s server keeps no conversation context for your account.</p>}
    {rows.length > 0 && <ul className="settings-context-list">
      {rows.map(([key, count]) => <li className="settings-option" key={key}>
        <div><strong>{name(key) ?? "A companion no longer available"}</strong><p>{conversations(count)}</p></div>
        <button className="button soft settings-action settings-danger" aria-label={`Delete conversation context with ${name(key) ?? "this companion"}`}
          onClick={() => { setError(""); setStatus(""); setAsking({ persona: key, count }); }}>Delete</button>
      </li>)}
    </ul>}
    {summary?.total > 0 && <div className="settings-actions">
      <button className="button soft settings-action settings-danger" onClick={() => { setError(""); setStatus(""); setAsking({ count: summary.total }); }}>
        Delete all conversation context</button></div>}
    <p className="settings-caption">This doesn’t clear chats saved in this browser (Clear saved chats, above) or saved details (Memory Lane).
      A deleted chat’s next message asks you to start fresh, and the companion won’t remember what came before.</p>
    {status && <p className="settings-saved" role="status">{status}</p>}
    {asking && <Dialog title={asking.persona ? `Delete conversation context with ${name(asking.persona) ?? "this companion"}?` : "Delete all conversation context?"}
      className="settings-confirm" onClose={() => { if (!busy) setAsking(null); }}>
      <p>{asking.persona ? `JoySide AI’s server deletes what it keeps of your ${conversations(asking.count)} with ${name(asking.persona) ?? "this companion"}.`
        : `JoySide AI’s server deletes what it keeps of all your ${conversations(asking.count)}, with every companion.`} It can’t be undone.</p>
      <p>Chats saved in this browser stay until you clear them, and saved details stay in Memory Lane.</p>
      <p className="settings-caption">JoySide AI may email a code to {email} first, to confirm it’s you.</p>
      {error && <p className="settings-error" role="alert">{error}</p>}
      <div className="settings-actions"><button className="button soft" disabled={busy} onClick={() => setAsking(null)}>Cancel</button>
        <button className="button soft settings-danger" disabled={busy} onClick={remove}>{busy ? "Deleting…" : "Delete"}</button></div>
    </Dialog>}
    {confirmDialog(accountId, email)}
  </SettingsPanel>;
}
