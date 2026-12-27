import { useId, useState } from "react";
import { formatLocalDay } from "../../lib/dates";
import { deviceZone, EVENT_CATEGORIES, EVENT_STATUSES, GOAL_STATUSES, label, LIMITS, length } from "../../lib/scrapbook/records";
import Dialog from "../Dialog";

export const problems = {
  title: "Give it a title.",
  "title-too-long": `Keep the title to ${LIMITS.title} characters.`,
  "description-too-long": "Keep the description to 1,000 characters.",
  "reflection-too-long": "Keep the reflection to 1,000 characters.",
  "caption-too-long": `Keep the caption to ${LIMITS.caption} characters.`,
  text: "Write something to keep.",
  "text-too-long": "This is over 2,000 characters. Choose a shorter piece: nothing is cut.",
  date: "Choose a date.",
  time: "Enter the time as hours and minutes.",
  "time-zone": "That time zone isn’t recognised.",
  tags: "Use up to five tags.",
  "tag-too-long": `Keep each tag to ${LIMITS.tag} characters.`,
  limit: "The scrapbook holds 1,000 items. Delete some before adding more.",
  full: "This browser’s storage is full, so this wasn’t saved. Nothing was removed to make room.",
  storage: "Your browser didn’t let JoySide AI save this. Nothing was changed.",
  conflict: "This changed in another tab. The latest version is shown, so check it and try again.",
  deleted: "This was deleted in another tab.",
  missing: "This isn’t in the scrapbook any more.",
  duplicate: "You’ve already kept this moment.",
  unavailable: "The scrapbook on this device can’t be used, so nothing was saved.",
  invalid: "The scrapbook on this device can’t be read, so nothing was saved.",
  unsupported: "The scrapbook on this device can’t be read, so nothing was saved.",
};
export const problemText = code => problems[code] ?? "Choose one of the options.";

const zones = () => {
  try { return Intl.supportedValuesOf("timeZone"); } catch { return [deviceZone()].filter(Boolean); }
};

export function Counted({ label: name, value, max, multiline = false, rows = 3, required = false, onChange }) {
  const id = useId();
  const over = length(value) > max;
  const Input = multiline ? "textarea" : "input";
  return <div className="memory-edit-input scrapbook-field">
    <label htmlFor={id}>{name}{required ? "" : " (optional)"}</label>
    <Input id={id} value={value} rows={multiline ? rows : undefined} aria-describedby={`${id}-count`} aria-invalid={over || undefined}
      onChange={event => onChange(event.target.value)}/>
    <small id={`${id}-count`} data-over={over || undefined}>{length(value)} / {max.toLocaleString()}</small>
  </div>;
}

function Choice({ label: name, value, options, onChange, optional }) {
  const id = useId();
  return <div className="memory-edit-input scrapbook-field"><label htmlFor={id}>{name}</label>
    <select id={id} value={value} onChange={event => onChange(event.target.value)}>
      {optional && <option value="">{optional}</option>}
      {options.map(([key, text]) => <option key={key} value={key}>{text}</option>)}
    </select></div>;
}

function Day({ label: name, value, onChange, optional = false }) {
  const id = useId();
  return <div className="memory-edit-input scrapbook-field"><label htmlFor={id}>{name}{optional ? " (optional)" : ""}</label>
    <input id={id} type="date" value={value} onChange={event => onChange(event.target.value)}/></div>;
}

const blank = (type, today) => ({
  event: { title: "", date: today, time: "", timeZone: deviceZone() ?? "", category: "other", companion: "", status: "upcoming", description: "" },
  goal: { title: "", description: "", targetDate: "", status: "not_started" },
  achievement: { title: "", date: today, reflection: "", goalId: "" },
  keepsake: { title: "", text: "", day: "" },
}[type]);

function startFrom(type, record, today) {
  if (!record) return blank(type, today);
  if (type === "moment") return { caption: record.caption ?? "", tags: (record.tags ?? []).join(", ") };
  const fields = { ...blank(type, today) };
  for (const key of Object.keys(fields)) if (record[key] !== undefined) fields[key] = record[key] ?? "";
  if (type === "event" && !record.time) fields.timeZone = deviceZone() ?? "";
  return fields;
}

// What is saved: empty optional fields become null, and a moment's tags are split at commas.
function saved(type, fields) {
  const optional = value => value === "" ? null : value;
  if (type === "moment") return { caption: fields.caption, tags: fields.tags.split(",").map(tag => tag.trim()).filter(Boolean) };
  if (type === "event") return { ...fields, time: optional(fields.time), timeZone: fields.time ? optional(fields.timeZone) : null, companion: optional(fields.companion) };
  if (type === "goal") return { ...fields, targetDate: optional(fields.targetDate) };
  if (type === "achievement") return { ...fields, goalId: optional(fields.goalId) };
  return { ...fields, day: optional(fields.day) };
}

