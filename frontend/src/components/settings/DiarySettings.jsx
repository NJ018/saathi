import { useEffect, useId, useState } from "react";
import { backupJson, backupMarkdown, download, parseBackup, planImport } from "../../lib/journal/backup";
import { clearDrafts, draftsKey, readDrafts } from "../../lib/journal/drafts";
import { newestFirst } from "../../lib/journal/entries";
import { addLocalEntries, backupKey, clearLocalJournal, journalKey, readBackupCopy, readJournal, removeBackupCopy } from "../../lib/journal/local";
import DiaryImport from "../diary/DiaryImport";
import DiaryCloudSettings from "./DiaryCloudSettings";
import Dialog from "../Dialog";
import ScreenLink from "../ScreenLink";
import { Icon } from "../Ui";
import { SettingsPanel, Toggle } from "./SettingsPanels";

const stamp = () => new Date().toISOString().slice(0, 10);
const plural = (count, one, many = `${one}s`) => `${count} ${count === 1 ? one : many}`;

function readDevice(accountId) {
  return { journal: readJournal(accountId), drafts: readDrafts(accountId), copy: readBackupCopy(accountId) };
}

// Settings › My Diary: writing preferences and the journal kept in this browser. Nothing here sends
// diary content anywhere; exports are files the browser saves for the user.
export default function DiarySettings({ accountId, preferences, onPreferences, navigate }) {
  const fileId = useId();
  const [device, setDevice] = useState(() => readDevice(accountId));
  const [confirm, setConfirm] = useState(null);
  const [restore, setRestore] = useState(null);
  const [alsoDrafts, setAlsoDrafts] = useState(true);
  const [status, setStatus] = useState("");
  const [problem, setProblem] = useState("");
  const { journal, drafts, copy } = device;
  const entries = [...journal.entries].sort(newestFirst);
  const readable = journal.status === "ready";

  function reload() { setDevice(readDevice(accountId)); }

  useEffect(() => {
    function refresh(event) { if ([journalKey(accountId), draftsKey(accountId), backupKey(accountId), null].includes(event.key)) reload(); }
    window.addEventListener("storage", refresh);
    return () => window.removeEventListener("storage", refresh);
  }, [accountId]);

  function report(message, failed = false) { setStatus(failed ? "" : message); setProblem(failed ? message : ""); }

  function exportAs(kind) {
    const ok = kind === "json" ? download(`joyside-ai-diary-${stamp()}.json`, backupJson(entries))
      : download(`joyside-ai-diary-${stamp()}.md`, backupMarkdown(entries), "text/markdown");
    report(ok ? "Your download has started." : "This browser can’t download files here.", !ok);
  }

  function changeDrafts(on) {
    if (on) { onPreferences({ diaryDrafts: true }); return; }
    if (drafts.length) { setConfirm({ kind: "drafts-off" }); return; }
    clearDrafts(accountId);
    onPreferences({ diaryDrafts: false });
  }

  async function chooseBackup(event) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    const parsed = parseBackup(await file.text());
    if (parsed.error) { report(parsed.error, true); return; }
    const plan = planImport(readJournal(accountId).entries, parsed.entries);
    if (!parsed.entries.length) { report("This backup has no entries.", true); return; }
    setProblem("");
    setRestore({ plan, items: [
      ...plan.add.map(entry => ({ entry })),
      ...plan.different.map(entry => ({ entry, note: "differs from the copy here, so it’s added as a separate entry" })),
      ...plan.same.map(entry => ({ entry, note: "already in this browser", disabled: true })),
    ] });
  }

  function restoreChosen(chosen) {
    const different = new Set(restore.plan.different.map(entry => entry.id));
    const incoming = chosen.map(entry => different.has(entry.id) ? { ...entry, id: crypto.randomUUID() } : entry);
    const result = addLocalEntries(accountId, incoming);
    if (result.error) {
      setRestore(previous => ({ ...previous, error: result.error === "storage" ? "There isn’t room in this browser for these entries. Nothing was added."
        : "Your diary on this device can’t be read, so nothing was added." }));
      return;
    }
    const skipped = restore.plan.same.length;
    setRestore(null);
    reload();
    report(`Added ${plural(result.added, "entry", "entries")} to this browser.${skipped ? ` ${plural(skipped, "entry was", "entries were")} already here.` : ""}`);
  }

  function act() {
    const kind = confirm.kind;
    if (kind === "drafts-off" || kind === "drafts") {
      if (!clearDrafts(accountId)) { report("This browser couldn’t remove the drafts.", true); setConfirm(null); return; }
      if (kind === "drafts-off") onPreferences({ diaryDrafts: false });
      report(kind === "drafts-off" ? "Drafts are off, and the unsaved drafts were removed." : "Unsaved drafts removed from this browser.");
    } else if (kind === "journal") {
      const ok = clearLocalJournal(accountId) && (!alsoDrafts || clearDrafts(accountId));
      report(ok ? "The journal on this device was cleared." : "This browser couldn’t clear the journal. Nothing else changed.", !ok);
    } else if (kind === "copy") {
      report(removeBackupCopy(accountId) ? "The kept copy was removed." : "This browser couldn’t remove the copy.");
    }
    setConfirm(null);
    reload();
  }

  const recordCount = entries.length + journal.unsupported.length;
  const message = confirm && {
    "drafts-off": { title: "Turn off drafts?", text: `This removes ${plural(drafts.length, "unsaved draft")} from this browser. Saved entries aren’t affected.`, action: "Turn off and remove drafts" },
    drafts: { title: "Remove unsaved drafts?", text: `This removes ${plural(drafts.length, "unsaved draft")} from this browser. Saved entries aren’t affected.`, action: "Remove drafts" },
    journal: { title: "Clear the journal on this device?", action: "Clear this device’s journal",
      text: `This permanently removes ${plural(entries.length, "entry", "entries")}${journal.unsupported.length ? ` and ${plural(journal.unsupported.length, "record")} this version can’t show` : ""} from this browser. Entries in a cloud journal aren’t affected. Download a backup first if you may want them later.` },
    copy: { title: "Remove the kept copy?", text: "This permanently removes the copy of the diary data that couldn’t be read.", action: "Remove the copy" },
  }[confirm.kind];

  return <>
    <SettingsPanel title="Writing" icon="pen" description="How My Diary keeps your writing while you work.">
      <Toggle label="Keep unsaved drafts on this device" checked={preferences.diaryDrafts} onChange={changeDrafts}
        description="Unsaved writing is kept in this browser so it isn’t lost if the page closes. Drafts never leave this device. Turning this off removes them."/>
      <Toggle label="Save entries automatically" checked={preferences.diaryAutosave} onChange={value => onPreferences({ diaryAutosave: value })}
        description="Saves an open entry a few seconds after you pause. A new cloud entry is only saved there when you choose Save."/>
      <Toggle label="Show previews in the entry list" checked={preferences.diaryPreviews} onChange={value => onPreferences({ diaryPreviews: value })}
        description="Turn off to show only titles and dates, for more privacy on a shared screen."/>
      {drafts.length > 0 && <div className="settings-option"><div><strong>Unsaved drafts</strong><p>{plural(drafts.length, "draft")} in this browser.</p></div>
        <button className="button soft settings-action settings-danger" onClick={() => setConfirm({ kind: "drafts" })}>Remove drafts</button></div>}
    </SettingsPanel>
    <SettingsPanel title="Journal on this device" icon="book" description="Entries kept in this browser profile. Anyone who can use this browser profile may be able to read them.">
      {!readable && <p className="settings-error" role="alert">{journal.status === "unavailable" ? "This browser isn’t letting JoySide AI use its storage."
        : "The diary data in this browser can’t be read. Nothing has been changed. Open My Diary to download it or start a new journal."}</p>}
      <div className="settings-option"><div><strong>Entries on this device</strong>
        <p>{readable ? plural(entries.length, "entry", "entries") : "Unavailable"}{journal.unsupported.length ? `, and ${plural(journal.unsupported.length, "record")} this version can’t show` : ""}</p></div>
        <ScreenLink to="my-diary" navigate={navigate} className="settings-link">My Diary<Icon name="arrow" size={16}/></ScreenLink></div>
      <div className="settings-option"><div><strong>Download a backup</strong><p>A JSON file can be restored later. Markdown is easy to read anywhere.</p></div>
        <div className="settings-actions diary-row-actions"><button className="button soft settings-action" disabled={!entries.length} onClick={() => exportAs("json")}>JSON backup</button>
          <button className="button soft settings-action" disabled={!entries.length} onClick={() => exportAs("markdown")}>Markdown</button></div></div>
      <div className="settings-option"><div><strong>Restore from a backup</strong><p>Choose a JoySide AI diary JSON backup (backups made when the app was called Saathi work too). You’ll see what it contains before anything is added, and nothing here is replaced.</p></div>
        <label className={`button soft settings-action diary-file-button${readable ? "" : " disabled"}`} htmlFor={fileId}>Choose a backup file</label>
        <input id={fileId} className="sr-only" type="file" accept="application/json,.json" disabled={!readable} onChange={chooseBackup}/></div>
      {copy !== null && <div className="settings-option"><div><strong>Copy of unreadable diary data</strong><p>Kept when a new journal was started here.</p></div>
        <div className="settings-actions"><button className="button soft settings-action" onClick={() => report(download("joyside-ai-diary-unreadable.txt", copy, "text/plain")
          ? "Your download has started." : "This browser can’t download files here.")}>Download</button>
          <button className="button soft settings-action settings-danger" onClick={() => setConfirm({ kind: "copy" })}>Remove</button></div></div>}
      <div className="settings-option"><div><strong>Clear this device’s journal</strong><p>Removes the entries kept in this browser. The cloud journal is managed below.</p></div>
        <button className="button soft settings-action settings-danger" disabled={!readable || !recordCount}
          onClick={() => { setAlsoDrafts(true); setConfirm({ kind: "journal" }); }}>Clear journal</button></div>
      {status && <p className="settings-saved" role="status">{status}</p>}
      {problem && <p className="settings-error" role="alert">{problem}</p>}
    </SettingsPanel>
    <DiaryCloudSettings accountId={accountId} preferences={preferences} onPreferences={onPreferences} onDeviceChanged={reload}/>
    {confirm && <Dialog title={message.title} className="settings-confirm" onClose={() => setConfirm(null)}>
      <p>{message.text}</p>
      {confirm.kind === "journal" && drafts.length > 0 && <label className="diary-check"><input type="checkbox" checked={alsoDrafts}
        onChange={event => setAlsoDrafts(event.target.checked)}/>Also remove {plural(drafts.length, "unsaved draft")}</label>}
      <div className="settings-actions"><button className="button soft" onClick={() => setConfirm(null)}>Cancel</button>
        {confirm.kind === "journal" && <button className="button soft" onClick={() => exportAs("json")}>Download a backup</button>}
        <button className="button soft settings-danger" onClick={act}>{message.action}</button></div>
    </Dialog>}
    {restore && <DiaryImport title="Restore from a backup" items={restore.items} confirmLabel="Add to this browser" error={restore.error}
      intro="Choose the entries to add to the journal on this device. Entries already here aren’t changed."
      onConfirm={restoreChosen} onClose={() => setRestore(null)}/>}
  </>;
}
