import { useEffect, useId, useRef, useState } from "react";
import { parseLocalDay } from "../../lib/dates";
import { moods } from "../../lib/moods";
import { setLeaveGuard } from "../../lib/routes";
import { dropDraft, keepDraft } from "../../lib/journal/drafts";
import { CLOUD_BODY_CHARS, PRESET_TAGS, TAGS_PER_ENTRY, TITLE_CHARS, changedFields, cleanTag, codePoints, editableFields,
  entryTitle, isBlank, isPresetTag, wordCount } from "../../lib/journal/entries";
import Dialog from "../Dialog";
import { Icon, MoodFace } from "../Ui";

const DRAFT_PAUSE = 800;
// Exported so tests can shorten the pauses.
export const AUTOSAVE_PAUSE = { device: 2000, cloud: 5000 };
const where = location => location === "cloud" ? "the cloud journal" : "this browser";

export function copyText(text) {
  return navigator.clipboard?.writeText ? navigator.clipboard.writeText(text).then(() => true, () => false) : Promise.resolve(false);
}

function statusText(status, location) {
  return {
    dirty: "Unsaved changes", saving: "Saving…", saved: location === "cloud" ? "Saved to the cloud" : "Saved on this device",
    failed: "Not saved", offline: "Offline: kept on this device as a draft",
  }[status] ?? "";
}

