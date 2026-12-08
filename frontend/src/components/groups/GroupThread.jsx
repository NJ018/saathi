import { useId, useLayoutEffect, useRef, useState } from "react";
import { formatChatTimestamp } from "../../lib/state";
import { mentionAtCaret, mentionHandle } from "../../lib/groupPreviews";
import { Icon, Portrait } from "../Ui";
import { GroupArtwork } from "./GroupDetails";

function GroupComposer({ members, draft, onDraft, onAdd }) {
  const input = useRef(null);
  const suggestionsId = useId();
  const helpId = useId();
  const [mention, setMention] = useState(null);
  const [choice, setChoice] = useState(0);
  const matches = mention ? members.filter(member => mentionHandle(member).toLowerCase().startsWith(mention.query)) : [];
  const selected = Math.min(choice, matches.length - 1);

  function detectMention(text, position) {
    const next = mentionAtCaret(text, position);
    if (next?.query !== mention?.query || next?.start !== mention?.start) setChoice(0);
    setMention(next);
  }

  function placeCaret(position) {
    requestAnimationFrame(() => {
      input.current?.focus();
      input.current?.setSelectionRange(position, position);
    });
  }

  function insertMention(member) {
    const token = `@${mentionHandle(member)} `;
    onDraft(`${draft.slice(0, mention.start)}${token}${draft.slice(mention.end).replace(/^ /, "")}`);
    setMention(null);
    placeCaret(mention.start + token.length);
  }

  function startMention() {
    const { selectionStart, selectionEnd } = input.current;
    const before = draft.slice(0, selectionStart);
    const after = draft.slice(selectionEnd);
    const prefix = `${before}${before && !/[\s(]$/.test(before) ? " " : ""}@`;
    const next = `${prefix}${after && !/^\s/.test(after) ? " " : ""}${after}`;
    onDraft(next);
    detectMention(next, prefix.length);
    placeCaret(prefix.length);
  }

  function handleKeys(event) {
    if (event.nativeEvent.isComposing || !matches.length) return;
    if (event.key === "Escape") { event.preventDefault(); setMention(null); }
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      setChoice((selected + (event.key === "ArrowDown" ? 1 : matches.length - 1)) % matches.length);
    }
    if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); insertMention(matches[selected]); }
  }

  function submit(event) {
    event.preventDefault();
    if (!draft.trim()) return;
    onAdd(draft.trim());
    setMention(null);
    input.current.focus();
  }

  return <form className="group-composer" onSubmit={submit} onBlur={event => {
    if (!event.currentTarget.contains(event.relatedTarget)) setMention(null);
  }}>
    {matches.length > 0 && <div className="group-mention-menu" id={suggestionsId} aria-label="Mention a companion" role="group">
      <strong>Mention a companion</strong>
      {matches.map((member, index) => <button key={member.key} type="button"
        aria-label={`Mention ${member.name}`} data-highlighted={index === selected || undefined}
        onMouseDown={event => event.preventDefault()} onClick={() => insertMention(member)}>
        <Portrait image={member.image}/><span>{member.name}</span><small>@{mentionHandle(member)}</small>
      </button>)}
    </div>}
    <div className="group-composer-field">
      <button className="icon-button group-mention-button" type="button" aria-label="Insert @mention" title="Insert @mention"
        aria-expanded={Boolean(matches.length)} aria-controls={matches.length ? suggestionsId : undefined} onClick={startMention}><Icon name="at" size={20}/></button>
      <textarea ref={input} aria-label="Group preview message" aria-describedby={helpId} value={draft} rows={1}
        placeholder="Write a preview message…"
        onChange={event => { onDraft(event.target.value); detectMention(event.target.value, event.target.selectionStart); }}
        onSelect={event => detectMention(event.currentTarget.value, event.currentTarget.selectionStart)}
        onKeyDown={handleKeys}/>
      <button className="icon-button group-send" type="submit" aria-label="Add preview message" title="Add preview message" disabled={!draft.trim()}>
        <Icon name="send" size={19}/>
      </button>
    </div>
    <p id={helpId}>Messages stay in this preview. Companions won’t reply.</p>
    <span className="sr-only" aria-live="polite">{matches.length ? `${matches[selected].name}, ${selected + 1} of ${matches.length} mention suggestions. Use arrow keys and Enter to select.` : ""}</span>
  </form>;
}

function GroupMessage({ message, member, handles, note = false }) {
  const time = note ? formatChatTimestamp(message.createdAt) : message.time;
  return <article className={`group-message${note ? " group-message-mine" : ""}`} data-author={member?.key}>
    {member && <Portrait image={member.image}/>}
    <div className="group-bubble">
      <h3>{member?.name ?? "You"}</h3>
      <p>{message.text.split(/((?<![\p{L}\p{N}_@])@[\p{L}\p{N}_-]+)/gu).map((part, index) => (
        part.startsWith("@") && handles.has(part.slice(1).toLowerCase()) ? <mark key={index}>{part}</mark> : part
      ))}</p>
      {note ? <time dateTime={new Date(message.createdAt).toISOString()}>{time}</time> : <small>{time}</small>}
    </div>
  </article>;
}

export default function GroupThread({ group, room, mobile, headingRef, onBack, onSettings, onDraft, onAdd }) {
  const headingId = useId();
  const log = useRef(null);
  const memberIndex = new Map(group.members.map(member => [member.key, member]));
  const handles = new Set(group.members.map(member => mentionHandle(member).toLowerCase()));
  const notes = room.notes;
  useLayoutEffect(() => {
    if (notes.length) log.current.scrollTop = log.current.scrollHeight;
  }, [notes.length]);

  return <section className="group-thread" aria-labelledby={headingId}>
    <header className="group-thread-header">
      {mobile && <button className="icon-button group-back" aria-label="Back to groups" onClick={onBack}><Icon name="back"/></button>}
      <GroupArtwork group={group}/>
      <div><h2 id={headingId} ref={headingRef} tabIndex={-1}>{group.name}</h2><p>{mobile && "Preview · "}{group.members.length} AI companions</p></div>
      <button className="icon-button group-thread-settings" aria-label="Group settings" title="Group settings" onClick={onSettings}>
        <Icon name="settings" size={20}/>
      </button>
    </header>
    <div className="group-message-log" ref={log} role="log" aria-label="Group conversation" data-accents={room.accents} tabIndex={0}>
      {group.messages.length > 0 ? <>
        <p className="group-thread-divider">Sample conversation</p>
        {group.messages.map(message => <GroupMessage key={message.time} message={message} member={memberIndex.get(message.author)} handles={handles}/>)}
      </> : !notes.length && <div className="group-thread-empty"><GroupArtwork group={group}/><h3>Start with a hello</h3>
        <p>Try the composer or mention someone in this group.</p></div>}
      {notes.length > 0 && <>
        <p className="group-thread-divider">Your preview messages</p>
        {notes.map(note => <GroupMessage key={note.id} message={note} handles={handles} note/>)}
      </>}
    </div>
    <GroupComposer members={group.members} draft={room.draft} onDraft={onDraft} onAdd={onAdd}/>
  </section>;
}
