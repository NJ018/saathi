import { useId, useState } from "react";
import { formatLocalDay } from "../../lib/dates";
import { entryTitle, utf8Bytes } from "../../lib/journal/entries";
import Dialog from "../Dialog";

export function approximateSize(bytes) {
  if (bytes < 1024) return `${bytes} bytes`;
  if (bytes < 1024 * 1024) return `about ${Math.round(bytes / 1024)} KB`;
  return `about ${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

export const entryBytes = entry => utf8Bytes(entry.title) + utf8Bytes(entry.body) + entry.tags.reduce((sum, tag) => sum + utf8Bytes(tag), 0);

function dateRange(entries) {
  const days = entries.map(entry => entry.day).sort();
  if (!days.length) return "";
  const first = formatLocalDay(days[0], { month: "short", day: "numeric", year: "numeric" });
  const last = formatLocalDay(days.at(-1), { month: "short", day: "numeric", year: "numeric" });
  return first === last ? first : `${first} to ${last}`;
}

// Lets the user choose which entries to bring in, and shows what they chose before anything changes.
// `items` are `{ entry, note, disabled }`; entries that can't be brought in are listed with the reason.
// `selectAll` chooses everything to begin with; uploads start with nothing chosen.
export default function DiaryImport({ title, intro, items, confirmLabel, busy, error, selectAll = true, onConfirm, onClose, children }) {
  const listId = useId();
  const choosable = items.filter(item => !item.disabled);
  const [chosen, setChosen] = useState(() => new Set(selectAll ? choosable.map(item => item.entry.id) : []));
  const selected = choosable.filter(item => chosen.has(item.entry.id)).map(item => item.entry);
  const bytes = selected.reduce((sum, entry) => sum + entryBytes(entry), 0);

  function toggle(id, on) {
    setChosen(previous => {
      const next = new Set(previous);
      if (on) next.add(id); else next.delete(id);
      return next;
    });
  }

  return <Dialog title={title} className="diary-import settings-confirm" onClose={onClose}>
    {intro && <p>{intro}</p>}
    <div className="diary-import-tools">
      <button type="button" className="text-button" disabled={busy || selected.length === choosable.length}
        onClick={() => setChosen(new Set(choosable.map(item => item.entry.id)))}>Select all</button>
      <button type="button" className="text-button" disabled={busy || !selected.length} onClick={() => setChosen(new Set())}>Select none</button>
    </div>
    <ul className="diary-import-list" id={listId} aria-label="Entries to import">
      {items.map(({ entry, note, disabled }) => <li key={entry.id}>
        <label><input type="checkbox" disabled={disabled || busy} checked={!disabled && chosen.has(entry.id)} onChange={event => toggle(entry.id, event.target.checked)}/>
          <span><strong>{entryTitle(entry)}</strong><small>{formatLocalDay(entry.day, { month: "short", day: "numeric", year: "numeric" })}{note ? ` · ${note}` : ""}</small></span></label>
      </li>)}
    </ul>
    <p className="diary-import-summary" role="status" aria-controls={listId}>
      {selected.length ? `${selected.length} ${selected.length === 1 ? "entry" : "entries"} selected · ${dateRange(selected)} · ${approximateSize(bytes)}`
        : "No entries selected."}</p>
    {children}
    {error && <p className="settings-error" role="alert">{error}</p>}
    <div className="settings-actions"><button type="button" className="button soft" onClick={onClose}>Cancel</button>
      <button type="button" className="button primary" disabled={busy || !selected.length} onClick={() => onConfirm(selected)}>{confirmLabel}</button></div>
  </Dialog>;
}
