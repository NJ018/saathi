import { useState } from "react";
import { promptAt, promptIndexFor } from "../../lib/mood/prompts";
import { COMPANION_HINTS, COMPANION_LINES, suggestionsFor } from "../../lib/mood/suggestions";
import { moodLabel } from "../../lib/moods";
import Dialog from "../Dialog";
import ScreenLink from "../ScreenLink";
import { Icon, Portrait } from "../Ui";

// A few things the user might try for the mood shown. Following one opens the activity and nothing more.
export function MoodSuggestions({ mood, today, language, navigate, onDiary }) {
  const items = mood ? suggestionsFor(mood) : [];
  return <section className="insights-card mood-suggestions" aria-labelledby="mood-suggestions-title" data-mood={mood || undefined}>
    <header className="insights-card-heading"><h2 id="mood-suggestions-title">Something you might try</h2></header>
    {!mood ? <p className="mood-muted">Choose a mood or check in, and a few ideas will appear here.</p> : !items.length
      ? <p className="mood-muted">There are no ideas for this mood in this version of JoySide AI.</p> : <>
        <p className="mood-muted">For {moodLabel(mood, language)}, you might try one of these, or anything else you prefer.</p>
        <ul>{items.map(item => <li key={item.id}>{item.diaryPrompt
          ? <button type="button" className="mood-suggestion" onClick={() => onDiary({ prompt: promptAt(promptIndexFor(today), language) })}>
            <Icon name={item.icon} size={18}/><span>{item.title}</span><Icon name="arrow" size={15}/></button>
          : <ScreenLink className="mood-suggestion" to={item.to} search={item.search} navigate={navigate}>
            <Icon name={item.icon} size={18}/><span>{item.title}</span><Icon name="arrow" size={15}/></ScreenLink>}</li>)}</ul>
        <p className="mood-small-print">Nothing starts or plays until you choose it there.</p>
      </>}
  </section>;
}

// A prompt chosen by date, never from check-ins or notes.
export function MoodPrompt({ today, language, onWrite }) {
  const [offset, setOffset] = useState(0);
  const prompt = promptAt(promptIndexFor(today) + offset, language);
  return <section className="insights-card mood-prompt" aria-labelledby="mood-prompt-title">
    <header className="insights-card-heading"><h2 id="mood-prompt-title">A moment to reflect</h2></header>
    <p className="mood-prompt-text" aria-live="polite" lang={language === "hindi" ? "hi" : language === "hinglish" ? "hi-Latn" : undefined}>{prompt}</p>
    <div className="mood-prompt-actions">
      <button type="button" className="text-button" onClick={() => setOffset(value => value + 1)}>Another prompt</button>
      <button type="button" className="button soft" onClick={() => onWrite(prompt)}><Icon name="book" size={16}/>Write in My Diary</button>
    </div>
  </section>;
}

// Opening a companion's chat from Mood Insights sends nothing. Only eligible companions are in `rows`.
function CompanionPicker({ rows, mood, loading, error, onRetry, onChat, onClose }) {
  const hint = COMPANION_HINTS[mood];
  return <Dialog title="Talk with a companion" className="companion-chat-picker mood-companions" onClose={onClose}>
    <p>Choose a companion to open their chat. Nothing from Mood Insights is sent. Share only what you’d like to.</p>
    {loading && <p role="status">Finding your companions…</p>}
    {error && <p role="alert">{error} <button className="text-button" onClick={onRetry}>Try again</button></p>}
    {!loading && !error && !rows.length && <p>No companions are available.</p>}
    <ul>{rows.map(row => {
      const kind = row.character.category?.key;
      return <li key={row.character.key}><button onClick={() => onChat(row)} aria-label={`Open ${row.character.name} chat`}>
        <Portrait image={row.character.image}/><span><strong>{row.character.name}</strong>
          <small>{row.character.role}{COMPANION_LINES[kind] ? ` · ${COMPANION_LINES[kind]}` : ""}</small>
          {hint && kind === hint && <em className="mood-hint">You might like</em>}</span><Icon name="arrow" size={17}/>
      </button></li>;
    })}</ul>
  </Dialog>;
}

export function MoodCompanionCard({ mood, rows, loading, error, onRetry, onChat }) {
  const [open, setOpen] = useState(false);
  return <section className="insights-card mood-companion" aria-labelledby="mood-companion-title">
    <header className="insights-card-heading"><h2 id="mood-companion-title">Talk it through</h2></header>
    <p className="mood-muted">Open a chat with one of your companions. You choose what to say. To talk about a check-in, open it from your week or history.</p>
    <button type="button" className="button soft" onClick={() => setOpen(true)}><Icon name="chat" size={17}/>Talk with a companion</button>
    {open && <CompanionPicker rows={rows} mood={mood} loading={loading} error={error} onRetry={onRetry}
      onChat={row => { setOpen(false); onChat(row); }} onClose={() => setOpen(false)}/>}
  </section>;
}
