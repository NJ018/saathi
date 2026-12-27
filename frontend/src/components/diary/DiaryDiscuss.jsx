import { useEffect, useId, useRef, useState } from "react";
import { discussDiary } from "../../api/client";
import { newTurnId } from "../../lib/groups";
import { codePoints, isBlank } from "../../lib/journal/entries";
import { conversationHistory, failureFor } from "../../lib/turns";
import Dialog from "../Dialog";
import { Icon, Portrait } from "../Ui";

// The server accepts up to this many characters (DIARY_DISCUSS_CHARS). Longer text is never cut here:
// the user is asked to shorten it.
export const EXCERPT_CHARS = 2_000;
const MESSAGE_CHARS = 2_000;
const OPENERS = {
  english: "I wrote this in my diary. Could we talk about it?",
  hinglish: "Maine yeh apni diary mein likha hai. Kya hum iske baare mein baat kar sakte hain?",
  hindi: "मैंने यह अपनी डायरी में लिखा है। क्या हम इसके बारे में बात कर सकते हैं?",
};
const STEPS = { excerpt: "Step 1 of 3: Choose what to share", companion: "Step 2 of 3: Choose a companion",
  preview: "Step 3 of 3: Check what will be sent" };

export function Conversation({ messages, name, sending, onRetry }) {
  return <ol className="diary-discuss-log" aria-label={`Conversation with ${name}`} aria-live="polite">
    {messages.map(message => <li key={message.id} data-from={message.from} data-crisis={message.crisis || undefined}>
      <span className="sr-only">{message.from === "me" ? "You:" : `${name}:`}</span>
      <p>{message.text}</p>
      {message.notice && <small>{message.notice}</small>}
      {message.status === "pending" && <small role="status">Sending…</small>}
      {message.status === "failed" && <small role="alert">{message.failure.text}
        {message.failure.retryable && <button type="button" className="text-button" disabled={sending} onClick={() => onRetry(message)}>Try again</button>}</small>}
    </li>)}
  </ol>;
}

