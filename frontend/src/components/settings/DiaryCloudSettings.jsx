import { useEffect, useRef, useState } from "react";
import { deleteDiaryCloud, exportDiaryCloud, getDiarySettings, importDiaryEntries, setDiaryCloud } from "../../api/client";
import { download } from "../../lib/journal/backup";
import { cloudProblem, deviceCopy, deviceOnlyFields, importBatches, toCloud } from "../../lib/journal/cloud";
import { readableEntry } from "../../lib/journal/entries";
import { addLocalEntries, markUploaded, readJournal } from "../../lib/journal/local";
import { channelName } from "../../lib/journal/useCloudJournal";
import { approximateSize } from "../diary/DiaryImport";
import DiaryImport from "../diary/DiaryImport";
import Dialog from "../Dialog";
import { SettingsPanel } from "./SettingsPanels";

const plural = (count, one, many = `${one}s`) => `${count.toLocaleString()} ${count === 1 ? one : many}`;
const stamp = () => new Date().toISOString().slice(0, 10);
const offline = error => error instanceof TypeError;
const MIB = 1024 * 1024;
const limitSize = bytes => bytes % MIB === 0 ? `${bytes / MIB} MB` : approximateSize(bytes).replace("about ", "");

function announce(accountId) {
  if (typeof BroadcastChannel !== "function") return;
  const channel = new BroadcastChannel(channelName(accountId));
  channel.postMessage({ type: "changed" });
  channel.close();
}

// What happened to each entry the user chose, in words.
function Report({ report, onRevive, onRetry }) {
  const count = status => report.results.filter(item => item.status === status).length;
  const saved = count("imported"), skipped = count("skipped"), conflict = count("conflict"), deleted = count("deleted");
  const unsupported = count("unsupported"), failed = count("failed");
  return <div className="diary-import-report" role="status">
    <p><strong>{saved ? `Saved ${plural(saved, "entry", "entries")} to the cloud journal.` : "Nothing new was saved to the cloud journal."}</strong>
      {skipped > 0 && ` ${plural(skipped, "entry was", "entries were")} already there.`} Nothing was removed from this device.</p>
    {conflict > 0 && <p>{plural(conflict, "entry is", "entries are")} already in the cloud with different writing. Both versions are kept.</p>}
    {deleted > 0 && <p>{plural(deleted, "entry was", "entries were")} deleted from the cloud journal before, so {deleted === 1 ? "it wasn’t" : "they weren’t"} saved again.{" "}
      <button className="text-button" onClick={onRevive}>Save {deleted === 1 ? "it" : "them"} again</button></p>}
    {unsupported > 0 && <p>{plural(unsupported, "entry", "entries")} can’t be saved in the cloud and {unsupported === 1 ? "stays" : "stay"} on this device.</p>}
    {failed > 0 && <p>{plural(failed, "entry", "entries")} couldn’t be saved{report.stopped ? `: ${report.stopped}` : "."}{" "}
      <button className="text-button" onClick={onRetry}>Try again</button></p>}
  </div>;
}

