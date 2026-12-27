import { useEffect, useId, useRef, useState } from "react";
import { discussMood } from "../../api/client";
import { formatLocalDay } from "../../lib/dates";
import { newTurnId } from "../../lib/groups";
import { codePoints, isBlank } from "../../lib/journal/entries";
import { promptAt, promptIndexFor } from "../../lib/mood/prompts";
import { COMPANION_HINTS, COMPANION_LINES } from "../../lib/mood/suggestions";
import { isQuickMood, moodLabel } from "../../lib/moods";
import { conversationHistory, failureFor } from "../../lib/turns";
import { Conversation } from "../diary/DiaryDiscuss";
import Dialog from "../Dialog";
import { Icon, Portrait } from "../Ui";

// The server accepts up to this many characters of shared text (MOOD_DISCUSS_CHARS). Longer text is never
// cut here: the user is asked to shorten the note.
export const SHARE_CHARS = 1_000;
const MESSAGE_CHARS = 2_000;
const OPENERS = {
  english: "This is from a mood check-in. Could we talk about it?",
  hinglish: "Yeh mere ek mood check-in se hai. Kya hum iske baare mein baat kar sakte hain?",
  hindi: "यह मेरे एक मूड चेक-इन से है। क्या हम इसके बारे में बात कर सकते हैं?",
};
const STEPS = { share: "Step 1 of 3: Choose what to share", companion: "Step 2 of 3: Choose a companion",
  preview: "Step 3 of 3: Check what will be sent" };
const longDay = day => formatLocalDay(day, { weekday: "long", month: "long", day: "numeric" });

// Exactly what is sent: one line for each part the user ticked. The mood is always included.
export function shareText(checkin, { day = true, intensity = false, note = "" } = {}, language = "english") {
  const lines = [`Mood: ${moodLabel(checkin.mood, language)}`];
  if (day) lines.push(`Day: ${longDay(checkin.day)}`);
  if (intensity && checkin.intensity) lines.push(`Intensity: ${checkin.intensity} of 5`);
  if (note && !isBlank(note)) lines.push(`Note: ${note.trim()}`);
  return lines.join("\n");
}

