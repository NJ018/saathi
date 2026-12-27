import { useEffect, useRef, useState } from "react";
import { localDay, monthStart } from "../../lib/dates";
import { download } from "../../lib/journal/backup";
import { homeTwins, mergeCheckins } from "../../lib/mood/cloud";
import { addDays, latestOf } from "../../lib/mood/insights";
import { recordedTime } from "../../lib/mood/time";
import useCloudMoods from "../../lib/mood/useCloudMoods";
import useMoods, { stampNow } from "../../lib/mood/useMoods";
import { moodLabel } from "../../lib/moods";
import Dialog from "../Dialog";
import ScreenLink from "../ScreenLink";
import { Icon } from "../Ui";
import MoodCalendar from "./MoodCalendar";
import { MoodCompanionCard, MoodPrompt, MoodSuggestions } from "./MoodCards";
import MoodCheckIn from "./MoodCheckIn";
import MoodConflicts from "./MoodConflicts";
import MoodDistribution from "./MoodDistribution";
import MoodHistory, { HISTORY_PAGE, noFilters } from "./MoodHistory";
import MoodArt from "./MoodArt";
import MoodRecordDialog from "./MoodRecordDialog";
import { MoodDiscuss, MoodShareActions } from "./MoodShare";
import MoodTimeline from "./MoodTimeline";
import { KeepKeepsake } from "../memory/KeepDialogs";

const CLOCK = "Not saved. Your device’s date looks wrong, so check its date and time and try again.";
const deviceErrors = {
  storage: "Not saved. Your browser isn’t letting JoySide AI keep moods right now.",
  conflict: "This check-in changed in another tab, so nothing was changed. The latest version is shown now.",
  deleted: "This check-in was deleted in another tab.",
  missing: "This check-in is no longer on this device.",
  "note-too-long": "The note is longer than 600 characters. Shorten it to save.",
  mood: "Choose one of the moods shown.",
  clock: CLOCK,
};
const deviceError = code => deviceErrors[code] ?? "Your saved moods on this device can’t be read, so nothing was changed.";

function useToday() {
  const [today, setToday] = useState(() => localDay(new Date()));
  useEffect(() => {
    const timer = setInterval(() => setToday(localDay(new Date())), 30_000);
    return () => clearInterval(timer);
  }, []);
  return today;
}

// The device's check-ins can't be read: nothing is changed until the user chooses, and a new history keeps a
// copy of the old data first.
function Unreadable({ moods }) {
  const [confirm, setConfirm] = useState(false);
  const [problem, setProblem] = useState("");
  if (moods.status === "unavailable") return <section className="insights-card mood-unreadable" role="alert">
    <h2>Check-ins on this device can’t be used</h2>
    <p>Your browser isn’t letting JoySide AI use its storage, so check-ins can’t be saved on this device or shown from it.</p>
  </section>;
  return <section className="insights-card mood-unreadable" role="alert">
    <h2>The check-ins on this device can’t be read</h2>
    <p>{moods.newer ? "They were saved by a newer version of JoySide AI. Update JoySide AI to see them, or download them."
      : "Nothing has been changed. You can download the saved data, or start a new history. A copy of the old data is kept until you remove it in Settings."}</p>
    <div className="settings-actions">
      <button type="button" className="button soft" onClick={() => { if (!download("joyside-ai-moods-unreadable.txt", moods.raw, "text/plain")) setProblem("This browser can’t download files here."); }}>Download the saved data</button>
      {!moods.newer && <button type="button" className="button soft" onClick={() => setConfirm(true)}>Start a new history</button>}
    </div>
    {problem && <p className="mood-save-failed">{problem}</p>}
    {confirm && <Dialog title="Start a new mood history?" className="settings-confirm" onClose={() => setConfirm(false)}>
      <p>A copy of the data that can’t be read is kept in this browser first. You can download or remove it in Settings › Mood Insights.</p>
      <div className="settings-actions"><button className="button soft" onClick={() => setConfirm(false)}>Cancel</button>
        <button className="button soft" onClick={() => {
          const result = moods.replaceUnreadable({ keepCopy: true });
          if (result.error) setProblem(result.error === "backup" ? "There isn’t room to keep a copy, so nothing was changed." : "This browser couldn’t start a new history.");
          setConfirm(false);
        }}>Keep a copy and start again</button></div>
    </Dialog>}
  </section>;
}

