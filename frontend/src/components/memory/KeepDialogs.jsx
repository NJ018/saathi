import { useRef, useState } from "react";
import { formatLocalDay } from "../../lib/dates";
import { LIMITS, length } from "../../lib/scrapbook/records";
import { answeredMessage } from "../../lib/scrapbook/moments";
import useScrapbook from "../../lib/scrapbook/useScrapbook";
import Dialog from "../Dialog";
import { Counted, problemText } from "./ScrapbookDialogs";

// Copies the user chooses to keep in their scrapbook, on this device only: a moment from a saved chat, or a
// keepsake from My Diary or Mood Insights. The words are kept exactly as they were, never summarised or
// rewritten, and nothing is sent anywhere.

const COPY_NOTE = "Kept on this device, as a separate copy. Removing it never changes the original, and companions never see it.";

const splitTags = text => text.split(",").map(tag => tag.trim()).filter(Boolean);

function instant(value) {
  if (value == null) return null;
  const date = new Date(value);
  return Number.isFinite(date.getTime()) ? date : null;
}

// The whole text, or an exact piece of it chosen in a read-only copy. Over-long text must be cut down by the user.
function Excerpt({ text, part, onPart, onProblem, wholeLabel = "All of it" }) {
  const tooLong = length(text) > LIMITS.text;
  const [mode, setMode] = useState(tooLong || part !== text ? "part" : "all");
  const area = useRef(null);

  function choose(next) {
    setMode(next);
    onPart(next === "all" ? text : null);
    onProblem("");
  }

  function takeSelection() {
    const field = area.current;
    const chosen = field ? field.value.slice(field.selectionStart, field.selectionEnd).trim() : "";
    if (!chosen || !text.includes(chosen)) return onProblem("Select the words you want to keep first.");
    if (length(chosen) > LIMITS.text) return onProblem(problemText("text-too-long"));
    onProblem("");
    onPart(chosen);
  }

  return <>
    <fieldset className="detail-choice"><legend>What to keep</legend>
      <label><input type="radio" checked={mode === "all"} disabled={tooLong} onChange={() => choose("all")}/>{wholeLabel}</label>
      <label><input type="radio" checked={mode === "part"} onChange={() => choose("part")}/>Only part of it</label>
    </fieldset>
    {tooLong && <p className="detail-note">This is longer than 2,000 characters, so choose the part you want to keep. Nothing is cut for you.</p>}
    {mode === "all" ? <blockquote className="keep-text">{text}</blockquote> : <>
      <label className="memory-edit-input">Select the words to keep<textarea ref={area} readOnly value={text} rows={6}/></label>
      <button type="button" className="button soft small" onClick={takeSelection}>Use the selected words</button>
      {part && <div className="detail-review"><small>Will be kept</small><blockquote>{part}</blockquote></div>}
    </>}
  </>;
}

function Kept({ already, onOpen, onClose }) {
  return <>
    <p role="status">{already ? "You’ve already kept this. It’s in Memory Lane." : "Kept in your scrapbook on this device."}</p>
    <div className="memory-dialog-actions">
      {onOpen && <button type="button" className="button soft" onClick={onOpen}>Open in Memory Lane</button>}
      <button type="button" className="button primary" onClick={onClose}>Done</button>
    </div>
  </>;
}

function Unusable() {
  return <p className="memory-dialog-error" role="alert">{problemText("unavailable")} Open Memory Lane to see why.</p>;
}

