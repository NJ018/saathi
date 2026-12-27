import { useEffect, useRef, useState } from "react";
import { signOut } from "../../api/client";
import { combinedExport, deviceExport, exportFilename, serverExport } from "../../lib/accountExport";
import { removeDeviceData } from "../../lib/deviceData";
import { download } from "../../lib/journal/backup";
import Dialog from "../Dialog";
import { useConfirmed } from "./ConfirmCode";
import { SettingsPanel } from "./SettingsPanels";

const NAMES = { account: "account details", saved_details: "saved details", diary: "cloud diary", moods: "cloud mood history",
  conversations: "conversation context", groups: "group chats", games: "games", relax: "Relax Together", usage: "usage records" };

function failureNote(failures) {
  if (!failures.length) return "";
  const names = failures.map(item => NAMES[item.category] ?? item.category);
  return ` Some parts couldn’t be read and are marked in the file as incomplete: ${names.join(", ")}.`;
}

// Downloads of this account's data (S15–S17). This browser's copy needs no code. The account download asks
// for a fresh email code, fetches every page from the server and adds this browser's copy here, so nothing
// kept only in this browser is uploaded. Nothing is stored on the server.
export default function AccountData({ accountId, email }) {
  const [busy, setBusy] = useState("");
  const [progress, setProgress] = useState("");
  const [status, setStatus] = useState("");
  const [error, setError] = useState("");
  const [confirmed, confirmDialog] = useConfirmed();
  const controller = useRef(null);

  useEffect(() => () => controller.current?.abort(), []);

  function save(kind, file) {
    const text = JSON.stringify(file, null, 2);
    if (!download(exportFilename(kind), text)) throw new Error("This browser couldn’t start the download.");
  }

  function downloadDevice() {
    setError("");
    setStatus("");
    try {
      const file = deviceExport(accountId);
      save("device", file);
      setStatus(`This browser’s copy was downloaded.${failureNote(file.manifest.partial_failures)}`);
    } catch (issue) {
      setError(issue.message);
    }
  }

  async function downloadAccount() {
    if (busy) return;
    setBusy("account");
    setError("");
    setStatus("");
    controller.current?.abort();
    const current = controller.current = new AbortController();
    try {
      const server = await confirmed("export", "download your account data",
        () => serverExport(accountId, { signal: current.signal, onProgress: name => setProgress(NAMES[name] ?? name) }));
      if (server === undefined || current.signal.aborted) return;
      const file = combinedExport(server, deviceExport(accountId));
      save("account", file);
      setStatus(`Your account data was downloaded.${failureNote(file.manifest.partial_failures)}`);
    } catch (issue) {
      if (!current.signal.aborted) setError(issue.message);
    } finally {
      if (controller.current === current) { setBusy(""); setProgress(""); }
    }
  }

  return <SettingsPanel title="Download your data" icon="down" description="Get a copy of what JoySide AI keeps for this account, as a JSON file.">
    <div className="settings-option"><div><strong>This browser’s copy</strong>
      <p>Chats, diary entries, mood check-ins, Memory Lane and settings kept in this browser for this account.</p></div>
      <button className="button soft settings-action" disabled={Boolean(busy)} onClick={downloadDevice}>Download</button></div>
    <div className="settings-option"><div><strong>Everything for this account</strong>
      <p>What JoySide AI’s server keeps for your account, with this browser’s copy added. We’ll email you a code first.</p></div>
      <button className="button soft settings-action" disabled={Boolean(busy)} onClick={downloadAccount}>
        {busy === "account" ? "Preparing…" : "Download"}</button></div>
    {progress && <p role="status">Collecting {progress}…</p>}
    <p className="settings-caption">The file is made in this browser and isn’t stored by JoySide AI. It includes the conversation context the server keeps, which isn’t your complete chat history, and leaves out sign-in details and JoySide AI’s internal notes. Other browsers keep their own copies, so download from each one you use. Keep the file somewhere private.</p>
    {status && <p className="settings-saved" role="status">{status}</p>}
    {error && <p className="settings-error" role="alert">{error}</p>}
    {confirmDialog(accountId, email)}
  </SettingsPanel>;
}

// Remove what this browser keeps for this account, then sign out here (S20). Only this account's keys go; tabs
// that were already open can't save them again and reload when they notice (lib/deviceData.js).
export function RemoveFromBrowser({ accountId, email, onRemoved }) {
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [removed, setRemoved] = useState(false);
  const [error, setError] = useState("");

  async function finish() {
    try {
      await signOut(accountId);
      onRemoved();
    } catch (issue) {
      setError(`This account’s data was removed from this browser, but signing out didn’t finish: ${issue.message} Try again, or sign out from Account.`);
      setBusy(false);
    }
  }

  async function remove() {
    if (busy) return;
    setBusy(true);
    setError("");
    if (!removed) {
      const { failed } = removeDeviceData(accountId);
      if (failed.length) {
        setError("This browser wouldn’t remove all of it. Nothing else was changed, and you’re still signed in. Try again.");
        setBusy(false);
        return;
      }
      setRemoved(true);
    }
    await finish();
  }

  return <SettingsPanel title="This browser" icon="monitor" description="What this browser keeps for your account, and how to remove it.">
    <div className="settings-option"><div><strong>Remove this account’s data from this browser</strong>
      <p>Removes saved chats, diary entries and drafts, mood check-ins, Memory Lane and settings kept here, then signs you out here.</p></div>
      <button className="button soft settings-action settings-danger" onClick={() => { setError(""); setAsking(true); }}>Remove</button></div>
    {asking && <Dialog title="Remove this account’s data from this browser?" className="settings-confirm" onClose={() => { if (!busy && !removed) setAsking(false); }}>
      <p>This removes what this browser keeps for {email}, then signs you out here. Other JoySide AI tabs open in this browser close this account too.</p>
      <p>It doesn’t remove what JoySide AI’s server keeps for your account, copies in other browsers or on devices that are offline, files you’ve downloaded, or copies kept by the services JoySide AI uses for sign-in and replies. Download your data first if you want a copy.</p>
      {error && <p className="settings-error" role="alert">{error}</p>}
      <div className="settings-actions">
        {!removed && <button className="button soft" disabled={busy} onClick={() => setAsking(false)}>Cancel</button>}
        <button className="button soft settings-danger" disabled={busy} onClick={remove}>
          {busy ? "Removing…" : removed ? "Sign out again" : "Remove and sign out"}</button>
      </div>
    </Dialog>}
  </SettingsPanel>;
}
