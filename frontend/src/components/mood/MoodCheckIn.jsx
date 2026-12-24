import { useId, useState } from "react";
import { NOTE_CHARS, noteLength } from "../../lib/mood/store";
import { intensityLabels, moodsFor } from "../../lib/moods";
import { Icon, MoodFace } from "../Ui";
import MoodArt from "./MoodArt";

// The detailed check-in: one of ten moods, then optionally how strong it is and a note. A check-in is shown
// as saved only once it is. A retry of the same check-in reuses its ID, so it is never saved twice.
export function MoodChoices({ options, value, onChange, name, legend, describedBy, disabled }) {
  const rows = [options.filter(mood => mood.quick), options.filter(mood => !mood.quick)].filter(row => row.length);
  return <fieldset className="mood-choices" aria-describedby={describedBy} disabled={disabled}>
    <legend>{legend}</legend>
    <div className="mood-choice-grid">{rows.map((row, index) => <div className="mood-choice-row" key={index}>
      {row.map(mood => <label className="mood-choice" key={mood.id} data-mood={mood.id} data-tone={mood.tone}>
        <input className="sr-only" type="radio" name={name} value={mood.id} checked={value === mood.id} onChange={() => onChange(mood.id)}/>
        <MoodFace mood={mood} size={34}/><span>{mood.label}</span>
      </label>)}
    </div>)}</div>
  </fieldset>;
}

export function IntensityChoice({ value, onChange, name, language }) {
  const labels = intensityLabels(language);
  return <fieldset className="mood-intensity">
    <legend>How strong is the feeling? <small>Optional</small></legend>
    <div>{labels.map((label, index) => <label key={label}>
      <input type="radio" className="sr-only" name={name} value={index + 1} checked={value === index + 1}
        aria-label={`${index + 1} of 5, ${label}`} onChange={() => onChange(index + 1)}/>
      <span aria-hidden="true">{index + 1}</span>
    </label>)}
    {value !== null && <button type="button" className="text-button" onClick={() => onChange(null)}>Clear intensity</button>}</div>
    <p>{value !== null ? labels[value - 1] : "1 is very mild. 5 is very strong. Leave it blank if you’d rather not say."}</p>
  </fieldset>;
}

export function NoteField({ value, onChange, id }) {
  const length = noteLength(value);
  const over = length > NOTE_CHARS;
  return <div className="mood-note-field">
    <label htmlFor={id}>A note <small>Optional</small></label>
    <textarea id={id} rows={3} value={value} aria-describedby={`${id}-count`} aria-invalid={over || undefined}
      placeholder="What was happening around you?" onChange={event => onChange(event.target.value)}/>
    <p id={`${id}-count`} className={over ? "mood-note-over" : undefined}>
      {over ? `${length.toLocaleString()} of ${NOTE_CHARS} characters. Shorten the note to save it.` : `${length} of ${NOTE_CHARS} characters`}</p>
  </div>;
}

export default function MoodCheckIn({ language, saveLabel, disabled, disabledReason, onSave, onMood }) {
  const id = useId();
  const [mood, setMood] = useState("");
  const [open, setOpen] = useState(false);
  const [intensity, setIntensity] = useState(null);
  const [note, setNote] = useState("");
  const [pending, setPending] = useState(null);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState({ text: "", failed: false });
  const options = moodsFor(language);
  const over = noteLength(note) > NOTE_CHARS;

  function edit(change) {
    change();
    setPending(null);
    setStatus({ text: "", failed: false });
  }

  async function save(event) {
    event.preventDefault();
    if (!mood || over || busy) return;
    const checkin = pending ?? { id: crypto.randomUUID(), mood, intensity, note };
    setPending(checkin);
    setBusy(true);
    const result = await onSave(checkin);
    setBusy(false);
    if (result.error) { setStatus({ text: result.error, failed: true }); return; }
    setMood("");
    onMood?.("");
    setIntensity(null);
    setNote("");
    setOpen(false);
    setPending(null);
    setStatus({ text: result.saved, failed: false });
  }

  function skipDetails() {
    edit(() => { setIntensity(null); setNote(""); setOpen(false); });
  }

  return <section className="insights-card mood-check-in" aria-labelledby={`${id}-title`}>
    <MoodArt className="mood-art-check"/>
    <div className="mood-check-heading"><span aria-hidden="true"><Icon name="sun" size={23}/></span><div>
      <h2 id={`${id}-title`}>How are you feeling?</h2>
      <p id={`${id}-where`}>{disabled ? disabledReason : saveLabel}</p>
    </div></div>
    <form autoComplete="off" onSubmit={save}>
      <MoodChoices options={options} value={mood} name={`${id}-mood`} legend="Choose a mood" describedBy={`${id}-where`} disabled={disabled || busy}
        onChange={value => edit(() => { setMood(value); onMood?.(value); })}/>
      {open ? <div className="mood-check-details" id={`${id}-details`}>
        <IntensityChoice value={intensity} name={`${id}-intensity`} language={language} onChange={value => edit(() => setIntensity(value))}/>
        <NoteField id={`${id}-note`} value={note} onChange={value => edit(() => setNote(value))}/>
      </div> : <button type="button" className="text-button mood-more" aria-expanded="false" aria-controls={`${id}-details`}
        disabled={disabled} onClick={() => setOpen(true)}>Add more <small>(optional)</small><Icon name="chevron" size={15}/></button>}
      <div className="mood-check-actions">
        <button type="submit" className="button primary" disabled={disabled || busy || !mood || over}>{busy ? "Saving…" : "Save check-in"}</button>
        {open && !note && <button type="button" className="button soft" disabled={busy} onClick={skipDetails}>Skip details</button>}
        <p role="status" className="mood-save-done">{status.failed ? "" : status.text}</p>
        {status.failed && <p role="alert" className="mood-save-failed">{status.text}</p>}
      </div>
    </form>
  </section>;
}