// "Keep this moment" on a message in a saved companion chat.
export function KeepMoment({ accountId, message, messages, threadId, companion, onOpen, onClose }) {
  const scrapbook = useScrapbook(accountId);
  const [part, setPart] = useState(length(message.text) > LIMITS.text ? null : message.text);
  const [withExchange, setWithExchange] = useState(false);
  const [caption, setCaption] = useState("");
  const [tags, setTags] = useState("");
  const [error, setError] = useState("");
  const [kept, setKept] = useState(null);
  const [id] = useState(() => crypto.randomUUID());
  const earlier = answeredMessage(messages, message);
  const sent = instant(message.createdAt);
  const from = message.from === "me" ? `You, to ${companion.name}` : companion.name;

  function save(event) {
    event.preventDefault();
    if (!part) return setError("Select the words you want to keep first.");
    const result = scrapbook.createRecord({
      id, type: "moment", companion: companion.key, author: message.from === "me" ? "me" : "companion", text: part,
      messageDate: sent?.toISOString() ?? null, source: { threadId, messageId: message.id },
      exchange: withExchange && earlier ? [{ author: earlier.from === "me" ? "me" : "companion", text: earlier.text }] : null,
      caption, tags: splitTags(tags),
    });
    if (result.error === "duplicate") return setKept({ id: result.current.id, already: true });
    if (result.error) return setError(problemText(result.error));
    setKept({ id, already: Boolean(result.unchanged) });
  }

  return <Dialog title="Keep this moment" className="memory-dialog scrapbook-dialog" onClose={onClose}>
    {kept ? <Kept already={kept.already} onOpen={onOpen && (() => onOpen(kept.id))} onClose={onClose}/>
      : scrapbook.status !== "ready" ? <Unusable/> : <form onSubmit={save} noValidate>
        <p className="scrapbook-note">{from}{sent && ` · ${sent.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}`}</p>
        <Excerpt text={message.text} part={part} onPart={setPart} onProblem={setError} wholeLabel="The whole message"/>
        {earlier && <label className="keep-exchange"><input type="checkbox" checked={withExchange} onChange={event => setWithExchange(event.target.checked)}/>
          Also keep the message it answered</label>}
        {withExchange && earlier && <blockquote className="scrapbook-exchange">{earlier.text}</blockquote>}
        <Counted label="Caption" value={caption} max={LIMITS.caption} onChange={setCaption}/>
        <div className="memory-edit-input scrapbook-field"><label htmlFor={`${id}-tags`}>Tags (optional, up to five, separated by commas)</label>
          <input id={`${id}-tags`} value={tags} onChange={event => setTags(event.target.value)}/></div>
        <p className="detail-note">{COPY_NOTE}</p>
        {error && <p className="memory-dialog-error" role="alert">{error}</p>}
        <div className="memory-dialog-actions"><button type="button" className="button soft" onClick={onClose}>Cancel</button>
          <button className="button primary">Keep this moment</button></div>
      </form>}
  </Dialog>;
}

// A keepsake copied from My Diary (`origin` "diary", an exact excerpt) or Mood Insights ("mood", the whole note).
// `selected` is text the user had selected in the entry, offered as the part to keep.
export function KeepKeepsake({ accountId, title: dialogTitle, origin, text, selected = "", day, mood = null, heading = "", excerpt = false,
  onOpen, onClose }) {
  const scrapbook = useScrapbook(accountId);
  const [part, setPart] = useState(() => {
    const chosen = selected.trim();
    if (excerpt && chosen && text.includes(chosen) && length(chosen) <= LIMITS.text) return chosen;
    return length(text) > LIMITS.text ? null : text;
  });
  const [title, setTitle] = useState(length(heading) <= LIMITS.title ? heading : "");
  const [error, setError] = useState("");
  const [kept, setKept] = useState(null);
  const [id] = useState(() => crypto.randomUUID());

  function save(event) {
    event.preventDefault();
    if (!part) return setError("Select the words you want to keep first.");
    const same = scrapbook.records.find(record => record.type === "keepsake" && record.origin === origin
      && record.text === part && (record.day ?? null) === (day ?? null));
    if (same) return setKept({ id: same.id, already: true });
    const result = scrapbook.createRecord({ id, type: "keepsake", title, text: part, day: day ?? null, origin, mood });
    if (result.error) return setError(problemText(result.error));
    setKept({ id, already: Boolean(result.unchanged) });
  }

  return <Dialog title={dialogTitle} className="memory-dialog scrapbook-dialog" onClose={onClose}>
    {kept ? <Kept already={kept.already} onOpen={onOpen && (() => onOpen(kept.id))} onClose={onClose}/>
      : scrapbook.status !== "ready" ? <Unusable/> : <form onSubmit={save} noValidate>
        {day && <p className="scrapbook-note">{formatLocalDay(day)}</p>}
        {excerpt || length(text) > LIMITS.text ? <Excerpt text={text} part={part} onPart={setPart} onProblem={setError}/>
          : <blockquote className="keep-text">{text}</blockquote>}
        <Counted label="Title" value={title} max={LIMITS.title} onChange={setTitle}/>
        <p className="detail-note">{COPY_NOTE}</p>
        {error && <p className="memory-dialog-error" role="alert">{error}</p>}
        <div className="memory-dialog-actions"><button type="button" className="button soft" onClick={onClose}>Cancel</button>
          <button className="button primary">Keep in Memory Lane</button></div>
      </form>}
  </Dialog>;
}
