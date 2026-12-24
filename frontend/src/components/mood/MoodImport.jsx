import { useId, useState } from "react";
import { formatLocalDay } from "../../lib/dates";
import { utf8Bytes } from "../../lib/journal/entries";
import { recordedTime } from "../../lib/mood/time";
import { moodLabel } from "../../lib/moods";
import { approximateSize } from "../diary/DiaryImport";
import Dialog from "../Dialog";

const shortDay = day => formatLocalDay(day, { month: "short", day: "numeric", year: "numeric" });

function dateRange(checkins) {
  const days = checkins.map(item => item.day).sort();
  if (!days.length) return "";
  return days[0] === days.at(-1) ? shortDay(days[0]) : `${shortDay(days[0])} to ${shortDay(days.at(-1))}`;
}

// Lets the user choose check-ins to save to the cloud, with nothing chosen to begin with, and shows what
// they chose before anything is sent. `items` are `{ checkin, note, disabled }`; check-ins that can't be
// saved are listed with the reason. Note text is never shown here, only whether there is one.
export default function MoodImport({ title, intro, items, confirmLabel, busy, error, language, onConfirm, onClose, children }) {
  const listId = useId();
  const choosable = items.filter(item => !item.disabled);
  const [chosen, setChosen] = useState(() => new Set());
  const selected = choosable.filter(item => chosen.has(item.checkin.id)).map(item => item.checkin);
  const notes = selected.filter(item => item.note).length;
  const bytes = selected.reduce((sum, item) => sum + utf8Bytes(item.note ?? ""), 0);

  function toggle(id, on) {
    setChosen(previous => {
      const next = new Set(previous);
      if (on) next.add(id); else next.delete(id);
      return next;
    });
  }

  return <Dialog title={title} className="mood-import settings-confirm" onClose={onClose}>
    {intro && <p>{intro}</p>}
    <div className="diary-import-tools">
      <button type="button" className="text-button" disabled={busy || selected.length === choosable.length}
        onClick={() => setChosen(new Set(choosable.map(item => item.checkin.id)))}>Select all</button>
      <button type="button" className="text-button" disabled={busy || !selected.length} onClick={() => setChosen(new Set())}>Select none</button>
    </div>
    <ul className="diary-import-list" id={listId} aria-label="Check-ins to save">
      {items.map(({ checkin, note, disabled }) => {
        const time = recordedTime(checkin) ?? "time not recorded";
        const details = [shortDay(checkin.day), time, checkin.note ? "with a note" : "no note", note].filter(Boolean).join(" · ");
        return <li key={checkin.id}>
          <label><input type="checkbox" disabled={disabled || busy} checked={!disabled && chosen.has(checkin.id)}
            onChange={event => toggle(checkin.id, event.target.checked)}/>
            <span><strong>{moodLabel(checkin.mood, language)}</strong><small>{details}</small></span></label>
        </li>;
      })}
    </ul>
    <p className="diary-import-summary" role="status" aria-controls={listId}>
      {selected.length ? `${selected.length} ${selected.length === 1 ? "check-in" : "check-ins"} selected · ${dateRange(selected)} · `
        + `${notes} with a note${notes ? ` (${approximateSize(bytes)})` : ""}` : "No check-ins selected."}</p>
    {children}
    {error && <p className="settings-error" role="alert">{error}</p>}
    <div className="settings-actions"><button type="button" className="button soft" onClick={onClose}>Cancel</button>
      <button type="button" className="button primary" disabled={busy || !selected.length} onClick={() => onConfirm(selected)}>{confirmLabel}</button></div>
  </Dialog>;
}