const titles = { event: ["New event", "Edit event"], goal: ["New goal", "Edit goal"], achievement: ["New achievement", "Edit achievement"],
  keepsake: ["New keepsake", "Edit keepsake"], moment: ["", "Edit moment"] };

// Adds or edits one record. A new record's ID is made once, when the form opens, so saving twice writes the same
// record. `onSave(fields, id)` returns the store's result; the dialog closes only when the write succeeded.
export function RecordEditor({ type, record, initial, today, companions, goals, language, onSave, onClose }) {
  const [fields, setFields] = useState(() => ({ ...startFrom(type, record, today), ...(!record && initial) }));
  const [id] = useState(() => record?.id ?? crypto.randomUUID());
  const [error, setError] = useState("");
  const set = key => value => setFields(previous => ({ ...previous, [key]: value }));
  const zoneList = type === "event" ? [...new Set([fields.timeZone, ...zones()].filter(Boolean))] : [];

  function submit(event) {
    event.preventDefault();
    const result = onSave(saved(type, fields), id);
    if (result?.error) setError(problemText(result.error));
  }

  return <Dialog title={titles[type][record ? 1 : 0]} className="memory-dialog scrapbook-dialog" onClose={onClose}>
    <p>Kept on this device only. Companions never see it.</p>
    <form onSubmit={submit} noValidate>
      {type === "moment" && <blockquote>{record.text}</blockquote>}
      {type === "moment" && <p className="scrapbook-note">The kept words stay exactly as they were. You can change the caption and tags.</p>}
      {type !== "moment" && <Counted label="Title" value={fields.title} max={LIMITS.title} required={type !== "keepsake"} onChange={set("title")}/>}
      {type === "keepsake" && <Counted label="What you want to keep" value={fields.text} max={LIMITS.text} multiline rows={6} required onChange={set("text")}/>}
      {type === "event" && <>
        <Day label="Date" value={fields.date} onChange={set("date")}/>
        <div className="memory-edit-input scrapbook-field"><label htmlFor={`${id}-time`}>Time (optional)</label>
          <input id={`${id}-time`} type="time" value={fields.time} onChange={event => set("time")(event.target.value)}/></div>
        {fields.time && <Choice label="Time zone" value={fields.timeZone} options={zoneList.map(zone => [zone, zone])} onChange={set("timeZone")}/>}
        <Choice label="Kind of event" value={fields.category} onChange={set("category")}
          options={[...new Set([...EVENT_CATEGORIES, fields.category])].map(key => [key, label(key, language)])}/>
        <Choice label="Companion (optional)" value={fields.companion} optional="No companion" onChange={set("companion")}
          options={companions.map(companion => [companion.key, companion.name])}/>
        {record && <Choice label="Status" value={fields.status} onChange={set("status")}
          options={[...new Set([...EVENT_STATUSES, fields.status])].map(key => [key, label(key, language)])}/>}
      </>}
      {type === "goal" && <>
        <Day label="Target date" value={fields.targetDate} optional onChange={set("targetDate")}/>
        <Choice label="Status" value={fields.status} onChange={set("status")}
          options={[...new Set([...GOAL_STATUSES, fields.status])].map(key => [key, label(key, language)])}/>
      </>}
      {type === "achievement" && <>
        <Day label="Date" value={fields.date} onChange={set("date")}/>
        {goals.length > 0 && <Choice label="Linked goal (optional)" value={fields.goalId} optional="No linked goal" onChange={set("goalId")}
          options={goals.map(goal => [goal.id, goal.title])}/>}
      </>}
      {type === "keepsake" && <Day label="Day" value={fields.day} optional onChange={set("day")}/>}
      {(type === "event" || type === "goal") && <Counted label="Description" value={fields.description} max={LIMITS.description} multiline onChange={set("description")}/>}
      {type === "achievement" && <Counted label="Reflection" value={fields.reflection} max={LIMITS.reflection} multiline onChange={set("reflection")}/>}
      {type === "moment" && <>
        <Counted label="Caption" value={fields.caption} max={LIMITS.caption} onChange={set("caption")}/>
        <div className="memory-edit-input scrapbook-field"><label htmlFor={`${id}-tags`}>Tags (optional, up to five, separated by commas)</label>
          <input id={`${id}-tags`} value={fields.tags} onChange={event => set("tags")(event.target.value)}/></div>
      </>}
      {error && <p className="memory-dialog-error" role="alert">{error}</p>}
      <div className="memory-dialog-actions"><button type="button" className="button soft" onClick={onClose}>Cancel</button>
        <button type="submit" className="button primary">Save on this device</button></div>
    </form>
  </Dialog>;
}

