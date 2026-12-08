import { useEffect, useId, useState } from "react";
import { diaryTags, parseDiaryDay } from "../../lib/diary";
import { moods } from "../../lib/moods";
import Dialog from "../Dialog";
import { Icon, MoodFace, Portrait } from "../Ui";

export default function DiaryEditor({ entry, entryDay, prompt, gratitude, onSave, onRemove, onDiscuss, onClose }) {
  const moodId = useId();
  const [initial] = useState(() => entry ?? { title: "", body: "", day: entryDay, mood: "", tags: gratitude ? ["gratitude"] : [] });
  const [draft, setDraft] = useState(initial);
  const [decision, setDecision] = useState("");
  const [error, setError] = useState("");
  const dirty = draft.title !== initial.title || draft.body !== initial.body || draft.day !== initial.day
    || draft.mood !== initial.mood || diaryTags.some(tag => draft.tags.includes(tag.id) !== initial.tags.includes(tag.id));
  const canSave = Boolean(draft.body.trim() && parseDiaryDay(draft.day));

  useEffect(() => {
    if (!dirty) return;
    function warn(event) { event.preventDefault(); event.returnValue = ""; }
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  function change(fields) { setDraft(previous => ({ ...previous, ...fields })); }

  function requestClose() {
    if (decision) { setDecision(""); return; }
    if (dirty) setDecision("discard");
    else onClose();
  }

  function save(event) {
    event.preventDefault();
    if (!canSave) return;
    if (!onSave({ ...draft, title: draft.title.trim(), body: draft.body.trim() })) {
      setError("This browser couldn’t save the entry. Your writing is still here. You can try again or copy it before closing.");
    }
  }

  function act() {
    if (decision === "delete") {
      if (!onRemove(entry.id)) {
        setError("This browser couldn’t delete the entry. Please try again.");
        setDecision("");
      }
    } else if (decision === "discuss") onDiscuss();
    else onClose();
  }

  return <Dialog className="diary-editor diary-paper" title={entry ? "Edit entry" : gratitude ? "New gratitude note" : "New diary entry"} onClose={requestClose}>
    <form className="diary-editor-form" onSubmit={save}>
      {prompt && <blockquote className="diary-editor-prompt"><Icon name={gratitude ? "heart" : "sun"} size={17}/>{prompt}</blockquote>}
      <div className="diary-editor-fields">
        <label className="diary-editor-field">Title<input type="text" maxLength={120} value={draft.title} placeholder="Give your entry a title" onChange={event => change({ title: event.target.value })}/></label>
        <label className="diary-editor-field">Date<input type="date" min="0001-01-01" max="9999-12-31" value={draft.day} required onChange={event => change({ day: event.target.value })}/></label>
      </div>
      <label className="diary-editor-field">Your writing<textarea name="body" value={draft.body} required rows={7} placeholder="Start anywhere…" onChange={event => change({ body: event.target.value })}/></label>
      <fieldset className="diary-editor-mood"><legend>Mood <span>Optional</span></legend>
        <div className="diary-mood-options">
          {moods.map(mood => <label key={mood.id}>
            <input className="sr-only" type="radio" name={moodId} value={mood.id} checked={draft.mood === mood.id} onChange={() => change({ mood: mood.id })}/>
            <MoodFace mood={mood}/><span>{mood.label}</span>
          </label>)}
          {draft.mood && <button type="button" className="text-button" onClick={() => change({ mood: "" })}>Clear mood</button>}
        </div>
      </fieldset>
      <fieldset className="diary-editor-tags"><legend>Tags <span>Optional</span></legend>
        <div>{diaryTags.map(tag => <label key={tag.id} className="diary-tag">
          <input className="sr-only" type="checkbox" checked={draft.tags.includes(tag.id)} onChange={event => change({
            tags: event.target.checked ? [...draft.tags, tag.id] : draft.tags.filter(id => id !== tag.id),
          })}/><span>{tag.label}</span>
        </label>)}</div>
      </fieldset>
      {error && <p className="diary-error" role="alert">{error}</p>}
      {decision ? <div className="diary-decision" role="group" aria-label="Confirm entry action">
        <p role="status">{decision === "delete" ? "Delete this entry from this browser?" : "Discard your unsaved changes?"}</p>
        <button type="button" className="button soft" onClick={() => setDecision("")}>Keep editing</button>
        <button type="button" className="button diary-danger" onClick={act}>
          {decision === "delete" ? "Delete entry" : decision === "discuss" ? "Discard and continue" : "Discard changes"}
        </button>
      </div> : <footer className="diary-editor-footer">
        {entry && <div className="diary-editor-tools">
          <button type="button" className="text-button diary-delete" onClick={() => setDecision("delete")}>Delete</button>
          <button type="button" className="text-button diary-discuss" onClick={() => dirty ? setDecision("discuss") : onDiscuss()}>
            <Icon name="chat" size={17}/>Discuss with a companion
          </button>
        </div>}
        <div className="diary-editor-actions">
          <button type="button" className="button soft" onClick={requestClose}>Cancel</button>
          <button type="submit" className="button primary" disabled={!canSave}>Save entry</button>
        </div>
      </footer>}
    </form>
  </Dialog>;
}

export function DiaryDiscussion({ rows, loading, error, onRetry, onChat, onClose }) {
  return <Dialog title="Discuss with a companion" className="diary-discussion" onClose={onClose}>
    <p>Choose a companion to open their chat. Your entry stays in My Diary. You decide what to write and send in Chats.</p>
    {loading && <p role="status">Finding your companions…</p>}
    {error && <p role="alert">{error} <button className="text-button" onClick={onRetry}>Try again</button></p>}
    {!loading && !error && !rows.length && <p>No companions are available.</p>}
    <ul>{rows.map(row => <li key={row.character.key}><button onClick={() => onChat(row)} aria-label={`Open ${row.character.name} chat`}>
      <Portrait image={row.character.image}/><span><strong>{row.character.name}</strong><small>{row.character.role}</small></span><Icon name="arrow" size={17}/>
    </button></li>)}</ul>
  </Dialog>;
}