export default function MoodInsights({ accountId, language, preferences, rows, loading, error, navigate, onRetry, onChat, onDiary, onKept }) {
  const today = useToday();
  const moods = useMoods(accountId);
  const showCloud = Boolean(preferences?.moodCloud);
  const [earliest, setEarliest] = useState(null);
  // Cloud check-ins are loaded a year at a time: the last year, or from an earlier day the user moved to.
  const defaultFrom = addDays(today, -365);
  const from = earliest && earliest < defaultFrom ? earliest : defaultFrom;
  const to = [addDays(from, 365), addDays(today, 1)].sort()[0];
  const cloud = useCloudMoods(accountId, showCloud, { from, to });
  const [month, setMonth] = useState(() => monthStart(new Date()));
  const [filters, setFilters] = useState(noFilters);
  const [limit, setLimit] = useState(HISTORY_PAGE);
  const [opened, setOpened] = useState(null);
  const [discussing, setDiscussing] = useState(null);
  const [keeping, setKeeping] = useState(null);
  const [choosing, setChoosing] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  // The moment each check-in was first saved, so a retry sends the same check-in.
  const stamps = useRef(new Map());

  const readable = moods.status === "ready";
  const cloudReady = cloud?.status === "ready";
  const all = mergeCheckins(readable ? moods.checkins : [], cloudReady ? cloud.checkins : []);
  const twins = cloudReady && readable ? homeTwins(all) : [];
  const todays = all.filter(item => item.day === today);
  const shownMood = choosing || (todays.length ? latestOf(todays).mood : "");
  const open = opened && all.find(item => item.location === opened.location && item.id === opened.id);
  const newIn = showCloud && preferences?.moodNewCheckins === "cloud" ? "cloud" : "device";

  useEffect(() => { if (opened && !open) setOpened(null); }, [opened, open]);

  function reach(day) {
    if (day && (!earliest || day < earliest)) setEarliest(day);
  }

  function changeFilters(next) {
    setFilters(next);
    setLimit(HISTORY_PAGE);
    reach(next.from);
  }

  const cloudError = result => {
    if (result.conflict) { cloud.reload(); return "This check-in changed on another device, so nothing was changed. The latest version is shown now."; }
    return result.message;
  };

  async function save({ id, mood, intensity, note }) {
    let stamp = stamps.current.get(id);
    if (!stamp) {
      const now = stampNow();
      if (!now) return { error: CLOCK };
      stamp = { ...now, createdAt: Date.now() };
      stamps.current.set(id, stamp);
    }
    if (newIn === "cloud") {
      if (!cloud.writable) return { error: "Not saved. Your cloud mood history can’t be reached right now. Check your connection and try again." };
      const result = await cloud.create({ id, mood, intensity, note, source: "mood-insights", ...stamp });
      if (!result.checkin) return { error: `Not saved. ${cloudError(result)}` };
      stamps.current.delete(id);
      return { saved: `Saved in your cloud mood history at ${recordedTime(result.checkin)}.` };
    }
    const result = moods.createCheckin({ id, mood, intensity, note });
    if (result.error) return { error: deviceError(result.error) };
    stamps.current.delete(id);
    return { saved: `Saved on this device at ${recordedTime(result.checkin)}.` };
  }

  const deviceCopy = id => moods.checkins.find(item => item.id === id);

  async function saveChanges(item, changes) {
    if (item.location === "cloud") {
      const result = await cloud.update(item, changes);
      if (!result.checkin) return { error: cloudError(result), stale: Boolean(result.conflict) };
      // The copy kept on this device changes with it, so the two still show as one.
      const copy = item.copyKept && deviceCopy(item.clientId);
      if (copy && !moods.updateCheckin(copy.id, changes, copy.version).error) moods.markUploaded([copy.id]);
      return { ok: true };
    }
    const result = moods.updateCheckin(item.id, changes, item.version);
    return result.error ? { error: deviceError(result.error), stale: result.error === "conflict" } : { ok: true };
  }

  // Deleting a check-in deletes every copy of it that is shown as one.
  async function remove(item) {
    if (item.location === "cloud") {
      const result = await cloud.remove(item);
      if (!result.ok) return { error: cloudError(result), stale: Boolean(result.conflict) };
      if (item.copyKept) moods.removeCheckin(item.clientId);
      return { ok: true };
    }
    if (item.cloudTwin) {
      const result = await cloud.remove(item.cloudTwin);
      if (!result.ok) return { error: cloudError(result), stale: Boolean(result.conflict) };
    }
    const result = moods.removeCheckin(item.id, item.version);
    return result.error && result.error !== "missing" ? { error: deviceError(result.error), stale: result.error === "conflict" } : { ok: true };
  }

  async function syncTwin(item) {
    const result = await cloud.update(item.cloudTwin, { mood: item.mood, intensity: item.intensity ?? null, note: item.note ?? "" });
    if (!result.checkin) return { error: cloudError(result) };
    moods.markUploaded([item.id]);
    return { ok: true };
  }

  async function keep(pair, choice) {
    setBusy(true);
    try {
      if (choice === "mine") {
        const result = await cloud.remove(pair.theirs);
        setNotice(result.ok ? "Kept this device’s check-in. The cloud’s was deleted." : `Nothing changed. ${cloudError(result)}`);
      } else {
        const result = moods.removeCheckin(pair.mine.id, pair.mine.version);
        setNotice(result.error ? `Nothing changed. ${deviceError(result.error)}` : "Kept the cloud’s check-in. This device’s was removed.");
      }
    } finally { setBusy(false); }
  }

  const openDiary = intent => onDiary ? onDiary(intent) : navigate("my-diary");

  let where = "Saved on this device only.";
  if (showCloud) {
    if (cloud.status === "loading") where = "Checking your cloud mood history…";
    else if (cloud.status === "error") where = cloud.error;
    else if (!cloud.writable) where = "Your cloud mood history is off. Check-ins already there are shown, and new ones can’t be saved there.";
    else where = newIn === "cloud" ? "New check-ins are saved in your cloud mood history. Check-ins on this device are shown too."
      : "New check-ins are saved on this device. Your cloud mood history is shown too.";
  }
  const cloudBlocked = newIn === "cloud" && (cloud?.status === "loading" || (cloudReady && !cloud.writable));
  const blockedReason = cloud?.status === "loading" ? "Checking your cloud mood history…"
    : "Your cloud mood history is off, so new check-ins can’t be saved there. Turn it on, or keep new check-ins on this device, in Settings.";
  const nothing = readable && !all.length && (!showCloud || cloudReady);
  const openItem = item => setOpened({ location: item.location, id: item.id });
  // Talking about a check-in replaces its dialog, with the note as it was shown there.
  const discussItem = (item, note) => { setOpened(null); setDiscussing({ checkin: item, note }); };
  // A copy of the note in the scrapbook, only when the user asks for one.
  const keepItem = (item, note) => { setOpened(null); setKeeping({ checkin: item, note }); };

  return <main className="screen-page mood-insights" tabIndex={-1}>
    <div className="insights-content">
      <header className="insights-header">
        <MoodArt className="mood-art-header"/>
        <div><h1>Mood Insights</h1><p>Make a little room for how you feel.</p></div>
        <div className="insights-where"><Icon name={showCloud ? "globe" : "lock"} size={16}/><p>{where}</p>
          <ScreenLink to="settings" search="?section=mood-insights" navigate={navigate} className="text-button">Storage and privacy</ScreenLink></div>
      </header>
      {!readable && <Unreadable moods={moods}/>}
      <MoodConflicts conflicts={moods.conflicts} language={language} onResolve={moods.resolveConflict}/>
      {twins.length > 0 && <section className="mood-home-choices insights-card" aria-label="Days with two Home check-ins">
        {twins.map(pair => <div key={pair.day} role="group" aria-label={`Two Home check-ins on ${pair.day}`}>
          <p>{pair.day === today ? "Today" : pair.day} has a Home check-in on this device (<strong>{moodLabel(pair.mine.mood, language)}</strong>) and another in your cloud mood history
            {" "}(<strong>{moodLabel(pair.theirs.mood, language)}</strong>). Which should be kept? The other is deleted.</p>
          <div className="settings-actions"><button className="button soft" disabled={busy} onClick={() => keep(pair, "mine")}>Keep this device’s</button>
            <button className="button soft" disabled={busy} onClick={() => keep(pair, "theirs")}>Keep the cloud’s</button></div>
        </div>)}
      </section>}
      {notice && <p className="mood-notice" role="status">{notice}</p>}
      <div className="insights-grid">
        <div className="insights-main">
          <MoodCheckIn language={language} onSave={save} onMood={setChoosing} disabled={(!readable && newIn === "device") || cloudBlocked}
            disabledReason={cloudBlocked ? blockedReason : "Check-ins can’t be saved on this device right now."}
            saveLabel={newIn === "cloud" ? "Your check-in is saved in your cloud mood history." : "Your check-in stays on this device."}/>
          {nothing ? <section className="insights-card mood-empty" aria-labelledby="mood-empty-title">
            <h2 id="mood-empty-title">Every feeling has a place here.</h2>
            <p>Start with how you feel today. Your week, calendar and history will appear as you check in.</p>
          </section> : <>
            <MoodTimeline checkins={all} today={today} language={language} onOpen={openItem} onRange={reach}/>
            <MoodDistribution checkins={all} today={today} language={language}/>
            <MoodHistory checkins={all} filters={filters} limit={limit} showWhere={showCloud} language={language}
              onFilters={changeFilters} onMore={() => setLimit(value => value + HISTORY_PAGE)} onOpen={openItem}/>
          </>}
        </div>
        <aside className="insights-side" aria-label="Ideas and reflection">
          <MoodCalendar checkins={all} month={month} today={today} language={language} selectedDay={filters.from && filters.from === filters.to ? filters.from : ""}
            onMonth={next => { setMonth(next); reach(localDay(next)); }} onDay={day => changeFilters(day ? { ...filters, from: day, to: day } : { ...filters, from: "", to: "" })}/>
          <MoodSuggestions mood={shownMood} today={today} language={language} navigate={navigate} onDiary={openDiary}/>
          <MoodPrompt today={today} language={language} onWrite={prompt => openDiary({ prompt })}/>
          <MoodCompanionCard mood={shownMood} rows={rows} loading={loading} error={error} onRetry={onRetry} onChat={onChat}/>
        </aside>
      </div>
    </div>
    {open && <MoodRecordDialog key={`${open.location}:${open.id}`} checkin={open} language={language} onClose={() => setOpened(null)}
      onLoadNote={item => cloud.readNote(item)} onSave={saveChanges} onDelete={remove} onSyncTwin={syncTwin}>
      {note => <MoodShareActions checkin={open} note={note} language={language} onDiary={openDiary} onDiscuss={discussItem} onKeep={keepItem}/>}
    </MoodRecordDialog>}
    {keeping && <KeepKeepsake accountId={accountId} title="Keep this reflection" origin="mood" text={keeping.note} day={keeping.checkin.day}
      mood={keeping.checkin.mood} heading={moodLabel(keeping.checkin.mood, language)} onOpen={onKept} onClose={() => setKeeping(null)}/>}
    {discussing && <MoodDiscuss accountId={accountId} checkin={discussing.checkin} note={discussing.note} rows={rows} loading={loading}
      error={error} language={language} onRetry={onRetry} onClose={() => setDiscussing(null)}/>}
  </main>;
}