// Settings › My Diary › Cloud journal. Opening it asks the server for the journal's settings only.
// Turning the journal on uploads nothing: entries go to the cloud only when the user picks them here
// or saves one there.
export default function DiaryCloudSettings({ accountId, preferences, onPreferences, onDeviceChanged }) {
  const [settings, setSettings] = useState(null);
  const [status, setStatus] = useState("loading");
  const [consent, setConsent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState(null);
  const [picking, setPicking] = useState(null);
  const [report, setReport] = useState(null);
  const [message, setMessage] = useState("");
  const [problem, setProblem] = useState("");
  const live = useRef(true);

  async function load() {
    setStatus("loading");
    try {
      const current = await getDiarySettings(accountId);
      if (live.current) { setSettings(current); setStatus("ready"); }
    } catch {
      if (live.current) setStatus("error");
    }
  }

  useEffect(() => {
    live.current = true;
    load();
    return () => { live.current = false; };
  }, [accountId]);

  function said(text, failed = false) { setMessage(failed ? "" : text); setProblem(failed ? text : ""); }

  async function act(work, failure) {
    setBusy(true);
    try { await work(); } catch (error) {
      if (error.diarySettings && live.current) setSettings(error.diarySettings);
      if (live.current) said(offline(error) ? "You’re offline. Try again when you’re back online." : error.message || failure, true);
    } finally {
      if (live.current) setBusy(false);
    }
  }

  const turnOn = () => act(async () => {
    const next = await setDiaryCloud(accountId, true, true);
    if (!live.current) return;
    setSettings(next);
    onPreferences({ diaryCloud: true });
    announce(accountId);
    said("The cloud journal is on. Nothing was uploaded. Choose entries to save there, or pick “Cloud journal” when you save an entry.");
  }, "The cloud journal couldn’t be turned on.");

  const turnOff = () => act(async () => {
    const next = await setDiaryCloud(accountId, false);
    if (!live.current) return;
    setSettings(next);
    setConfirm(null);
    announce(accountId);
    said("The cloud journal is off. Nothing more is saved there. Entries already there stay until you delete them.");
  }, "The cloud journal couldn’t be turned off.");

  const removeAll = () => act(async () => {
    const result = await deleteDiaryCloud(accountId, settings.generation);
    if (!live.current) return;
    setConfirm(null);
    announce(accountId);
    said(`Deleted ${plural(result.deleted, "cloud entry", "cloud entries")}. Entries on this device weren’t changed.`);
    await load();
  }, "The cloud entries couldn’t be deleted.");

  const exportCloud = () => act(async () => {
    const backup = await exportDiaryCloud(accountId);
    const ok = download(`joyside-ai-cloud-diary-${stamp()}.json`, JSON.stringify(backup, null, 2));
    said(ok ? "Your download has started." : "This browser can’t download files here.", !ok);
  }, "The cloud entries couldn’t be downloaded.");

  const copyHere = () => act(async () => {
    const backup = await exportDiaryCloud(accountId);
    const copies = backup.entries.map(item => deviceCopy({ ...item, clientId: item.id }));
    const result = addLocalEntries(accountId, copies);
    if (result.error) throw new Error(result.error === "storage" ? "There isn’t room in this browser for these entries. Nothing was copied."
      : "Your diary on this device can’t be read, so nothing was copied.");
    onDeviceChanged();
    const already = copies.length - result.added;
    said(!result.added ? "Every cloud entry is already on this device."
      : `Copied ${plural(result.added, "entry", "entries")} to this device.${already ? ` ${plural(already, "entry was", "entries were")} already here.` : ""}`);
  }, "The cloud entries couldn’t be copied.");

  function choose() {
    const journal = readJournal(accountId);
    if (journal.status !== "ready") { said("Your diary on this device can’t be read, so nothing can be chosen.", true); return; }
    const records = new Map(journal.records.map(record => [readableEntry(record)?.id, record]));
    const items = journal.entries.map(entry => {
      const reason = cloudProblem(entry, settings.limits);
      if (reason) return { entry, disabled: true, note: `can’t be saved in the cloud: ${reason}` };
      const extra = deviceOnlyFields(records.get(entry.id)).length;
      const notes = [entry.uploadedAt !== null && "saved to the cloud before", extra && "some details stay on this device"].filter(Boolean);
      return { entry, note: notes.join(" · ") };
    });
    if (!items.length) { said("There are no entries on this device to save.", true); return; }
    setReport(null);
    setPicking({ items, error: "" });
  }

  // Sends the chosen entries in small batches and reports each one. Only known fields are sent.
  async function upload(entries, revive = []) {
    setBusy(true);
    setProblem("");
    const results = [];
    let stopped = "";
    let current = settings;
    try {
      for (const batch of importBatches(entries, current.limits.import_batch)) {
        try {
          const answer = await importDiaryEntries(accountId, { generation: current.generation, entries: batch.map(toCloud),
            revive: revive.filter(id => batch.some(entry => entry.id === id)) });
          results.push(...answer.results);
          current = answer.settings;
        } catch (error) {
          stopped = offline(error) ? "you’re offline" : error.code === "diary_sync_changed" ? "the cloud journal changed on another device"
            : error.code === "diary_sync_off" ? "the cloud journal was turned off" : error.message;
          if (error.diarySettings) current = error.diarySettings;
          const done = new Set(results.map(item => item.client_id));
          results.push(...entries.filter(entry => !done.has(entry.id)).map(entry => ({ client_id: entry.id, status: "failed" })));
          break;
        }
      }
    } finally {
      const saved = results.filter(item => ["imported", "skipped"].includes(item.status)).map(item => item.client_id);
      if (saved.length) markUploaded(accountId, saved);
      onDeviceChanged();
      announce(accountId);
      if (live.current) {
        setSettings(current);
        setBusy(false);
        setPicking(null);
        setReport({ results, stopped, entries });
      }
    }
  }

  function again(status, revive = false) {
    const ids = new Set(report.results.filter(item => item.status === status).map(item => item.client_id));
    const entries = report.entries.filter(entry => ids.has(entry.id));
    upload(entries, revive ? [...ids] : []);
  }

  const used = settings && <p className="settings-caption">
    {plural(settings.entry_count, "entry", "entries")} of {settings.limits.entries.toLocaleString()} ·{" "}
    {approximateSize(settings.content_bytes)} of {limitSize(settings.limits.bytes)} used</p>;
  const stored = settings && settings.entry_count > 0;

  let body;
  if (status === "loading") body = <p className="settings-caption" role="status">Checking the cloud journal…</p>;
  else if (status === "error") body = <p className="settings-error" role="alert">The cloud journal’s settings couldn’t be loaded.{" "}
    <button className="text-button" onClick={load}>Try again</button></p>;
  else body = !settings.enabled ? <>
    {settings.available ? <>
      <ul className="diary-cloud-facts">
        <li>Turning it on uploads nothing. Entries go to the cloud only when you choose them or save one there.</li>
        <li>Cloud entries are stored in JoySide AI’s database for your account. They aren’t end-to-end encrypted, so the people who run JoySide AI and its hosting could technically read them.</li>
        <li>Cloud entries don’t expire. You can download or delete them at any time, even after turning the cloud journal off.</li>
        <li>Nothing in your diary is analysed, summarised or sent to an AI provider unless you choose Discuss with a companion.</li>
      </ul>
      <label className="diary-check"><input type="checkbox" checked={consent} onChange={event => setConsent(event.target.checked)}/>
        I understand, and I want to keep entries I choose in JoySide AI’s cloud.</label>
      <div className="settings-actions"><button className="button soft settings-action" disabled={!consent || busy} onClick={turnOn}>Turn on the cloud journal</button></div>
    </> : <p className="settings-caption">The cloud journal isn’t available on this server. Your diary stays on this device.</p>}
    {stored && <>{used}<p className="settings-caption">The cloud journal is off. The entries already there can still be downloaded or deleted.</p></>}
  </> : <>
    <p className="settings-caption"><strong>On for your account.</strong> New entries go where you choose when you save them.</p>
    {used}
    {preferences.diaryCloud ? <>
      <fieldset className="diary-cloud-default"><legend>Save new entries to</legend>
        {[["device", "This device"], ["cloud", "Cloud journal"]].map(([value, label]) => <label key={value}>
          <input type="radio" name="diary-new-entries" value={value} checked={(preferences.diaryNewEntries ?? "device") === value}
            onChange={() => onPreferences({ diaryNewEntries: value })}/>{label}</label>)}
      </fieldset>
      <div className="settings-option"><div><strong>Save entries from this device</strong><p>Choose entries to copy to the cloud. They stay on this device too.</p></div>
        <button className="button soft settings-action" disabled={busy} onClick={choose}>Choose entries…</button></div>
      <div className="settings-option"><div><strong>Keep cloud entries on this device</strong><p>Copies cloud entries this device doesn’t have yet.</p></div>
        <button className="button soft settings-action" disabled={busy || !stored} onClick={copyHere}>Copy to this device</button></div>
      <div className="settings-option"><div><strong>This device</strong><p>Stop showing the cloud journal in My Diary on this device. Nothing is deleted.</p></div>
        <button className="button soft settings-action" onClick={() => onPreferences({ diaryCloud: false })}>Stop showing here</button></div>
    </> : <div className="settings-option"><div><strong>This device</strong><p>The cloud journal is on for your account, but My Diary on this device doesn’t show it yet.</p></div>
      <button className="button soft settings-action" onClick={() => onPreferences({ diaryCloud: true })}>Show it on this device</button></div>}
    <div className="settings-option"><div><strong>Turn off the cloud journal</strong><p>Stops saving to the cloud from every device. Entries already there stay until you delete them.</p></div>
      <button className="button soft settings-action" disabled={busy} onClick={() => setConfirm("off")}>Turn off</button></div>
  </>;

  return <SettingsPanel title="Cloud journal" icon="globe" description="Optional. Keep chosen entries in your JoySide AI account so they’re there on other devices.">
    {body}
    {status === "ready" && stored && <div className="settings-option"><div><strong>Cloud entries</strong><p>Download them as a backup, or delete them from the cloud. Entries on this device aren’t affected.</p></div>
      <div className="settings-actions diary-row-actions"><button className="button soft settings-action" disabled={busy} onClick={exportCloud}>Download</button>
        <button className="button soft settings-action settings-danger" disabled={busy} onClick={() => setConfirm("delete")}>Delete all</button></div></div>}
    {report && <Report report={report} onRevive={() => again("deleted", true)} onRetry={() => again("failed")}/>}
    {message && <p className="settings-saved" role="status">{message}</p>}
    {problem && <p className="settings-error" role="alert">{problem}</p>}
    {confirm === "off" && <Dialog title="Turn off the cloud journal?" className="settings-confirm" onClose={() => setConfirm(null)}>
      <p>Nothing more will be saved to the cloud, from any device. The {plural(settings.entry_count, "entry", "entries")} already there stay until you delete them, and you can still download or delete them here.</p>
      <div className="settings-actions"><button className="button soft" onClick={() => setConfirm(null)}>Cancel</button>
        <button className="button soft settings-danger" disabled={busy} onClick={turnOff}>Turn off</button></div>
    </Dialog>}
    {confirm === "delete" && <Dialog title="Delete all cloud entries?" className="settings-confirm" onClose={() => setConfirm(null)}>
      <p>This permanently deletes {plural(settings.entry_count, "entry", "entries")} from the cloud journal. Entries kept on your devices aren’t changed. Download them first if you may want them.</p>
      <div className="settings-actions"><button className="button soft" onClick={() => setConfirm(null)}>Cancel</button>
        <button className="button soft" disabled={busy} onClick={exportCloud}>Download first</button>
        <button className="button soft settings-danger" disabled={busy} onClick={removeAll}>Delete cloud entries</button></div>
    </Dialog>}
    {picking && <DiaryImport title="Save entries to the cloud" items={picking.items} confirmLabel="Save to the cloud" busy={busy} selectAll={false}
      intro="Choose entries to copy to your cloud journal. They stay on this device too. Only the title, writing, date, mood and tags are sent."
      onConfirm={chosen => upload(chosen)} onClose={() => setPicking(null)}>
      {settings && <p className="settings-caption">Cloud space: {approximateSize(settings.content_bytes)} of {limitSize(settings.limits.bytes)} used.</p>}
    </DiaryImport>}
  </SettingsPanel>;
}
