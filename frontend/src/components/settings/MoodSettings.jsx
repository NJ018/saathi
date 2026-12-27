import { useEffect, useState } from "react";
import { download } from "../../lib/journal/backup";
import { backupJson, clearMoods, moodsBackupKey, moodsKey, readBackupCopy, readMoods, removeBackupCopy } from "../../lib/mood/store";
import MoodCloudSettings from "./MoodCloudSettings";
import Dialog from "../Dialog";
import ScreenLink from "../ScreenLink";
import { Icon } from "../Ui";
import { SettingsPanel } from "./SettingsPanels";

const stamp = () => new Date().toISOString().slice(0, 10);
const plural = (count, one, many = `${one}s`) => `${count.toLocaleString()} ${count === 1 ? one : many}`;

function readDevice(accountId) {
  return { store: readMoods(accountId), copy: readBackupCopy(accountId) };
}

// Settings › Mood Insights: the check-ins kept in this browser, and the optional cloud mood history.
// Nothing here sends a check-in anywhere; downloads are files the browser saves for the user.
export default function MoodSettings({ accountId, preferences, language, onPreferences, navigate }) {
  const [device, setDevice] = useState(() => readDevice(accountId));
  const [confirm, setConfirm] = useState(null);
  const [status, setStatus] = useState("");
  const [problem, setProblem] = useState("");
  const { store, copy } = device;
  const readable = store.status === "ready";
  const count = readable ? store.checkins.length : 0;
  const unknown = readable ? store.unsupported.length : 0;

  function reload() { setDevice(readDevice(accountId)); }

  useEffect(() => {
    setDevice(readDevice(accountId));
    function refresh(event) { if ([moodsKey(accountId), moodsBackupKey(accountId), null].includes(event.key)) reload(); }
    window.addEventListener("storage", refresh);
    return () => window.removeEventListener("storage", refresh);
  }, [accountId]);

  function report(message, failed = false) { setStatus(failed ? "" : message); setProblem(failed ? message : ""); }

  function exportDevice() {
    const ok = download(`joyside-ai-moods-${stamp()}.json`, backupJson(store.checkins.map(item => ({ ...item, location: "device" }))));
    report(ok ? "Your download has started." : "This browser can’t download files here.", !ok);
  }

  function act() {
    if (confirm === "clear") {
      const result = clearMoods(accountId);
      report(result.error ? "This browser couldn’t clear the check-ins. Nothing was changed." : "The check-ins on this device were cleared.", Boolean(result.error));
    } else if (confirm === "copy") {
      const ok = removeBackupCopy(accountId);
      report(ok ? "The kept copy was removed." : "This browser couldn’t remove the copy.", !ok);
    }
    setConfirm(null);
    reload();
  }

  let summary;
  if (readable) summary = `${plural(count, "check-in")}${unknown ? `, and ${plural(unknown, "record")} this version can’t show` : ""}`;
  else if (store.status === "unavailable") summary = "Unavailable";
  else summary = "Can’t be read";

  return <>
    <SettingsPanel title="Check-ins on this device" icon="chart" description="Moods you check in with are kept in this browser profile unless you choose the cloud. Anyone who can use this browser profile may be able to see them.">
      {!readable && <p className="settings-error" role="alert">{store.status === "unavailable" ? "This browser isn’t letting JoySide AI use its storage."
        : "The check-ins in this browser can’t be read. Nothing has been changed. Open Mood Insights to download them or start a new history."}</p>}
      <div className="settings-option"><div><strong>Check-ins on this device</strong><p>{summary}</p></div>
        <ScreenLink to="mood-insights" navigate={navigate} className="settings-link">Mood Insights<Icon name="arrow" size={16}/></ScreenLink></div>
      <div className="settings-option"><div><strong>Download your check-ins</strong><p>A JSON file with every check-in on this device, notes included.</p></div>
        <button className="button soft settings-action" disabled={!count} onClick={exportDevice}>Download</button></div>
      {copy !== null && <div className="settings-option"><div><strong>Copy of unreadable mood data</strong><p>Kept when a new history was started here.</p></div>
        <div className="settings-actions"><button className="button soft settings-action" onClick={() => report(download("joyside-ai-moods-unreadable.txt", copy, "text/plain")
          ? "Your download has started." : "This browser can’t download files here.")}>Download</button>
          <button className="button soft settings-action settings-danger" onClick={() => setConfirm("copy")}>Remove</button></div></div>}
      <div className="settings-option"><div><strong>Clear this device’s check-ins</strong><p>Removes the check-ins kept in this browser, Home’s included. The cloud mood history is managed below.</p></div>
        <button className="button soft settings-action settings-danger" disabled={!readable || !(count + unknown)} onClick={() => setConfirm("clear")}>Clear check-ins</button></div>
      {status && <p className="settings-saved" role="status">{status}</p>}
      {problem && <p className="settings-error" role="alert">{problem}</p>}
    </SettingsPanel>
    <MoodCloudSettings accountId={accountId} preferences={preferences} language={language} onPreferences={onPreferences} onDeviceChanged={reload}/>
    {confirm === "clear" && <Dialog title="Clear the check-ins on this device?" className="settings-confirm" onClose={() => setConfirm(null)}>
      <p>This permanently removes {plural(count, "check-in")}{unknown ? ` and ${plural(unknown, "record")} this version can’t show` : ""} from this browser, notes included. Check-ins in the cloud mood history aren’t affected. Download them first if you may want them later.</p>
      <div className="settings-actions"><button className="button soft" onClick={() => setConfirm(null)}>Cancel</button>
        <button className="button soft" disabled={!count} onClick={exportDevice}>Download first</button>
        <button className="button soft settings-danger" onClick={act}>Clear this device’s check-ins</button></div>
    </Dialog>}
    {confirm === "copy" && <Dialog title="Remove the kept copy?" className="settings-confirm" onClose={() => setConfirm(null)}>
      <p>This permanently removes the copy of the mood data that couldn’t be read.</p>
      <div className="settings-actions"><button className="button soft" onClick={() => setConfirm(null)}>Cancel</button>
        <button className="button soft settings-danger" onClick={act}>Remove the copy</button></div>
    </Dialog>}
  </>;
}