// Offered when a goal is marked completed. The achievement's ID comes from the goal, so offering it twice never
// adds a second one.
export function AchievementOffer({ goal, today, onSave, onClose }) {
  const [title, setTitle] = useState(goal.title);
  const [reflection, setReflection] = useState("");
  const [error, setError] = useState("");
  function submit(event) {
    event.preventDefault();
    const result = onSave({ title, reflection, date: today, goalId: goal.id });
    if (result?.error) setError(problemText(result.error));
  }
  return <Dialog title="Record an achievement?" className="memory-dialog scrapbook-dialog" onClose={onClose}>
    <p>You marked “{goal.title}” as completed. You can keep it as an achievement dated today, or not.</p>
    <form onSubmit={submit} noValidate>
      <Counted label="Title" value={title} max={LIMITS.title} required onChange={setTitle}/>
      <Counted label="Reflection" value={reflection} max={LIMITS.reflection} multiline onChange={setReflection}/>
      {error && <p className="memory-dialog-error" role="alert">{error}</p>}
      <div className="memory-dialog-actions"><button type="button" className="button soft" onClick={onClose}>Not now</button>
        <button type="submit" className="button primary">Record achievement</button></div>
    </form>
  </Dialog>;
}

export function ConfirmDialog({ title, children, confirmLabel, error, onConfirm, onClose }) {
  return <Dialog title={title} className="memory-dialog" onClose={onClose}>
    {children}
    {error && <p className="memory-dialog-error" role="alert">{error}</p>}
    <div className="memory-dialog-actions"><button className="button soft" onClick={onClose}>Cancel</button>
      <button className="button memory-danger" onClick={onConfirm}>{confirmLabel}</button></div>
  </Dialog>;
}

const describe = (record, language) => record.title || record.text?.slice(0, 60) || label(record.type, language);

// Shows what a backup would change and changes nothing until the user confirms. Items with the same ID and other
// content are replaced only when ticked.
export function RestoreDialog({ plan, language, error, onConfirm, onClose }) {
  const [replace, setReplace] = useState(() => new Set());
  const toggle = (id, on) => setReplace(previous => { const next = new Set(previous); if (on) next.add(id); else next.delete(id); return next; });
  const count = (number, one, many) => `${number} ${number === 1 ? one : many}`;
  const nothing = !plan.add.length && !replace.size;
  return <Dialog title="Restore from a backup" className="memory-dialog scrapbook-dialog" onClose={onClose}>
    <ul className="scrapbook-restore-summary" aria-label="What the backup holds">
      <li>{count(plan.add.length, "new item", "new items")} to add</li>
      <li>{count(plan.same.length, "item is", "items are")} already here</li>
      {plan.duplicates.length > 0 && <li>{count(plan.duplicates.length, "item matches", "items match")} something already here and will be skipped</li>}
    </ul>
    {plan.different.length > 0 && <fieldset className="scrapbook-restore-different"><legend>Different from the version here</legend>
      {plan.different.map(({ record, current }) => <label key={record.id}>
        <input type="checkbox" checked={replace.has(record.id)} onChange={event => toggle(record.id, event.target.checked)}/>
        <span>Replace “{describe(current, language)}” with the backup’s version</span></label>)}
    </fieldset>}
    <p>Nothing is replaced unless you tick it, and nothing is sent anywhere or added to companion memory.</p>
    {error && <p className="memory-dialog-error" role="alert">{error}</p>}
    <div className="memory-dialog-actions"><button className="button soft" onClick={onClose}>Cancel</button>
      <button className="button primary" disabled={nothing} onClick={() => onConfirm(plan.add.map(item => item.record),
        plan.different.filter(item => replace.has(item.record.id)).map(item => item.record))}>Restore</button></div>
  </Dialog>;
}

const conflictCopy = {
  changed: { what: "was changed in another tab at the same time as here.", mine: "Keep this tab’s version", theirs: "Keep the other tab’s version" },
  deleted: { what: "was deleted in another tab while you changed it here.", mine: "Keep my version", theirs: "Leave it deleted" },
  kept: { what: "was changed in another tab after you deleted it here.", mine: "Delete it", theirs: "Keep it" },
};

export function ScrapbookConflicts({ conflicts, language, onResolve }) {
  const [failure, setFailure] = useState("");
  if (!conflicts.length) return null;
  return <section className="memory-load-error scrapbook-conflicts" role="alert" aria-label="Scrapbook items changed in two tabs">
    <ul>{conflicts.map(conflict => {
      const record = conflict.mine ?? conflict.theirs;
      const copy = conflictCopy[conflict.kind] ?? conflictCopy.changed;
      return <li key={`${conflict.kind}:${record.id}:${conflict.mine?.version}:${conflict.theirs?.version}`}>
        <p>“{describe(record, language)}” {copy.what}</p>
        <div className="memory-card-actions">
          <button type="button" className="text-button" onClick={() => { const result = onResolve(conflict, "mine"); setFailure(result?.error ? problemText(result.error) : ""); }}>{copy.mine}</button>
          <button type="button" className="text-button" onClick={() => { const result = onResolve(conflict, "theirs"); setFailure(result?.error ? problemText(result.error) : ""); }}>{copy.theirs}</button>
        </div>
      </li>;
    })}</ul>
    {failure && <p>{failure}</p>}
  </section>;
}

export const dayText = day => formatLocalDay(day, { day: "numeric", month: "long", year: "numeric" });
