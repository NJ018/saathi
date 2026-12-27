import { useId, useLayoutEffect, useRef, useState } from "react";
import { MESSAGE_LIMIT, failureText, joinNames, mentionAtCaret, mentionHandle, nameOf, typingText } from "../../lib/groups";
import { formatChatTimestamp } from "../../lib/state";
import { Icon, Portrait } from "../Ui";
import { GroupArtwork } from "./GroupDetails";

function GroupComposer({ group, members, draft, disabled, waiting, onDraft, onSend }) {
  const input = useRef(null);
  const suggestionsId = useId();
  const helpId = useId();
  const [mention, setMention] = useState(null);
  const [choice, setChoice] = useState(0);
  const available = members.filter(member => member.available);
  const matches = mention ? available.filter(member => mentionHandle(member).toLowerCase().startsWith(mention.query)) : [];
  const selected = Math.min(choice, matches.length - 1);
  const tooLong = draft.length > MESSAGE_LIMIT;
  const blocked = disabled || waiting || tooLong || !draft.trim();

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

  function submit(event) {
    event.preventDefault();
    if (blocked) return;
    onSend(draft.trim());
    setMention(null);
    input.current.focus();
  }

  function handleKeys(event) {
    if (event.nativeEvent.isComposing) return;
    if (matches.length) {
      if (event.key === "Escape") { event.preventDefault(); setMention(null); return; }
      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        event.preventDefault();
        setChoice((selected + (event.key === "ArrowDown" ? 1 : matches.length - 1)) % matches.length);
        return;
      }
      if ((event.key === "Enter" || event.key === "Tab") && !event.shiftKey) { event.preventDefault(); insertMention(matches[selected]); return; }
    }
    if (event.key === "Enter" && !event.shiftKey) submit(event);
  }

  const help = disabled ? "This group needs at least two companions you can talk to. Manage members to add one."
    : tooLong ? `Messages can be up to ${MESSAGE_LIMIT.toLocaleString()} characters.`
    : "Use @ to ask someone directly. Up to three companions reply to each message.";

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
        disabled={disabled} aria-expanded={Boolean(matches.length)} aria-controls={matches.length ? suggestionsId : undefined}
        onClick={startMention}><Icon name="at" size={20}/></button>
      <textarea ref={input} aria-label="Group message" aria-describedby={helpId} value={draft} rows={1} disabled={disabled}
        placeholder={`Message ${group.name}…`} aria-invalid={tooLong || undefined}
        onChange={event => { onDraft(event.target.value); detectMention(event.target.value, event.target.selectionStart); }}
        onSelect={event => detectMention(event.currentTarget.value, event.currentTarget.selectionStart)}
        onKeyDown={handleKeys}/>
      <button className="icon-button group-send" type="submit" aria-label="Send to group" title="Send to group" disabled={blocked}>
        <Icon name="send" size={19}/>
      </button>
    </div>
    <p id={helpId} data-warning={disabled || tooLong || undefined}>{help}</p>
    <span className="sr-only" aria-live="polite">{matches.length ? `${matches[selected].name}, ${selected + 1} of ${matches.length} mention suggestions. Use arrow keys and Enter to select.` : ""}</span>
  </form>;
}

function MessageText({ text, handles }) {
  return <p>{text.split(/((?<![\p{L}\p{N}_@])@[\p{L}\p{N}_-]+)/gu).map((part, index) => (
    part.startsWith("@") && handles.has(part.slice(1).toLowerCase()) ? <mark key={index}>{part}</mark> : part
  ))}</p>;
}