// Talking with a companion about part of an entry. The user chooses the text and the companion, and sees
// exactly what will be sent before anything leaves the device. Opening this, choosing a companion or
// cancelling sends nothing. The conversation lives only in this dialog: closing it ends it, and nothing is
// saved, remembered or spoken. Each message carries the same confirmed text, because the server keeps none.
export default function DiaryDiscuss({ accountId, source, rows, loading, error, language, onRetry, onClose }) {
  const ids = { excerpt: useId(), opener: useId(), reply: useId(), companions: useId() };
  const [step, setStep] = useState("excerpt");
  const [excerpt, setExcerpt] = useState(() => source.selected || source.whole);
  const [companion, setCompanion] = useState(null);
  const [opener, setOpener] = useState(() => OPENERS[language] ?? OPENERS.english);
  const [messages, setMessages] = useState([]);
  const [sending, setSending] = useState(false);
  const [draft, setDraft] = useState("");
  const [ending, setEnding] = useState(false);
  const controller = useRef(null);
  const alive = useRef(true);
  useEffect(() => () => { alive.current = false; controller.current?.abort(); }, []);

  const length = codePoints(excerpt);
  const tooLong = length > EXCERPT_CHARS;
  const chosen = rows.find(row => row.character.key === companion)?.character;
  const name = chosen?.name ?? "your companion";

  async function send(text, retry = null) {
    const turnId = retry?.turnId ?? newTurnId("diary");
    const id = retry?.id ?? turnId;
    const history = conversationHistory(messages, retry?.id);
    setMessages(list => retry ? list.map(item => (item.id === id ? { ...item, status: "pending", failure: undefined } : item))
      : [...list, { id, from: "me", text, turnId, status: "pending" }]);
    setSending(true);
    controller.current = new AbortController();
    try {
      const answer = await discussDiary(accountId, { companion: chosen.key, excerpt, message: text, turnId, history }, controller.current.signal);
      if (!alive.current) return false;
      setMessages(list => [...list.map(item => (item.id === id ? { id, from: "me", text, turnId } : item)),
        { id: `${id}-reply`, from: "bot", text: answer.reply, crisis: answer.crisis, notice: answer.ai_notice }]);
      return true;
    } catch (failure) {
      if (!alive.current) return false;
      setMessages(list => list.map(item => (item.id === id ? { ...item, status: "failed", failure: failureFor(failure) } : item)));
      return false;
    } finally {
      if (alive.current) setSending(false);
    }
  }

  function start() {
    setStep("conversation");
    send(opener);
  }

  async function reply(event) {
    event.preventDefault();
    const text = draft.trim();
    if (!text || sending) return;
    setDraft("");
    await send(text);
  }

  // Closing mid-conversation asks first, because the conversation can't be opened again.
  function requestClose() {
    if (step === "conversation" && messages.length && !ending) setEnding(true);
    else onClose();
  }

  const title = step === "conversation" ? `Talking with ${name}` : "Discuss with a companion";
  return <Dialog title={title} className="diary-discuss-dialog" onClose={requestClose}>
    {STEPS[step] && <p className="diary-discuss-step">{STEPS[step]}</p>}

    {step === "excerpt" && <>
      <p>Only the text in this box is shared, and only after you check it and choose Send. The entry’s title, date, mood and tags, and your other entries, stay private.</p>
      <label className="diary-discuss-field" htmlFor={ids.excerpt}>{source.selected ? "Your selected text" : "Your entry"}</label>
      <textarea id={ids.excerpt} rows={7} value={excerpt} onChange={event => setExcerpt(event.target.value)} aria-describedby={`${ids.excerpt}-count`}/>
      <p id={`${ids.excerpt}-count`} className={`diary-discuss-count${tooLong ? " diary-over" : ""}`}>{length.toLocaleString()} of {EXCERPT_CHARS.toLocaleString()} characters</p>
      {!source.selected && <p className="diary-discuss-hint">To share only part of it, edit the text here, or close this and select the part in your entry first.</p>}
      {tooLong && <p className="diary-error" role="alert">This is longer than {EXCERPT_CHARS.toLocaleString()} characters. Shorten it to share it. Nothing is cut for you.</p>}
      <div className="diary-discuss-actions"><button type="button" className="button soft" onClick={onClose}>Cancel</button>
        <button type="button" className="button primary" disabled={isBlank(excerpt) || tooLong} onClick={() => setStep("companion")}>Choose a companion</button></div>
    </>}

    {step === "companion" && <>
      <fieldset className="diary-discuss-companions" aria-describedby={ids.companions}>
        <legend>Who would you like to talk with?</legend>
        <p id={ids.companions}>Choosing sends nothing yet.</p>
        {loading && <p role="status">Finding your companions…</p>}
        {error && <p role="alert">{error} <button type="button" className="text-button" onClick={onRetry}>Try again</button></p>}
        {!loading && !error && !rows.length && <p>No companions are available.</p>}
        {rows.map(row => <label key={row.character.key}>
          <input type="radio" name={ids.companions} value={row.character.key} checked={companion === row.character.key}
            onChange={() => setCompanion(row.character.key)}/>
          <Portrait image={row.character.image}/><span><strong>{row.character.name}</strong><small>{row.character.role}</small></span>
        </label>)}
      </fieldset>
      <div className="diary-discuss-actions"><button type="button" className="button soft" onClick={() => setStep("excerpt")}>Back</button>
        <button type="button" className="button primary" disabled={!chosen} onClick={() => setStep("preview")}>Check what will be sent</button></div>
    </>}

    {step === "preview" && <>
      <p>This is what {name} will receive:</p>
      <figure className="diary-discuss-preview" aria-label="Text you’re sharing">
        <figcaption>From your diary</figcaption>
        <blockquote>{excerpt}</blockquote>
      </figure>
      <label className="diary-discuss-field" htmlFor={ids.opener}>Your message to {name}</label>
      <textarea id={ids.opener} rows={2} maxLength={MESSAGE_CHARS} value={opener} onChange={event => setOpener(event.target.value)}/>
      <div className="diary-discuss-notice"><Icon name="lock" size={16}/>
        <p>When you choose Send, this text and your message go to JoySide AI’s server and to the AI provider that writes {name}’s replies. The provider may keep copies for a limited time under its own retention rules.
          JoySide AI doesn’t save this conversation: nothing is added to your chats, memories or saved details, and replies aren’t spoken. Each message uses one chat message from your daily allowance.</p></div>
      <div className="diary-discuss-actions"><button type="button" className="button soft" onClick={() => setStep("excerpt")}>Edit the text</button>
        <button type="button" className="button soft" onClick={onClose}>Cancel</button>
        <button type="button" className="button primary" disabled={isBlank(opener)} onClick={start}>Send to {name}</button></div>
    </>}

    {step === "conversation" && <>
      <details className="diary-discuss-shared"><summary>What you shared</summary><blockquote>{excerpt}</blockquote></details>
      <Conversation messages={messages} name={name} sending={sending} onRetry={message => send(message.text, message)}/>
      {ending ? <div className="diary-decision" role="group" aria-label="End the conversation">
        <p>End this conversation? It isn’t saved, so it can’t be opened again.</p>
        <button type="button" className="button soft" onClick={() => setEnding(false)}>Keep talking</button>
        <button type="button" className="button diary-danger" onClick={onClose}>End conversation</button>
      </div> : <>
        <form className="diary-discuss-reply" onSubmit={reply}>
          <label className="sr-only" htmlFor={ids.reply}>Message {name}</label>
          <textarea id={ids.reply} rows={2} maxLength={MESSAGE_CHARS} value={draft} placeholder={`Reply to ${name}…`}
            onChange={event => setDraft(event.target.value)}
            onKeyDown={event => { if (event.key === "Enter" && !event.shiftKey) reply(event); }}/>
          <button type="submit" className="button primary" disabled={sending || !draft.trim()}><Icon name="send" size={15}/>Send</button>
        </form>
        <p className="diary-discuss-note">Each message includes the text you shared. This conversation isn’t saved: closing it ends it.</p>
        <div className="diary-discuss-actions"><button type="button" className="button soft" onClick={requestClose}>End conversation</button></div>
      </>}
    </>}
  </Dialog>;
}
