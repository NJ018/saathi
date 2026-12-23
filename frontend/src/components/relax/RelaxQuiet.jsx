import { useId, useState } from "react";
import { relaxTalk, relaxWords } from "../../api/client";
import { newTurnId } from "../../lib/groups";
import { conversationHistory, failureFor } from "../../lib/turns";
import { Icon } from "../Ui";
import { Countdown } from "./RelaxActivities";

// Talking with the companion. Every reply is one chat turn through the same checked pipeline as chat,
// with nothing remembered: the conversation lives in this page only, so a reload can lose it.

function useConversation(accountId, sessionId) {
  const [messages, setMessages] = useState([]);
  const [sending, setSending] = useState(false);

  async function send(text, retry = null) {
    const turnId = retry?.turnId ?? newTurnId("relax");
    const id = retry?.id ?? turnId;
    const history = conversationHistory(messages, retry?.id);
    setMessages(list => retry ? list.map(item => (item.id === id ? { ...item, status: "pending", failure: undefined } : item))
      : [...list, { id, from: "me", text, turnId, status: "pending" }]);
    setSending(true);
    try {
      const answer = await relaxTalk(accountId, sessionId, { message: text, turnId, history });
      setMessages(list => [...list.map(item => (item.id === id ? { id, from: "me", text, turnId } : item)),
        { id: `${id}-reply`, from: "bot", text: answer.reply, crisis: answer.crisis, notice: answer.ai_notice }]);
      return true;
    } catch (error) {
      setMessages(list => list.map(item => (item.id === id ? { ...item, status: "failed", failure: failureFor(error) } : item)));
      return false;
    } finally {
      setSending(false);
    }
  }

  return { messages, sending, send };
}

function Conversation({ messages, companion, sending, onRetry }) {
  if (!messages.length) return null;
  return <ol className="relax-quiet-log" aria-label={`Conversation with ${companion.name}`} aria-live="polite">
    {messages.map(message => <li key={message.id} data-from={message.from} data-crisis={message.crisis || undefined}>
      <span className="sr-only">{message.from === "me" ? "You:" : `${companion.name}:`}</span>
      <p>{message.text}</p>
      {message.notice && <small>{message.notice}</small>}
      {message.status === "pending" && <small role="status">Sending…</small>}
      {message.status === "failed" && <small role="alert">{message.failure.text}
        {message.failure.retryable && <button type="button" className="text-button" disabled={sending} onClick={() => onRetry(message)}>Try again</button>}</small>}
    </li>)}
  </ol>;
}

export function QuietPanel({ session, receivedAt, accountId, companion }) {
  const id = useId();
  const [draft, setDraft] = useState("");
  const { messages, sending, send } = useConversation(accountId, session.id);
  const open = session.status === "running" || session.status === "paused";
  if (!companion) {
    return <div className="relax-panel relax-quiet">
      {session.phase_ms != null && <Countdown session={session} receivedAt={receivedAt} label="Quiet time"/>}
      <p className="relax-cue">A quiet moment on your own. Choose a companion next time if you'd like someone to talk to.</p>
    </div>;
  }

  async function submit(event) {
    event.preventDefault();
    const text = draft.trim();
    if (!text || sending) return;
    setDraft("");
    await send(text);
  }

  return <div className="relax-panel relax-quiet">
    {session.phase_ms != null && <Countdown session={session} receivedAt={receivedAt} label="Quiet time"/>}
    {!messages.length && <p className="relax-cue">{companion.name} is here with you. Talk only if you want to; sitting quietly is fine too.</p>}
    <Conversation messages={messages} companion={companion} sending={sending} onRetry={message => send(message.text, message)}/>
    <form className="relax-quiet-form" onSubmit={submit}>
      <label className="sr-only" htmlFor={id}>Message {companion.name}</label>
      <textarea id={id} rows={2} maxLength={2000} value={draft} disabled={!open} placeholder={`Say something to ${companion.name}…`}
        onChange={event => setDraft(event.target.value)}
        onKeyDown={event => { if (event.key === "Enter" && !event.shiftKey) submit(event); }}/>
      <button type="submit" className="relax-quiet-button strong" disabled={!open || sending || !draft.trim()}><Icon name="send" size={15}/>Send</button>
    </form>
    <p className="relax-privacy"><Icon name="lock" size={14}/>Nothing here is saved: no chat history, memories or saved details. Reloading the page may lose this conversation. Each message uses one chat message from your daily allowance.</p>
  </div>;
}

// A few words written by the companion, only when asked: one chat turn. The words stay on this page.
export function CompanionWords({ accountId, session, companion }) {
  const [words, setWords] = useState(null);
  const [asking, setAsking] = useState(false);
  const [problem, setProblem] = useState("");
  const [turnId, setTurnId] = useState(() => newTurnId("words"));

  async function ask() {
    setAsking(true);
    setProblem("");
    try {
      const answer = await relaxWords(accountId, session.id, turnId);
      setWords(answer.reply);
      setTurnId(newTurnId("words"));
    } catch (error) {
      const failure = failureFor(error);
      if (!failure.retryable) setTurnId(newTurnId("words"));
      setProblem(failure.text);
    } finally {
      setAsking(false);
    }
  }

  return <div className="relax-words">
    <button type="button" className="button soft" disabled={asking} onClick={ask}>{asking ? `Asking ${companion.name}…` : `Ask ${companion.name} for a few words`}</button>
    <p className="relax-player-note">Written by {companion.name}'s AI just for now, using one chat message from your daily allowance. Not saved.</p>
    {words && <blockquote className="relax-words-reply">{words}</blockquote>}
    {problem && <p className="relax-problem" role="alert">{problem}</p>}
  </div>;
}

// Sharing a gratitude reflection is a deliberate step: the exact words are shown before anything is sent.
export function ShareReflection({ accountId, session, companion, text }) {
  const [confirming, setConfirming] = useState(false);
  const { messages, sending, send } = useConversation(accountId, session.id);
  const shared = messages.length > 0;
  if (!text.trim() && !shared) return null;
  return <div className="relax-share">
    {!confirming && !shared && <button type="button" className="relax-quiet-button" onClick={() => setConfirming(true)}>
      <Icon name="heart" size={15}/>Share with {companion.name}</button>}
    {confirming && <div className="relax-confirm" role="alertdialog" aria-label={`Share with ${companion.name}?`}>
      <p>This is exactly what {companion.name} will read. It's sent once, as a chat message that isn't saved anywhere:</p>
      <blockquote>{text.trim()}</blockquote>
      <button type="button" className="relax-quiet-button strong" disabled={sending}
        onClick={async () => { setConfirming(false); await send(text.trim()); }}>Share it</button>
      <button type="button" className="relax-quiet-button" onClick={() => setConfirming(false)}>Don't share</button>
    </div>}
    <Conversation messages={messages} companion={companion} sending={sending} onRetry={message => send(message.text, message)}/>
  </div>;
}