function GroupMessage({ message, roster, handles, onRetry, retryDisabled }) {
  const time = message.created_at ? <time dateTime={message.created_at}>{formatChatTimestamp(message.created_at)}</time> : null;
  if (message.sender === "safety") {
    return <article className="group-message group-message-safety" data-crisis="true">
      <span className="group-safety-mark" aria-hidden="true"><Icon name="support" size={20}/></span>
      <div className="group-bubble"><h3>JoySide AI support</h3><p>{message.text}</p>{time}</div>
    </article>;
  }
  if (message.sender === "user") {
    const failed = message.status === "failed";
    const notAsked = (message.not_asked ?? []).map(key => nameOf(key, roster));
    return <article className="group-message group-message-mine" data-status={message.status}>
      <div className="group-bubble">
        <h3 className="sr-only">You</h3>
        <MessageText text={message.text} handles={handles}/>
        {message.status === "sending" ? <small>Sending…</small> : time}
      </div>
      {failed && <p className="group-message-failure" role="status">{failureText(message.failure)}
        <button className="text-button" onClick={() => onRetry(message)} disabled={retryDisabled}>Retry</button></p>}
      {notAsked.length > 0 && <p className="group-message-note">{joinNames(notAsked)} {notAsked.length === 1 ? "wasn’t" : "weren’t"} asked
        this time: up to three companions reply to one message.</p>}
    </article>;
  }
  const character = roster.get(message.companion);
  return <article className="group-message" data-author={message.companion}>
    <Portrait image={character?.image}/>
    <div className="group-bubble"><h3>{character?.name ?? "Companion"}</h3><MessageText text={message.text} handles={handles}/>{time}</div>
  </article>;
}

export default function GroupThread({ accountId, group, members, roster, thread, draft, waiting, next, notice, mobile, infoOpen, headingRef, onBack, onInfo, onDraft, onSend, onRetry, onOlder, onReload, onMembers }) {
  const headingId = useId();
  const log = useRef(null);
  const handles = new Set(members.filter(member => member.available).map(member => mentionHandle(member).toLowerCase()));
  const items = thread?.items ?? [];
  const lastId = items.at(-1)?.id;
  const canSend = group.can_send;
  const typing = waiting || next ? typingText(next, roster) : "";
  useLayoutEffect(() => {
    if (log.current) log.current.scrollTop = log.current.scrollHeight;
  }, [lastId, typing, group.id]);

  return <section className="group-thread" aria-labelledby={headingId}>
    <header className="group-thread-header">
      {onBack && <button className="icon-button group-back" aria-label="Back to groups" onClick={onBack}><Icon name="back"/></button>}
      <GroupArtwork group={group} accountId={accountId}/>
      <div><h2 id={headingId} ref={headingRef} tabIndex={-1}>{group.name}</h2>
        <p>{joinNames(members.map(member => member.name.split(/\s+/)[0]))}</p></div>
      <button className="icon-button group-info-button" aria-label="Group info" title="Group info"
        aria-expanded={mobile ? undefined : infoOpen} aria-controls={mobile ? undefined : `group-info-${group.id}`} onClick={onInfo}>
        <Icon name="info" size={20}/>
      </button>
    </header>
    <div className="group-message-log" ref={log} role="log" aria-label="Group conversation" data-accents={group.settings.accents}
      tabIndex={0} aria-busy={!thread?.loaded || undefined}>
      {thread?.error ? <p className="group-thread-status" role="alert">{thread.error}
        <button className="text-button" onClick={onReload}>Try again</button></p>
        : !thread?.loaded ? <p className="group-thread-status" role="status">Loading messages…</p> : <>
          {thread.nextCursor ? <button className="text-button group-older" onClick={onOlder} disabled={thread.loadingOlder}>
            {thread.loadingOlder ? "Loading…" : "Show earlier messages"}</button>
            : items.length > 0 && <p className="group-thread-divider">JoySide AI keeps the latest {group.history_limit.toLocaleString()} messages</p>}
          {items.length === 0 && <div className="group-thread-empty"><GroupArtwork group={group} accountId={accountId}/>
            <h3>Say hello</h3><p>Write to everyone, or use @ to ask someone directly.</p></div>}
          {items.map(message => <GroupMessage key={message.id} message={message} roster={roster} handles={handles}
            retryDisabled={waiting || !canSend} onRetry={onRetry}/>)}
        </>}
      {typing && <p className="group-typing" role="status"><span aria-hidden="true"><i/><i/><i/></span>{typing}</p>}
    </div>
    {notice && <p className="group-notice" role="alert">{notice}</p>}
    {!canSend && <div className="group-blocked"><p>This group needs at least two companions you can talk to.</p>
      <button className="button soft" onClick={onMembers}>Manage members</button></div>}
    <GroupComposer key={group.id} group={group} members={members} draft={draft} disabled={!canSend} waiting={waiting}
      onDraft={onDraft} onSend={onSend}/>
  </section>;
}
