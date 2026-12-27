import { useEffect, useRef, useState } from "react";
import { createMoodCheckin, deleteMoodCheckin, deleteMoodCloud, exportMoodCloud, getMoodSettings, importMoodCheckins, setMoodCloud } from "../../api/client";
import { download } from "../../lib/journal/backup";
import { cloudCheckin, cloudProblem, deviceCopy, importBatches, toCloud } from "../../lib/mood/cloud";
import { addCheckins, markUploaded, readMoods, removeCheckin } from "../../lib/mood/store";
import { moodChannelName } from "../../lib/mood/useCloudMoods";
import { moodLabel } from "../../lib/moods";
import { formatLocalDay } from "../../lib/dates";
import { approximateSize } from "../diary/DiaryImport";
import MoodImport from "../mood/MoodImport";
import Dialog from "../Dialog";
import { SettingsPanel } from "./SettingsPanels";

const plural = (count, one, many = `${one}s`) => `${count.toLocaleString()} ${count === 1 ? one : many}`;
const stamp = () => new Date().toISOString().slice(0, 10);
const offline = error => error instanceof TypeError;

function announce(accountId) {
  if (typeof BroadcastChannel !== "function") return;
  const channel = new BroadcastChannel(moodChannelName(accountId));
  channel.postMessage({ type: "changed" });
  channel.close();
}

// What happened to each check-in the user chose, in words.
function Report({ report, onRevive, onRetry }) {
  const count = status => report.results.filter(item => item.status === status).length;
  const homes = report.results.filter(item => item.code === "mood_home_exists").length;
  const saved = count("imported"), skipped = count("skipped"), conflict = count("conflict") - homes, deleted = count("deleted");
  const unsupported = count("unsupported"), failed = count("failed");
  return <div className="diary-import-report" role="status">
    <p><strong>{saved ? `Saved ${plural(saved, "check-in")} to your cloud mood history.` : "Nothing new was saved to the cloud."}</strong>
      {skipped > 0 && ` ${plural(skipped, "check-in was", "check-ins were")} already there.`} Nothing was removed from this device.</p>
    {conflict > 0 && <p>{plural(conflict, "check-in is", "check-ins are")} already in the cloud with different details. The cloud keeps its version and this device keeps its own.</p>}
    {homes > 0 && <p>{plural(homes, "day", "days")} already {homes === 1 ? "has" : "have"} a Home check-in in the cloud. Choose which to keep below.</p>}
    {deleted > 0 && <p>{plural(deleted, "check-in was", "check-ins were")} deleted from the cloud before, so {deleted === 1 ? "it wasn’t" : "they weren’t"} saved again.{" "}
      <button className="text-button" onClick={onRevive}>Save {deleted === 1 ? "it" : "them"} again</button></p>}
    {unsupported > 0 && <p>{plural(unsupported, "check-in")} can’t be saved in the cloud and {unsupported === 1 ? "stays" : "stay"} on this device.</p>}
    {failed > 0 && <p>{plural(failed, "check-in")} couldn’t be saved{report.stopped ? `: ${report.stopped}` : "."}{" "}
      <button className="text-button" onClick={onRetry}>Try again</button></p>}
  </div>;
}

