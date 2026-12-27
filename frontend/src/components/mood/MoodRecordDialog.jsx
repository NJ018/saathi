import { useEffect, useId, useState } from "react";
import { formatLocalDay } from "../../lib/dates";
import { NOTE_CHARS, isQuickSource, noteLength } from "../../lib/mood/store";
import { recordedTime } from "../../lib/mood/time";
import { intensityLabel, moodLabel, moodsFor } from "../../lib/moods";
import Dialog from "../Dialog";
import { MoodFace } from "../Ui";
import { IntensityChoice, MoodChoices, NoteField } from "./MoodCheckIn";
import { faceFor } from "./MoodTimeline";

const SOURCES = { home: "Home", "legacy-home": "Home, before Mood Insights", "mood-insights": "Mood Insights" };

export function keptWhere(item) {
  if (item.location === "cloud") return item.copyKept ? "Your cloud mood history, with a copy on this device" : "Your cloud mood history";
  return item.cloudTwin ? "This device. It changed here after it was saved to the cloud, so the cloud has an older version." : "This device";
}

// One check-in: everything about it, its note (fetched only now for a cloud check-in), and changing or
// deleting it. Its date, time and where it was made never change. `children` are further actions.
export default function MoodRecordDialog({ checkin, language, onLoadNote, onSave, onDelete, onSyncTwin, onClose, children }) {
  const id = useId();
  const [note, setNote] = useState(checkin.location === "cloud" ? checkin.note : checkin.note ?? "");
  const [noteProblem, setNoteProblem] = useState("");
  const [mode, setMode] = useState("view");
  const [form, setForm] = useState(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [done, setDone] = useState("");
  const mood = faceFor(checkin.mood, language);
  const options = moodsFor(language, { quick: isQuickSource(checkin.source) });
  const noteReady = note !== null;

  // The note shown is the latest version's. A device check-in carries its note; a cloud list doesn't, so a
  // cloud note is read when the check-in opens and again whenever it changes (after a conflict, say).
  useEffect(() => {
    if (typeof checkin.note === "string") { setNote(checkin.note); return undefined; }
    if (!checkin.hasNote) { setNote(""); return undefined; }
    let live = true;
    setNote(null);
    setNoteProblem("");
    onLoadNote(checkin).then(result => {
      if (!live) return;
      if (result.note !== undefined) setNote(result.note);
      else setNoteProblem(result.message ?? "This note couldn’t be loaded.");
    });
    return () => { live = false; };
  }, [checkin.id, checkin.version]);

  async function run(work) {
    setBusy(true);
    setProblem("");
    try {
      const result = await work();
      if (result?.error) setProblem(result.error);
      // It changed elsewhere first: show that version, as the message says, not the edit that wasn't saved.
      if (result?.stale) setMode("view");
      return result;
    } finally { setBusy(false); }
  }

  function startEdit() {
    setForm({ mood: checkin.mood, intensity: checkin.intensity ?? null, note: note ?? "" });
    setDone("");
    setMode("edit");
  }

  async function save(event) {
    event.preventDefault();
    const changes = {};
    if (form.mood !== checkin.mood) changes.mood = form.mood;
    if (form.intensity !== (checkin.intensity ?? null)) changes.intensity = form.intensity;
    if (form.note !== (note ?? "")) changes.note = form.note;
    if (!Object.keys(changes).length) { setMode("view"); return; }
    const result = await run(() => onSave(checkin, changes));
    if (result?.ok) {
      if ("note" in changes) setNote(changes.note);
      setMode("view");
      setDone("Changes saved.");
    }
  }

  async function remove() {
    const result = await run(() => onDelete(checkin));
    if (result?.ok) onClose();
  }

  async function sync() {
    const result = await run(() => onSyncTwin(checkin));
    if (result?.ok) setDone("This version is now saved in your cloud mood history.");
  }

  const both = checkin.copyKept || checkin.cloudTwin;
  const title = `${moodLabel(checkin.mood, language)}, ${formatLocalDay(checkin.day, { weekday: "long", month: "long", day: "numeric" })}`;

  return <Dialog title={title} className="mood-record" onClose={onClose}>
    {mode === "edit" ? <form onSubmit={save} autoComplete="off">
      <MoodChoices options={options} value={form.mood} name={`${id}-mood`} legend="Mood" disabled={busy}
        onChange={value => setForm(previous => ({ ...previous, mood: value }))}/>
      {isQuickSource(checkin.source) && <p className="mood-record-hint">Home check-ins use Home’s five moods.</p>}
      <IntensityChoice value={form.intensity} name={`${id}-intensity`} language={language} onChange={value => setForm(previous => ({ ...previous, intensity: value }))}/>
      <NoteField id={`${id}-note`} value={form.note} onChange={value => setForm(previous => ({ ...previous, note: value }))}/>
      <p className="mood-record-hint">The date and time stay as they were.</p>
      <div className="settings-actions">
        <button type="button" className="button soft" disabled={busy} onClick={() => { setMode("view"); setProblem(""); }}>Cancel</button>
        <button type="submit" className="button primary" disabled={busy || noteLength(form.note) > NOTE_CHARS}>{busy ? "Saving…" : "Save changes"}</button>
      </div>
    </form> : <>
      <div className="mood-record-head" data-mood={mood.id}><MoodFace mood={mood} size={40}/><strong>{mood.label}</strong></div>
      <dl className="mood-record-facts">
        <div><dt>Date</dt><dd>{formatLocalDay(checkin.day)}</dd></div>
        <div><dt>Time</dt><dd>{recordedTime(checkin) ?? "Not recorded"}</dd></div>
        <div><dt>Intensity</dt><dd>{checkin.intensity ? `${checkin.intensity} of 5, ${intensityLabel(checkin.intensity, language)}` : intensityLabel(null, language)}</dd></div>
        <div><dt>Made in</dt><dd>{SOURCES[checkin.source] ?? "A part of JoySide AI this version doesn’t know"}</dd></div>
        <div><dt>Kept on</dt><dd>{keptWhere(checkin)}</dd></div>
      </dl>
      <div className="mood-record-note"><h3>Note</h3>
        {noteProblem ? <p role="alert">{noteProblem}</p> : !noteReady ? <p role="status">Loading the note…</p>
          : note ? <p className="mood-note-text">{note}</p> : <p className="mood-muted">No note.</p>}
      </div>
      {mode === "delete" ? <div className="mood-record-confirm" role="group" aria-label="Delete this check-in?">
        <p>{both ? "This permanently deletes the check-in from this device and from your cloud mood history." : checkin.location === "cloud"
          ? "This permanently deletes the check-in from your cloud mood history." : "This permanently deletes the check-in from this device."} It can’t be undone.</p>
        <div className="settings-actions"><button type="button" className="button soft" disabled={busy} onClick={() => setMode("view")}>Cancel</button>
          <button type="button" className="button soft settings-danger" disabled={busy} onClick={remove}>Delete check-in</button></div>
      </div> : <div className="settings-actions mood-record-actions">
        <button type="button" className="button soft" disabled={busy || !noteReady} onClick={startEdit}>Edit</button>
        {checkin.cloudTwin && <button type="button" className="button soft" disabled={busy} onClick={sync}>Save this version to the cloud</button>}
        <button type="button" className="button soft settings-danger" disabled={busy} onClick={() => { setDone(""); setMode("delete"); }}>Delete</button>
      </div>}
      {children && noteReady && mode === "view" && children(note)}
    </>}
    <p role="status" className="mood-save-done">{done}</p>
    {problem && <p role="alert" className="mood-save-failed">{problem}</p>}
  </Dialog>;
}