// Talking with a companion about one check-in. The user ticks what to share (the note is left out unless
// they tick it), chooses a companion and sees exactly what will be sent before anything leaves the device.
// Opening this, ticking, choosing or cancelling sends nothing. The conversation lives only in this dialog:
// closing it ends it, and nothing is saved, remembered or spoken. Each message carries the same text.
export function MoodDiscuss({ accountId, checkin, note, rows, loading, error, language, onRetry, onClose }) {
  const ids = { note: useId(), opener: useId(), reply: useId(), companions: useId() };
  const [step, setStep] = useState("share");
  const [parts, setParts] = useState({ day: true, intensity: false, note: false });
  const [noteText, setNoteText] = useState(note ?? "");
  const [companion, setCompanion] = useState(null);
  const [opener, setOpener] = useState(() => OPENERS[language] ?? OPENERS.english);
  const [messages, setMessages] = useState([]);
  const [sending, setSending] = useState(false);
  const [draft, setDraft] = useState("");
  const [ending, setEnding] = useState(false);
  const controller = useRef(null);
  const alive = useRef(true);
  useEffect(() => () => { alive.current = false; controller.current?.abort(); }, []);

  const hasNote = Boolean(note && !isBlank(note));
  const excerpt = shareText(checkin, { day: parts.day, intensity: parts.intensity, note: parts.note ? noteText : "" }, language);
  const length = codePoints(excerpt);
  const tooLong = length > SHARE_CHARS;
  const chosen = rows.find(row => row.character.key === companion)?.character;
  const name = chosen?.name ?? "your companion";
  const hint = COMPANION_HINTS[checkin.mood];
  const tick = key => event => setParts(previous => ({ ...previous, [key]: event.target.checked }));

  async function send(text, retry = null) {
    const turnId = retry?.turnId ?? newTurnId("mood");
    const id = retry?.id ?? turnId;
    const history = conversationHistory(messages, retry?.id);
    setMessages(list => retry ? list.map(item => (item.id === id ? { ...item, status: "pending", failure: undefined } : item))
      : [...list, { id, from: "me", text, turnId, status: "pending" }]);
    setSending(true);
    controller.current = new AbortController();
    try {
      const answer = await discussMood(accountId, { companion: chosen.key, excerpt, message: text, turnId, history }, controller.current.signal);
      if (!alive.current) return;
      setMessages(list => [...list.map(item => (item.id === id ? { id, from: "me", text, turnId } : item)),
        { id: `${id}-reply`, from: "bot", text: answer.reply, crisis: answer.crisis, notice: answer.ai_notice }]);
    } catch (failure) {
      if (!alive.current) return;
      setMessages(list => list.map(item => (item.id === id ? { ...item, status: "failed", failure: failureFor(failure) } : item)));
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

  function requestClose() {
    if (step === "conversation" && messages.length && !ending) setEnding(true);
    else onClose();
  }

  const title = step === "conversation" ? `Talking with ${name}` : "Talk about this check-in";
  return <Dialog title={title} className="diary-discuss-dialog mood-discuss" onClose={requestClose}>
    {STEPS[step] && <p className="diary-discuss-step">{STEPS[step]}</p>}

    {step === "share" && <>
      <fieldset className="mood-share-parts">
        <legend>What would you like to share?</legend>
        <label><input type="checkbox" checked disabled/>
          <span>Mood: {moodLabel(checkin.mood, language)}<small>Always included</small></span></label>
        <label><input type="checkbox" checked={parts.day} onChange={tick("day")}/>
          <span>Day: {longDay(checkin.day)}</span></label>
        <label><input type="checkbox" checked={parts.intensity} disabled={!checkin.intensity} onChange={tick("intensity")}/>
          <span>Intensity: {checkin.intensity ? `${checkin.intensity} of 5` : "Not given"}</span></label>
        <label><input type="checkbox" checked={parts.note} disabled={!hasNote} onChange={tick("note")}/>
          <span>Your note{!hasNote && <small>This check-in has no note</small>}
            {hasNote && <small>Private. Left out unless you tick this.</small>}</span></label>
      </fieldset>
      {parts.note && <>
        <label className="diary-discuss-field" htmlFor={ids.note}>The note you’re sharing</label>
        <textarea id={ids.note} rows={4} value={noteText} onChange={event => setNoteText(event.target.value)}/>
        <p className="diary-discuss-hint">To share only part of it, edit it here. Your check-in doesn’t change.</p>
      </>}
      <p className={`diary-discuss-count${tooLong ? " diary-over" : ""}`}>{length.toLocaleString()} of {SHARE_CHARS.toLocaleString()} characters</p>
      {tooLong && <p className="diary-error" role="alert">This is longer than {SHARE_CHARS.toLocaleString()} characters. Shorten the note to share it. Nothing is cut for you.</p>}
      <p className="diary-discuss-hint">Your other check-ins, notes and diary stay private.</p>
      <div className="diary-discuss-actions"><button type="button" className="button soft" onClick={onClose}>Cancel</button>
        <button type="button" className="button primary" disabled={tooLong || (parts.note && isBlank(noteText))} onClick={() => setStep("companion")}>Choose a companion</button></div>
    </>}

    {step === "companion" && <>
      <fieldset className="diary-discuss-companions" aria-describedby={ids.companions}>
        <legend>Who would you like to talk with?</legend>
        <p id={ids.companions}>Choosing sends nothing yet.</p>
        {loading && <p role="status">Finding your companions…</p>}
        {error && <p role="alert">{error} <button type="button" className="text-button" onClick={onRetry}>Try again</button></p>}
        {!loading && !error && !rows.length && <p>No companions are available.</p>}
        {rows.map(row => {
          const kind = row.character.category?.key;
          return <label key={row.character.key}>
            <input type="radio" name={ids.companions} value={row.character.key} checked={companion === row.character.key}
              onChange={() => setCompanion(row.character.key)}/>
            <Portrait image={row.character.image}/><span><strong>{row.character.name}</strong>
              <small>{row.character.role}{COMPANION_LINES[kind] ? ` · ${COMPANION_LINES[kind]}` : ""}</small>
              {hint && kind === hint && <em className="mood-hint">You might like</em>}</span>
          </label>;
        })}
      </fieldset>
      <div className="diary-discuss-actions"><button type="button" className="button soft" onClick={() => setStep("share")}>Back</button>
        <button type="button" className="button primary" disabled={!chosen} onClick={() => setStep("preview")}>Check what will be sent</button></div>
    </>}

    {step === "preview" && <>
      <p>This is what {name} will receive:</p>
      <figure className="diary-discuss-preview mood-share-preview" aria-label="What you’re sharing">
        <figcaption>From your check-in</figcaption>
        <blockquote>{excerpt}</blockquote>
      </figure>
      <label className="diary-discuss-field" htmlFor={ids.opener}>Your message to {name}</label>
      <textarea id={ids.opener} rows={2} maxLength={MESSAGE_CHARS} value={opener} onChange={event => setOpener(event.target.value)}/>
      <div className="diary-discuss-notice"><Icon name="lock" size={16}/>
        <p>When you choose Send, this text and your message go to JoySide AI’s server and to the AI provider that writes {name}’s replies. The provider may keep copies for a limited time under its own retention rules.
          JoySide AI doesn’t save this conversation: nothing is added to your chats, memories or saved details, and replies aren’t spoken. Each message uses one chat message from your daily allowance.</p></div>
      <div className="diary-discuss-actions"><button type="button" className="button soft" onClick={() => setStep("share")}>Change what’s shared</button>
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
        <p className="diary-discuss-note">Each message includes what you shared. This conversation isn’t saved: closing it ends it.</p>
        <div className="diary-discuss-actions"><button type="button" className="button soft" onClick={requestClose}>End conversation</button></div>
      </>}
    </>}
  </Dialog>;
}

// Inside a check-in: write about it in My Diary, or talk about it with a companion. Opening My Diary brings
// only what is ticked here, shown exactly; nothing is saved until the user saves the entry there.
export function MoodShareActions({ checkin, note, language, onDiary, onDiscuss, onKeep }) {
  const id = useId();
  const [open, setOpen] = useState(false);
  const diaryMood = isQuickMood(checkin.mood);
  const hasNote = Boolean(note && !isBlank(note));
  const [withMood, setWithMood] = useState(diaryMood);
  const [withNote, setWithNote] = useState(false);
  const [offset, setOffset] = useState(0);
  const [withPrompt, setWithPrompt] = useState(true);
  const prompt = promptAt(promptIndexFor(checkin.day) + offset, language);

  if (!open) return <div className="mood-share-actions">
    <button type="button" className="button soft" onClick={() => setOpen(true)}><Icon name="book" size={16}/>Write about it in My Diary</button>
    <button type="button" className="button soft" onClick={() => onDiscuss(checkin, note)}><Icon name="chat" size={16}/>Talk about it with a companion</button>
    {hasNote && onKeep && <button type="button" className="button soft" onClick={() => onKeep(checkin, note)}><Icon name="bookmark" size={16}/>Keep this reflection</button>}
  </div>;

  return <section className="mood-diary-handoff" aria-labelledby={`${id}-title`}>
    <h3 id={`${id}-title`}>Write about it in My Diary</h3>
    <fieldset>
      <legend className="sr-only">What to bring to the new entry</legend>
      <label><input type="checkbox" checked={withPrompt} onChange={event => setWithPrompt(event.target.checked)}/><span>A writing prompt</span></label>
      <label><input type="checkbox" checked={withMood} disabled={!diaryMood} onChange={event => setWithMood(event.target.checked)}/>
        <span>The mood{!diaryMood && <small>My Diary offers five moods, and {moodLabel(checkin.mood, language)} isn’t one of them</small>}</span></label>
      <label><input type="checkbox" checked={withNote} disabled={!hasNote} onChange={event => setWithNote(event.target.checked)}/>
        <span>The note, as the start of your writing{!hasNote && <small>This check-in has no note</small>}</span></label>
    </fieldset>
    <dl className="mood-handoff-preview" aria-label="The new entry will open with">
      <div><dt>Prompt</dt><dd>{withPrompt ? <>{prompt} <button type="button" className="text-button" onClick={() => setOffset(value => value + 1)}>Another prompt</button></> : "None"}</dd></div>
      <div><dt>Mood</dt><dd>{withMood && diaryMood ? moodLabel(checkin.mood, language) : "Not included"}</dd></div>
      <div><dt>Writing</dt><dd>{withNote && hasNote ? <span className="mood-note-text">{note}</span> : "Starts empty"}</dd></div>
    </dl>
    <p className="mood-small-print">This opens a new entry in My Diary. Nothing is saved until you save it there, and your check-in stays as it is.</p>
    <div className="settings-actions">
      <button type="button" className="button soft" onClick={() => setOpen(false)}>Cancel</button>
      <button type="button" className="button primary" onClick={() => onDiary({ prompt: withPrompt ? prompt : "",
        mood: withMood && diaryMood ? checkin.mood : "", note: withNote && hasNote ? note : "" })}>Open My Diary</button>
    </div>
  </section>;
}