// Settings › Mood Insights › Cloud mood history. Opening it asks the server for the history's settings
// only. Turning it on uploads nothing: check-ins go to the cloud only when the user picks them here, or
// makes one with "Cloud" chosen for new check-ins.
export default function MoodCloudSettings({ accountId, preferences, language, onPreferences, onDeviceChanged }) {
  const [settings, setSettings] = useState(null);
  const [status, setStatus] = useState("loading");
  const [consent, setConsent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState(null);
  const [picking, setPicking] = useState(null);
  const [report, setReport] = useState(null);
  const [homes, setHomes] = useState([]);
  const [message, setMessage] = useState("");
  const [problem, setProblem] = useState("");
  const live = useRef(true);

  async function load() {
    setStatus("loading");
    try {
      const current = await getMoodSettings(accountId);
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
      if (error.moodSettings && live.current) setSettings(error.moodSettings);
      if (live.current) said(offline(error) ? "You’re offline. Try again when you’re back online." : error.message || failure, true);
    } finally {
      if (live.current) setBusy(false);
    }
  }

  const turnOn = () => act(async () => {
    const next = await setMoodCloud(accountId, true, true);
    if (!live.current) return;
    setSettings(next);
    onPreferences({ moodCloud: true });
    announce(accountId);
    said("The cloud mood history is on. Nothing was uploaded. Choose check-ins to save there, or choose the cloud for new check-ins.");
  }, "The cloud mood history couldn’t be turned on.");

  const turnOff = () => act(async () => {
    const next = await setMoodCloud(accountId, false);
    if (!live.current) return;
    setSettings(next);
    setConfirm(null);
    announce(accountId);
    said("The cloud mood history is off. Nothing more is saved there. Check-ins already there stay until you delete them.");
  }, "The cloud mood history couldn’t be turned off.");

  const removeAll = () => act(async () => {
    const result = await deleteMoodCloud(accountId, settings.generation);
    if (!live.current) return;
    setConfirm(null);
    announce(accountId);
    said(`Deleted ${plural(result.deleted, "cloud check-in")}. Check-ins on this device weren’t changed.`);
    await load();
  }, "The cloud check-ins couldn’t be deleted.");

  const exportCloud = () => act(async () => {
    const backup = await exportMoodCloud(accountId);
    const ok = download(`joyside-ai-cloud-moods-${stamp()}.json`, JSON.stringify(backup, null, 2));
    said(ok ? "Your download has started." : "This browser can’t download files here.", !ok);
  }, "The cloud check-ins couldn’t be downloaded.");

  const copyHere = () => act(async () => {
    const backup = await exportMoodCloud(accountId);
    const copies = backup.checkins.map(item => deviceCopy({ ...item, clientId: item.id }, item.note));
    const result = addCheckins(accountId, copies);
    if (result.error) throw new Error(result.error === "storage" ? "There isn’t room in this browser for these check-ins. Nothing was copied."
      : "The check-ins on this device can’t be read, so nothing was copied.");
    onDeviceChanged();
    const already = copies.length - result.added - result.homeTaken;
    const homes = result.homeTaken ? ` ${plural(result.homeTaken, "Home check-in was", "Home check-ins were")} left in the cloud only, because this device already has one for ${result.homeTaken === 1 ? "that day" : "those days"}.` : "";
    said((!result.added ? "Nothing new was copied to this device."
      : `Copied ${plural(result.added, "check-in")} to this device.`)
      + (already ? ` ${plural(already, "check-in was", "check-ins were")} already here or deleted here.` : "") + homes);
  }, "The cloud check-ins couldn’t be copied.");

  function choose() {
    const store = readMoods(accountId);
    if (store.status !== "ready") { said("The check-ins on this device can’t be read, so nothing can be chosen.", true); return; }
    const items = [...store.checkins].sort((a, b) => b.day.localeCompare(a.day) || b.createdAt - a.createdAt).map(checkin => {
      const reason = cloudProblem(checkin, settings.limits);
      if (reason) return { checkin, disabled: true, note: `can’t be saved in the cloud: ${reason}` };
      return { checkin, note: checkin.uploadedAt !== null ? "saved to the cloud before" : "" };
    });
    if (!items.length) { said("There are no check-ins on this device to save.", true); return; }
    setReport(null);
    setPicking({ items });
  }

  // Sends the chosen check-ins in batches and reports each one. Only known fields are sent.
  async function upload(checkins, revive = []) {
    setBusy(true);
    setProblem("");
    const results = [];
    let stopped = "";
    let current = settings;
    try {
      for (const batch of importBatches(checkins, current.limits.import_batch)) {
        try {
          const answer = await importMoodCheckins(accountId, { generation: current.generation, checkins: batch.map(toCloud),
            revive: revive.filter(id => batch.some(item => item.id === id)) });
          results.push(...answer.results);
          current = answer.settings;
        } catch (error) {
          stopped = offline(error) ? "you’re offline" : error.code === "mood_sync_changed" ? "the cloud mood history changed on another device"
            : error.code === "mood_sync_off" ? "the cloud mood history was turned off" : error.message;
          if (error.moodSettings) current = error.moodSettings;
          const done = new Set(results.map(item => item.client_id));
          results.push(...checkins.filter(item => !done.has(item.id)).map(item => ({ client_id: item.id, status: "failed" })));
          break;
        }
      }
    } finally {
      const saved = results.filter(item => ["imported", "skipped"].includes(item.status)).map(item => item.client_id);
      if (saved.length) markUploaded(accountId, saved);
      onDeviceChanged();
      announce(accountId);
      if (live.current) {
        const byId = new Map(checkins.map(item => [item.id, item]));
        setSettings(current);
        setBusy(false);
        setPicking(null);
        setReport({ results, stopped, checkins });
        setHomes(results.filter(item => item.code === "mood_home_exists" && item.checkin)
          .map(item => ({ mine: byId.get(item.client_id), theirs: cloudCheckin(item.checkin) })).filter(item => item.mine));
      }
    }
  }

  function again(status, revive = false) {
    const ids = new Set(report.results.filter(item => item.status === status).map(item => item.client_id));
    upload(report.checkins.filter(item => ids.has(item.id)), revive ? [...ids] : []);
  }

  // A day with a Home check-in both here and in the cloud, after the user tried to save this device's. Keeping
  // the cloud's removes this device's. Using this device's deletes the cloud's and saves this device's in its
  // place, keeping it here too, like the other check-ins saved. "Decide later" leaves both.
  const settleHome = (pair, choice) => act(async () => {
    const { mine, theirs } = pair;
    if (choice === "mine") {
      await deleteMoodCheckin(accountId, theirs.id, theirs.version, settings.generation);
      announce(accountId);
      await createMoodCheckin(accountId, { ...toCloud(mine), generation: settings.generation });
      markUploaded(accountId, [mine.id]);
      onDeviceChanged();
      await load();
    } else if (choice === "theirs") {
      const removed = removeCheckin(accountId, mine.id, { base: mine.version });
      if (removed.error && removed.error !== "missing") throw new Error("This device’s check-in couldn’t be removed. Nothing else changed.");
      onDeviceChanged();
    }
    if (live.current) setHomes(previous => previous.filter(item => item !== pair));
    said(choice === "later" ? "Both check-ins are kept for now. Home and Mood Insights will ask again."
      : choice === "mine" ? "This device’s check-in is now the day’s Home check-in in the cloud." : "The cloud’s check-in is kept. This device’s was removed.");
  }, "That couldn’t be saved.");

  const used = settings && <p className="settings-caption">
    {plural(settings.checkin_count, "check-in")} of {settings.limits.checkins.toLocaleString()} ·{" "}
    {approximateSize(settings.note_bytes)} of notes, of {approximateSize(settings.limits.note_bytes).replace("about ", "")}</p>;
  const stored = settings && settings.checkin_count > 0;

  let body;
  if (status === "loading") body = <p className="settings-caption" role="status">Checking the cloud mood history…</p>;
  else if (status === "error") body = <p className="settings-error" role="alert">The cloud mood history’s settings couldn’t be loaded.{" "}
    <button className="text-button" onClick={load}>Try again</button></p>;
  else body = !settings.enabled ? <>
    {settings.available ? <>
      <ul className="diary-cloud-facts">
        <li>Turning it on uploads nothing. Check-ins go to the cloud only when you choose them, or when you choose the cloud for new check-ins.</li>
        <li>Cloud check-ins and their notes are stored in JoySide AI’s database for your account. They aren’t end-to-end encrypted, so the people who run JoySide AI and its hosting could technically read them.</li>
        <li>Cloud check-ins don’t expire. You can download or delete them at any time, even after turning this off.</li>
        <li>Nothing is analysed or sent to an AI provider unless you choose to talk a check-in through with a companion.</li>
        <li>This is separate from the cloud journal: agreeing to one doesn’t turn on the other.</li>
      </ul>
      <label className="diary-check"><input type="checkbox" checked={consent} onChange={event => setConsent(event.target.checked)}/>
        I understand, and I want to keep check-ins I choose in JoySide AI’s cloud.</label>
      <div className="settings-actions"><button className="button soft settings-action" disabled={!consent || busy} onClick={turnOn}>Turn on the cloud mood history</button></div>
    </> : <p className="settings-caption">The cloud mood history isn’t available on this server. Your check-ins stay on this device.</p>}
    {stored && <>{used}<p className="settings-caption">The cloud mood history is off. The check-ins already there can still be downloaded or deleted.</p></>}
  </> : <>
    <p className="settings-caption"><strong>On for your account.</strong> Check-ins stay where they were made unless you choose to save them in the cloud.</p>
    {used}
    {preferences.moodCloud ? <>
      <fieldset className="diary-cloud-default"><legend>Keep new check-ins on</legend>
        {[["device", "This device"], ["cloud", "Cloud mood history"]].map(([value, label]) => <label key={value}>
          <input type="radio" name="mood-new-checkins" value={value} checked={(preferences.moodNewCheckins ?? "device") === value}
            onChange={() => onPreferences({ moodNewCheckins: value })}/>{label}</label>)}
      </fieldset>
      <div className="settings-option"><div><strong>Save check-ins from this device</strong><p>Choose check-ins to copy to the cloud. They stay on this device too.</p></div>
        <button className="button soft settings-action" disabled={busy} onClick={choose}>Choose check-ins…</button></div>
      <div className="settings-option"><div><strong>Keep cloud check-ins on this device</strong><p>Copies cloud check-ins this device doesn’t have yet, with their notes.</p></div>
        <button className="button soft settings-action" disabled={busy || !stored} onClick={copyHere}>Copy to this device</button></div>
      <div className="settings-option"><div><strong>This device</strong><p>Stop showing the cloud mood history on this device. Nothing is deleted.</p></div>
        <button className="button soft settings-action" onClick={() => onPreferences({ moodCloud: false, moodNewCheckins: "device" })}>Stop showing here</button></div>
    </> : <div className="settings-option"><div><strong>This device</strong><p>The cloud mood history is on for your account, but this device doesn’t show it yet.</p></div>
      <button className="button soft settings-action" onClick={() => onPreferences({ moodCloud: true })}>Show it on this device</button></div>}
    <div className="settings-option"><div><strong>Turn off the cloud mood history</strong><p>Stops saving to the cloud from every device. Check-ins already there stay until you delete them.</p></div>
      <button className="button soft settings-action" disabled={busy} onClick={() => setConfirm("off")}>Turn off</button></div>
  </>;

  return <SettingsPanel title="Cloud mood history" icon="globe" description="Optional. Keep chosen check-ins in your JoySide AI account so they’re there on other devices.">
    {body}
    {status === "ready" && stored && <div className="settings-option"><div><strong>Cloud check-ins</strong><p>Download them as a backup, or delete them from the cloud. Check-ins on this device aren’t affected.</p></div>
      <div className="settings-actions diary-row-actions"><button className="button soft settings-action" disabled={busy} onClick={exportCloud}>Download</button>
        <button className="button soft settings-action settings-danger" disabled={busy} onClick={() => setConfirm("delete")}>Delete all</button></div></div>}
    {report && <Report report={report} onRevive={() => again("deleted", true)} onRetry={() => again("failed")}/>}
    {homes.length > 0 && <ul className="mood-home-choices" aria-label="Days with two Home check-ins">
      {homes.map(pair => <li key={pair.mine.id}>
        <p>{formatLocalDay(pair.mine.day)}: this device has <strong>{moodLabel(pair.mine.mood, language)}</strong>, the cloud has{" "}
          <strong>{moodLabel(pair.theirs.mood, language)}</strong>.</p>
        <div className="settings-actions">
          <button className="button soft" disabled={busy} onClick={() => settleHome(pair, "theirs")}>Keep the cloud’s</button>
          <button className="button soft" disabled={busy} onClick={() => settleHome(pair, "mine")}>Use this device’s</button>
          <button className="text-button" disabled={busy} onClick={() => settleHome(pair, "later")}>Decide later</button>
        </div>
      </li>)}
    </ul>}
    {message && <p className="settings-saved" role="status">{message}</p>}
    {problem && <p className="settings-error" role="alert">{problem}</p>}
    {confirm === "off" && <Dialog title="Turn off the cloud mood history?" className="settings-confirm" onClose={() => setConfirm(null)}>
      <p>Nothing more will be saved to the cloud, from any device. The {plural(settings.checkin_count, "check-in")} already there stay until you delete them, and you can still download or delete them here.</p>
      <div className="settings-actions"><button className="button soft" onClick={() => setConfirm(null)}>Cancel</button>
        <button className="button soft settings-danger" disabled={busy} onClick={turnOff}>Turn off</button></div>
    </Dialog>}
    {confirm === "delete" && <Dialog title="Delete all cloud check-ins?" className="settings-confirm" onClose={() => setConfirm(null)}>
      <p>This permanently deletes {plural(settings.checkin_count, "check-in")} and their notes from the cloud. Check-ins kept on your devices aren’t changed. Download them first if you may want them.</p>
      <div className="settings-actions"><button className="button soft" onClick={() => setConfirm(null)}>Cancel</button>
        <button className="button soft" disabled={busy} onClick={exportCloud}>Download first</button>
        <button className="button soft settings-danger" disabled={busy} onClick={removeAll}>Delete cloud check-ins</button></div>
    </Dialog>}
    {picking && <MoodImport title="Save check-ins to the cloud" items={picking.items} confirmLabel="Save to the cloud" busy={busy} language={language}
      intro="Choose check-ins to copy to your cloud mood history. They stay on this device too. Only the mood, intensity, note, date, time, time zone and where it was made are sent."
      onConfirm={chosen => upload(chosen)} onClose={() => setPicking(null)}>
      {settings && <p className="settings-caption">Cloud space: {plural(settings.checkin_count, "check-in")} of {settings.limits.checkins.toLocaleString()} used.</p>}
    </MoodImport>}
  </SettingsPanel>;
}