// One entry being written. Saving and deleting go through the screen (`onSave`, `onRemove`), which knows
// where the entry is kept; this component keeps the writing safe meanwhile. Nothing leaves the device
// unless the entry is in the cloud journal, or the user shares an excerpt through Discuss.
// `initial` starts a new entry with writing or a mood the user chose to bring from elsewhere (Mood Insights).
// It isn't saved until the user saves the entry.
export default function DiaryEditor({ accountId, entry, restored, day, gratitude, prompt, initial = null, locations = ["device"], defaultLocation = "device",
  keepDrafts, autosave, onSave, onRemove, onDiscuss, onKeep, onClose, onNavigate }) {
  const moodId = useId();
  const tagInputId = useId();
  const [session] = useState(() => ({
    draftId: restored?.id ?? crypto.randomUUID(),
    id: entry?.id ?? restored?.entryId ?? crypto.randomUUID(),
  }));
  const [location, setLocation] = useState(() => entry?.location ?? restored?.location
    ?? (locations.includes(defaultLocation) ? defaultLocation : "device"));
  // `base` is the version this editor last saw: `updatedAt` on this device, `version` in the cloud, null if new.
  // A restored draft keeps the version it was written against, so a change made since then shows as a conflict.
  const [base, setBase] = useState(() => restored ? restored.base : entry ? (entry.location === "cloud" ? entry.version : entry.updatedAt) : null);
  const [saved, setSaved] = useState(() => editableFields(entry, { day, gratitude }));
  const [fields, setFields] = useState(() => restored?.fields ?? (!entry && initial ? { ...saved,
    body: typeof initial.body === "string" ? initial.body : "", mood: moods.some(mood => mood.id === initial.mood) ? initial.mood : "" } : saved));
  const [status, setStatus] = useState("idle");
  const [error, setError] = useState("");
  const [decision, setDecision] = useState(null);
  const [conflict, setConflict] = useState(null);
  const [focus, setFocus] = useState(false);
  const [tagText, setTagText] = useState("");
  // What the last failed save allows instead: "new" (the entry was deleted) or "device" (the cloud journal is off).
  const [fallback, setFallback] = useState(null);
  const [notice, setNotice] = useState(restored ? `Your unsaved draft from ${new Date(restored.savedAt).toLocaleString()} is back.` : "");
  // Writing brought from Mood Insights is only a suggestion until the user changes something or chooses Save:
  // autosave leaves it alone until then.
  const [touched, setTouched] = useState(!initial || Boolean(entry || restored));
  const body = useRef(null);
  const alive = useRef(true);
  const busy = useRef(false);
  // Set once the writing has been saved, discarded or deleted, so closing doesn't keep it as a draft again.
  const finished = useRef(false);
  const draftState = useRef(restored?.state ?? null);
  const latest = useRef({});
  const exists = base !== null;
  const dirty = Object.keys(changedFields(saved, fields)).length > 0;
  const tooLongForCloud = location === "cloud" && codePoints(fields.body) > CLOUD_BODY_CHARS;
  const canSave = !isBlank(fields.body) && Boolean(parseLocalDay(fields.day)) && !tooLongForCloud;
  latest.current = { fields, dirty, base, location };

  // A draft also says when its last save failed or met another version, so the entry list can show it.
  function draftRecord() {
    const { fields: current, location: place, base: version } = latest.current;
    return { id: session.draftId, entryId: session.id, location: place, base: version, savedAt: Date.now(), fields: current,
      ...(draftState.current ? { state: draftState.current } : {}) };
  }

  function flushDraft(state) {
    if (state) draftState.current = state;
    if (finished.current || !keepDrafts || !latest.current.dirty) return true;
    return keepDraft(accountId, draftRecord()) === "kept";
  }

  useEffect(() => () => { alive.current = false; }, []);

  // Drafts: at most one write every DRAFT_PAUSE while typing, and one more when the editor goes away.
  useEffect(() => {
    if (!keepDrafts || !dirty) return;
    const timer = setTimeout(() => {
      const result = keepDraft(accountId, draftRecord());
      if (result !== "kept" && result !== "off") setNotice(result === "full" ? "Draft not kept on this device: too many unsaved drafts. Save or discard some first."
        : "Draft not kept on this device. Your writing is still here.");
    }, DRAFT_PAUSE);
    return () => clearTimeout(timer);
  });
  useEffect(() => () => { flushDraft(); }, []);

  useEffect(() => {
    if (!dirty) return;
    function warn(event) {
      if (keepDrafts && flushDraft()) return;
      event.preventDefault();
      event.returnValue = "";
    }
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty, keepDrafts]);

  // Leaving for another screen keeps a draft when drafts are on, and otherwise asks first.
  useEffect(() => setLeaveGuard((id, options) => {
    if (!latest.current.dirty) return true;
    if (keepDrafts && flushDraft()) return true;
    setDecision({ kind: "leave", id, options });
    return false;
  }), [keepDrafts]);

  // Autosave, when the user turned it on: after a pause, one save at a time. A new entry is never sent to
  // the cloud before its first explicit save there. It waits while the user is deciding to delete, discard
  // or leave, so writing they are about to throw away isn't saved, or sent racing a deletion.
  useEffect(() => {
    if (!autosave || !touched || !dirty || !canSave || conflict || decision || status === "saving" || status === "failed") return;
    if (location === "cloud" && (!exists || !locations.includes("cloud"))) return;
    const timer = setTimeout(() => save({ auto: true }), AUTOSAVE_PAUSE[location]);
    return () => clearTimeout(timer);
  });

  function change(next) { setFields(previous => ({ ...previous, ...next })); setTouched(true); if (status !== "saving") setStatus("dirty"); setError(""); }

  // `as` saves under another ID or version (a new entry, or replacing the other version); `place` saves
  // somewhere else than where the entry is now.
  async function save({ auto = false, as = null, place = location } = {}) {
    if (busy.current || !canSave) return;
    busy.current = true;
    const snapshot = fields;
    const target = as ?? { id: session.id, base };
    setStatus("saving");
    setError("");
    setFallback(null);
    const pending = onSave({ id: target.id, location: place, base: target.base,
      // A new entry, or resolving a conflict in favour of this version, sends every field.
      fields: target.base === null || as ? snapshot : changedFields(saved, snapshot), auto });
    // Saving on this device finishes at once; only a cloud save is waited for.
    const result = typeof pending?.then === "function" ? await pending : pending;
    busy.current = false;
    if (!alive.current) return;
    if (result?.entry) {
      session.id = result.entry.id;     // a new cloud entry gets its ID from the server
      setLocation(place);
      latest.current.location = place;
      setBase(place === "cloud" ? result.entry.version : result.entry.updatedAt);
      setSaved(snapshot);
      setConflict(null);
      draftState.current = null;
      setStatus("saved");
      const caughtUp = Object.keys(changedFields(snapshot, latest.current.fields)).length === 0;
      if (caughtUp) dropDraft(accountId, session.draftId);
      // Writing added while an explicit save was on its way stays open instead of being closed away.
      if (!auto && caughtUp) close({ saved: result.entry, message: `Entry saved in ${where(place)}.` });
      else if (!auto) { setStatus("dirty"); setNotice("Saved. Your newest changes aren’t saved yet."); }
    } else if (result?.conflict) {
      setConflict(result.conflict);
      setStatus("dirty");
      flushDraft("conflict");
    } else {
      setFallback(result?.gone ? "new" : result?.off ? "device" : null);
      flushDraft("failed");
      setStatus(result?.offline ? "offline" : "failed");
      setError(result?.message ?? `This browser couldn’t save the entry. Your writing is still here. You can try again or copy it before closing.`);
    }
  }

  function submit(event) { event.preventDefault(); save(); }

  function close(result) {
    finished.current = true;
    dropDraft(accountId, session.draftId);
    onClose(result);
  }

  function requestClose() {
    if (decision) { setDecision(null); return; }
    if (dirty) setDecision({ kind: "discard" });
    else close({});
  }

  async function act() {
    const kind = decision.kind;
    if (kind === "delete" || kind === "delete-anyway") {
      const pending = onRemove({ id: session.id, location, base: kind === "delete-anyway" ? decision.base : base });
      const result = typeof pending?.then === "function" ? await pending : pending;
      if (!alive.current) return;
      if (result?.ok) return close({ removed: session.id, message: `Entry deleted from ${where(location)}.` });
      if (result?.conflict) { setDecision({ kind: "delete-anyway", base: location === "cloud" ? result.conflict.version : result.conflict.updatedAt }); return; }
      setError(result?.message ?? "This browser couldn’t delete the entry. Please try again.");
      setDecision(null);
      return;
    }
    close({});
    if (kind === "leave") { setLeaveGuard(null); onNavigate(decision.id, decision.options); }
  }

  function addTag(event) {
    event.preventDefault();
    const tag = cleanTag(tagText);
    if (!tag) { setError("A tag can be up to 24 characters."); return; }
    if (!fields.tags.includes(tag)) {
      if (fields.tags.length >= TAGS_PER_ENTRY) { setError(`An entry can have up to ${TAGS_PER_ENTRY} tags.`); return; }
      change({ tags: [...fields.tags, tag] });
    }
    setTagText("");
  }

  function chosenText() {
    const node = body.current;
    const selected = node && node.selectionEnd > node.selectionStart ? fields.body.slice(node.selectionStart, node.selectionEnd) : "";
    return { selected, whole: fields.body, title: entryTitle({ ...fields, title: fields.title }) };
  }

  function discuss() { onDiscuss(chosenText()); }

  async function copyMine() {
    setNotice(await copyText(fields.body) ? "Your writing is copied." : "Copying isn’t available here. Select the text and copy it yourself.");
  }

  function keepTheirs() { close({ message: "Kept the other version." }); }

  const customTags = fields.tags.filter(tag => !isPresetTag(tag));
  const heading = entry ? "Edit entry" : gratitude ? "New gratitude note" : "New diary entry";
  const words = wordCount(fields.body);
  const characters = codePoints(fields.body);

  return <Dialog className={`diary-editor diary-paper${focus ? " diary-editor-focus" : ""}`} title={heading} onClose={requestClose}>
    <form className="diary-editor-form" onSubmit={submit}>
      {prompt && !focus && <blockquote className="diary-editor-prompt"><Icon name={gratitude ? "heart" : "sun"} size={17}/>{prompt}</blockquote>}
      {notice && <p className="diary-notice" role="status">{notice} {restored && notice.startsWith("Your unsaved draft") && <button type="button" className="text-button"
        onClick={() => { dropDraft(accountId, session.draftId); setFields(saved); setNotice("Draft discarded."); }}>Discard draft</button>}</p>}
      <div className="diary-editor-fields">
        <label className="diary-editor-field">Title<input type="text" maxLength={TITLE_CHARS} value={fields.title} placeholder="Give your entry a title" onChange={event => change({ title: event.target.value })}/></label>
        {!focus && <label className="diary-editor-field">Date<input type="date" min="0001-01-01" max="9999-12-31" value={fields.day} required onChange={event => change({ day: event.target.value })}/></label>}
      </div>
      <label className="diary-editor-field diary-editor-body">Your writing<textarea ref={body} name="body" value={fields.body} required rows={focus ? 18 : 9}
        placeholder="Start anywhere…" onChange={event => change({ body: event.target.value })}/></label>
      <div className="diary-editor-meta">
        <span>{words} {words === 1 ? "word" : "words"}</span>
        {location === "cloud" && <span className={tooLongForCloud ? "diary-over" : ""}>{characters.toLocaleString()} of {CLOUD_BODY_CHARS.toLocaleString()} characters</span>}
        <span className="diary-badge">{location === "cloud" ? "Cloud" : "On this device"}</span>
        <span role="status" className="diary-save-status">{statusText(status, location)}</span>
        <button type="button" className="text-button" aria-pressed={focus} onClick={() => setFocus(value => !value)}>{focus ? "Show all fields" : "Focus mode"}</button>
      </div>
      {tooLongForCloud && <p className="diary-error" role="alert">This entry is longer than the cloud journal allows ({CLOUD_BODY_CHARS.toLocaleString()} characters). Shorten it or keep it on this device. Nothing was cut.</p>}
      {!focus && <>
        {!exists && locations.length > 1 && <fieldset className="diary-editor-location"><legend>Save to</legend>
          {locations.map(option => <label key={option}><input type="radio" name={`${moodId}-location`} value={option} checked={location === option}
            onChange={() => setLocation(option)}/>{option === "cloud" ? "Cloud journal" : "This device"}</label>)}
        </fieldset>}
        <fieldset className="diary-editor-mood"><legend>Mood <span>Optional</span></legend>
          <div className="diary-mood-options">
            {moods.map(mood => <label key={mood.id}>
              <input className="sr-only" type="radio" name={moodId} value={mood.id} checked={fields.mood === mood.id} onChange={() => change({ mood: mood.id })}/>
              <MoodFace mood={mood}/><span>{mood.label}</span>
            </label>)}
            {fields.mood && <button type="button" className="text-button" onClick={() => change({ mood: "" })}>Clear mood</button>}
          </div>
        </fieldset>
        <fieldset className="diary-editor-tags"><legend>Tags <span>Optional</span></legend>
          <div>{PRESET_TAGS.map(tag => <label key={tag.id} className="diary-tag">
            <input className="sr-only" type="checkbox" checked={fields.tags.includes(tag.id)} onChange={event => change({
              tags: event.target.checked ? [...fields.tags, tag.id] : fields.tags.filter(id => id !== tag.id),
            })}/><span>{tag.label}</span>
          </label>)}
          {customTags.map(tag => <span key={tag} className="diary-tag diary-custom-tag"><span>{tag}</span>
            <button type="button" aria-label={`Remove tag ${tag}`} onClick={() => change({ tags: fields.tags.filter(item => item !== tag) })}><Icon name="close" size={13}/></button></span>)}
          </div>
          <div className="diary-tag-add"><label className="sr-only" htmlFor={tagInputId}>New tag</label>
            <input id={tagInputId} type="text" maxLength={40} value={tagText} placeholder="Add your own tag" onChange={event => setTagText(event.target.value)}
              onKeyDown={event => { if (event.key === "Enter") addTag(event); }}/>
            <button type="button" className="text-button" disabled={!tagText.trim()} onClick={addTag}>Add tag</button></div>
        </fieldset>
      </>}
      {error && <p className="diary-error" role="alert">{error} {fallback === "new" ? <button type="button" className="text-button"
        onClick={() => save({ as: { id: crypto.randomUUID(), base: null } })}>Save as a new entry</button>
        : fallback === "device" ? <button type="button" className="text-button"
          onClick={() => save({ as: { id: crypto.randomUUID(), base: null }, place: "device" })}>Save on this device instead</button>
        : ["failed", "offline"].includes(status) && <button type="button" className="text-button" onClick={() => save()}>Retry</button>}
        {["failed", "offline"].includes(status) && <>
        <button type="button" className="text-button" onClick={copyMine}>Copy text</button></>}</p>}
      {conflict && <section className="diary-conflict" role="alert" aria-label="Two versions of this entry">
        <p><strong>This entry changed {location === "cloud" ? "on another device" : "in another tab"} after you opened it.</strong> Both versions are kept until you choose.</p>
        <div className="diary-conflict-theirs"><h3>The other version{conflict.title ? `: ${conflict.title}` : ""}</h3><p>{conflict.body}</p></div>
        {decision?.kind === "mine" ? <div className="diary-decision" role="group" aria-label="Confirm replacing the other version">
          <p>Replace the other version with yours?</p>
          <button type="button" className="button soft" onClick={() => setDecision(null)}>Go back</button>
          <button type="button" className="button primary" onClick={() => { setDecision(null);
            save({ as: { id: session.id, base: location === "cloud" ? conflict.version : conflict.updatedAt } }); }}>Replace it with mine</button>
        </div> : <div className="diary-conflict-actions">
          <button type="button" className="button soft" onClick={keepTheirs}>Keep the other version</button>
          <button type="button" className="button soft" onClick={() => setDecision({ kind: "mine" })}>Use my version</button>
          <button type="button" className="button soft" onClick={() => save({ as: { id: crypto.randomUUID(), base: null } })}>Save mine as a new entry</button>
          <button type="button" className="text-button" onClick={copyMine}>Copy my writing</button>
        </div>}
      </section>}
      {decision && decision.kind !== "mine" ? <div className="diary-decision" role="group" aria-label="Confirm entry action">
        <p role="status">{{ delete: `Delete this entry from ${where(location)}?`, "delete-anyway": "This entry changed after you opened it. Delete it anyway?",
          discard: "Discard your unsaved changes?", leave: "Leave without saving your changes?" }[decision.kind]}</p>
        <button type="button" className="button soft" onClick={() => setDecision(null)}>Keep editing</button>
        <button type="button" className="button diary-danger" onClick={act}>
          {{ delete: "Delete entry", "delete-anyway": "Delete it anyway", discard: "Discard changes", leave: "Discard and leave" }[decision.kind]}
        </button>
      </div> : !conflict && <footer className="diary-editor-footer">
        <div className="diary-editor-tools">
          {exists && <button type="button" className="text-button diary-delete" onClick={() => setDecision({ kind: "delete" })}>Delete</button>}
          {!isBlank(fields.body) && <button type="button" className="text-button diary-discuss" onClick={discuss}><Icon name="chat" size={17}/>Discuss with a companion</button>}
          {exists && onKeep && !isBlank(fields.body) && <button type="button" className="text-button diary-keep"
            onClick={() => onKeep({ ...chosenText(), day: fields.day, title: fields.title.trim() })}><Icon name="bookmark" size={17}/>Keep in Memory Lane</button>}
        </div>
        <div className="diary-editor-actions">
          <button type="button" className="button soft" onClick={requestClose}>Cancel</button>
          <button type="submit" className="button primary" disabled={!canSave || status === "saving"}>Save entry</button>
        </div>
      </footer>}
    </form>
  </Dialog>;
}
