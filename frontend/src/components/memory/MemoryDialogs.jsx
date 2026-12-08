import { useState } from "react";
import { scrapbookPreviews } from "../../lib/memoryLane";
import Dialog from "../Dialog";
import ScreenLink from "../ScreenLink";
import { Icon, Portrait } from "../Ui";

export function MemoryPrivacy({ preferences, onPreferences, navigate, onClose }) {
  return <Dialog title="Memory privacy" className="memory-dialog" onClose={onClose}>
    <p>Saved details start private to the companion that saved them. Sharing lets other companions use a detail in future chats when saved details are enabled.</p>
    <label className="preference-toggle memory-opt-in"><span><strong>Save a few details across chats</strong>
      <small>Allow Saathi to save and reuse non-sensitive preferences, goals and events in chats from this device.</small></span>
      <input type="checkbox" role="switch" checked={preferences.saveDetails} disabled={!preferences.remember}
        onChange={event => onPreferences({ saveDetails: event.target.checked })}/><i aria-hidden="true"/>
    </label>
    {!preferences.remember && <p>Enable “Remember our conversations” in Settings to use saved details.</p>}
    <p>Turning this setting off stops saving and reuse. Previously saved details stay available here until you delete them or they expire.</p>
    <p>Making a detail private stops future sharing. Previous chat messages stay in their conversations.</p>
    <div className="memory-dialog-actions"><ScreenLink to="settings" navigate={navigate} className="button soft">Open Settings</ScreenLink>
      <button className="button primary" onClick={onClose}>Done</button></div>
  </Dialog>;
}

export function MemoryConfirmation({ memory, type, busy, error, onConfirm, onClose }) {
  const sharing = type === "share";
  return <Dialog title={sharing ? "Share this detail?" : "Delete this saved detail?"} className="memory-dialog" onClose={busy ? () => {} : onClose}>
    <blockquote>{memory.quote}</blockquote>
    <p>{sharing ? "Your other companions may use this detail in future chats when saved details are enabled. You can make it private again here."
      : `This removes the saved detail for ${memory.companion.name} and ends any future sharing of it. Earlier chat messages stay in their conversations.`}</p>
    {error && <p className="memory-dialog-error" role="alert">{error}</p>}
    {busy && <p role="status">{sharing ? "Sharing detail…" : "Deleting detail…"}</p>}
    <div className="memory-dialog-actions"><button className="button soft" disabled={busy} onClick={onClose}>{sharing ? "Keep private" : "Cancel"}</button>
      <button className={`button ${sharing ? "primary" : "memory-danger"}`} disabled={busy} onClick={onConfirm}>{sharing ? "Share with companions" : "Delete saved detail"}</button></div>
  </Dialog>;
}

export function MemoryEditPreview({ memory, onClose }) {
  const original = memory?.quote ?? "I prefer a short reminder before a class.";
  const [draft, setDraft] = useState(original);
  const [example, setExample] = useState("");
  return <Dialog title="Edit a memory · Preview" className="memory-dialog" onClose={onClose}>
    <p>{memory ? "Try a rewording to see how editing could work. This preview leaves the saved detail as it is."
      : "Try a rewording with this fictional detail. Preview edits are temporary."}</p>
    <label className="memory-edit-input">Detail<textarea value={draft} maxLength={200} rows={4} onChange={event => { setDraft(event.target.value); setExample(""); }}/></label>
    {example && <div className="memory-preview-example"><small>Preview of your edit</small><blockquote>{example}</blockquote></div>}
    <div className="memory-dialog-actions"><button className="button soft" onClick={onClose}>Done</button>
      <button className="button primary" disabled={!draft.trim() || draft.trim() === original} onClick={() => setExample(draft.trim())}>Preview edit</button></div>
  </Dialog>;
}

export function ScrapbookPreview({ type, companion, onClose }) {
  const preview = scrapbookPreviews[type];
  const [favourite, setFavourite] = useState(false);
  return <Dialog title={`${preview.title} · Preview`} className="memory-dialog" onClose={onClose}>
    <p>{preview.note}</p>
    <div className="memory-preview-example" data-tone={preview.tone}>
      <small>Fictional example</small>
      {type === "favourite" && companion && <Portrait image={companion.image}/>}
      <blockquote>{preview.example}</blockquote><p>{preview.detail}</p>
    </div>
    <div className="memory-dialog-actions"><button className="button soft" onClick={onClose}>Done</button>
      {type === "favourite" && <button className="button primary" aria-pressed={favourite} onClick={() => setFavourite(value => !value)}>
        <Icon name="heart" size={17}/>{favourite ? "Remove example favourite" : "Mark example as favourite"}
      </button>}</div>
  </Dialog>;
}
