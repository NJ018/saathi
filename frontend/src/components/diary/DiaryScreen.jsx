import { useEffect, useState } from "react";
import { dailyWritingPrompt, diaryTags, entryTitle, filterDiaryEntries, gratitudePrompt, readDiaryEntries } from "../../lib/diary";
import { formatLocalDay, localDay, monthStart, parseLocalDay } from "../../lib/dates";
import { moods } from "../../lib/moods";
import { writeStored } from "../../lib/state";
import { Icon, MoodFace } from "../Ui";
import CompanionChatPicker from "../CompanionChatPicker";
import DiaryCalendar from "./DiaryCalendar";
import DiaryEditor from "./DiaryEditor";

const emptyFilters = { day: "", query: "", mood: "", tag: "", gratitude: false };

function EntryCard({ entry, onOpen }) {
  const date = formatLocalDay(entry.day, { month: "long", day: "numeric", year: "numeric" });
  const mood = moods.find(option => option.id === entry.mood);
  const title = entryTitle(entry);
  return <article className="diary-entry diary-paper">
    <div className="diary-entry-meta"><time dateTime={entry.day}>{date}</time>{mood && <span><MoodFace mood={mood}/>{mood.label}</span>}</div>
    <h3><button onClick={onOpen}>{title}<Icon name="arrow" size={18}/></button></h3>
    <p>{entry.body}</p>
    {entry.tags.length > 0 && <ul aria-label="Entry tags">{diaryTags.filter(tag => entry.tags.includes(tag.id)).map(tag => <li key={tag.id}>{tag.label}</li>)}</ul>}
  </article>;
}

function EmptyEntries({ filters, hasEntries, onWrite, onClear }) {
  const searching = filters.query.trim() || filters.mood || filters.tag;
  const title = searching ? "No matching entries" : filters.day ? "A blank page for this day"
    : filters.gratitude ? "No gratitude notes yet" : "Your first page is waiting";
  const text = searching ? "Try a different search or clear the filters." : filters.gratitude ? "Start with one small thing you’re grateful for."
    : hasEntries || filters.day ? "Write down something you’d like to remember." : "Start with a thought, a feeling, or a detail from your day.";
  return <div className="diary-empty diary-paper">
    <span className="diary-empty-art" aria-hidden="true"><Icon name={searching ? "search" : filters.gratitude ? "heart" : "book"} size={34}/></span>
    <div><h3>{title}</h3><p>{text}</p>
      {searching ? <button className="text-button" onClick={onClear}>Clear filters</button>
        : <button className="text-button" onClick={onWrite}>{filters.gratitude ? "Write a gratitude note" : "Write an entry"}<Icon name="arrow" size={15}/></button>}</div>
  </div>;
}

export default function DiaryScreen({ accountId, rows, mobile, loading, error, onRetry, onChat }) {
  const storageKey = `saathi_diary:${accountId}`;
  const today = localDay(new Date());
  const [entries, setEntries] = useState(() => readDiaryEntries(storageKey));
  const [month, setMonth] = useState(() => monthStart(parseLocalDay(today)));
  const [filters, setFilters] = useState(emptyFilters);
  const [editor, setEditor] = useState(null);
  const [discuss, setDiscuss] = useState(false);
  const [feedback, setFeedback] = useState("");
  const prompt = dailyWritingPrompt(today);
  const gratitudeCount = entries.filter(entry => entry.tags.includes("gratitude")).length;
  const visibleEntries = filterDiaryEntries(entries, filters);
  const hasFilters = filters.day || filters.query.trim() || filters.mood || filters.tag;

  useEffect(() => {
    function refresh(event) { if (event.key === storageKey || event.key === null) setEntries(readDiaryEntries(storageKey)); }
    window.addEventListener("storage", refresh);
    return () => window.removeEventListener("storage", refresh);
  }, [storageKey]);

  function updateFilters(fields) { setFilters(previous => ({ ...previous, ...fields })); }

  function openEditor(options = {}) {
    setFeedback("");
    setEditor({ day: filters.day || today, ...options });
  }

  function writeGratitude() { openEditor({ gratitude: true, prompt: gratitudePrompt }); }

  function saveEntry(fields) {
    const entry = { ...fields, id: fields.id ?? crypto.randomUUID(), updatedAt: Date.now() };
    const current = readDiaryEntries(storageKey).filter(item => item.id !== entry.id);
    const next = [...current, entry];
    if (!writeStored(storageKey, next)) return false;
    setEntries(next);
    setMonth(monthStart(parseLocalDay(entry.day)));
    if (!filterDiaryEntries([entry], filters).length) {
      setFilters({ ...emptyFilters, day: filters.day ? entry.day : "", gratitude: filters.gratitude && entry.tags.includes("gratitude") });
    }
    setEditor(null);
    setFeedback("Entry saved in this browser.");
    return true;
  }

  function removeEntry(id) {
    const next = readDiaryEntries(storageKey).filter(entry => entry.id !== id);
    if (!writeStored(storageKey, next)) return false;
    setEntries(next);
    setEditor(null);
    setFeedback("Entry deleted from this browser.");
    return true;
  }

  const calendar = <DiaryCalendar month={month} selectedDay={filters.day} today={today} entries={entries} onMonth={setMonth}
    onDay={day => updateFilters({ day })}/>;

  return <main className="screen-page diary-screen" tabIndex={-1}>
    <div className="diary-layout">
      <header className="diary-header">
        <div><h1>My Diary</h1><p>A quiet place to put your thoughts into words.</p></div>
        <button className="button primary" onClick={() => openEditor()}><Icon name="pen" size={18}/>New entry</button>
      </header>
      <p className="diary-privacy"><Icon name="lock" size={17}/><span><strong>Saved in this browser.</strong> Anyone with access to this browser profile may be able to read your entries.</span></p>
      <div className="diary-columns">
        <div className="diary-main-column">
          <section className="diary-prompt" aria-labelledby="diary-prompt-heading">
            <header><Icon name="sun" size={18}/><h2 id="diary-prompt-heading">Today’s writing prompt</h2></header>
            <p>{prompt}</p>
            <button className="diary-link" onClick={() => openEditor({ prompt })}>Write with this prompt<Icon name="arrow" size={16}/></button>
            <Icon className="diary-prompt-leaf" name="leaf" size={128}/>
          </section>
          {mobile && calendar}
          <section className="diary-entries" aria-labelledby="diary-entries-heading">
            <header className="diary-entries-heading"><h2 id="diary-entries-heading">{filters.gratitude ? "Gratitude entries" : "Journal entries"}</h2>
              {filters.gratitude && <button className="text-button" onClick={() => updateFilters({ gratitude: false })}>Show all entries</button>}
            </header>
            <div className="diary-filters" role="group" aria-label="Search and filter entries">
              <div className="search-field"><Icon name="search" size={18}/><input type="search" aria-label="Search entries" placeholder="Search your entries…"
                value={filters.query} onChange={event => updateFilters({ query: event.target.value })}/>
                {filters.query && <button className="clear-chat-search" aria-label="Clear search" onClick={() => updateFilters({ query: "" })}><Icon name="close" size={16}/></button>}
              </div>
              <select aria-label="Filter by mood" value={filters.mood} onChange={event => updateFilters({ mood: event.target.value })}>
                <option value="">All moods</option>{moods.map(mood => <option key={mood.id} value={mood.id}>{mood.label}</option>)}
              </select>
              <select aria-label="Filter by tag" value={filters.tag} onChange={event => updateFilters({ tag: event.target.value })}>
                <option value="">All tags</option>{diaryTags.map(tag => <option key={tag.id} value={tag.id}>{tag.label}</option>)}
              </select>
            </div>
            {hasFilters && <div className="diary-filter-summary"><p role="status">{visibleEntries.length} {visibleEntries.length === 1 ? "entry" : "entries"}{filters.day ? ` · ${formatLocalDay(filters.day)}` : ""}</p>
              <button className="text-button" onClick={() => setFilters({ ...emptyFilters, gratitude: filters.gratitude })}>Reset filters</button>
            </div>}
            {visibleEntries.length > 0 ? <div className="diary-entry-list">{visibleEntries.map(entry => <EntryCard key={entry.id} entry={entry} onOpen={() => openEditor({ entry })}/>)}</div>
              : <EmptyEntries filters={filters} hasEntries={entries.length > 0} onWrite={filters.gratitude ? writeGratitude : () => openEditor()}
                onClear={() => setFilters({ ...emptyFilters, gratitude: filters.gratitude })}/>}
            {feedback && <p className="diary-feedback" role="status">{feedback}</p>}
          </section>
        </div>
        <aside className="diary-side-column" aria-label={mobile ? "Gratitude" : "Calendar and gratitude"}>
          {!mobile && calendar}
          <section className="diary-gratitude diary-paper" aria-labelledby="diary-gratitude-heading">
            <header className="diary-aside-heading"><Icon name="heart" size={20}/><h2 id="diary-gratitude-heading">Gratitude journal</h2></header>
            <p>{gratitudePrompt}</p>
            <div><button className="diary-link" onClick={writeGratitude}>Add gratitude<Icon name="plus" size={16}/></button>
              {gratitudeCount > 0 && !filters.gratitude && <button className="text-button" onClick={() => setFilters({ ...emptyFilters, gratitude: true })}>View gratitude entries</button>}</div>
          </section>
        </aside>
      </div>
    </div>
    {editor && <DiaryEditor entry={editor.entry} entryDay={editor.day} gratitude={editor.gratitude} prompt={editor.prompt}
      onSave={saveEntry} onRemove={removeEntry} onClose={() => setEditor(null)} onDiscuss={() => { setEditor(null); setDiscuss(true); }}/>}
    {discuss && <CompanionChatPicker title="Discuss with a companion" rows={rows} loading={loading} error={error}
      description="Choose a companion to open their chat. Your entry stays in My Diary. You decide what to write and send in Chats."
      onRetry={onRetry} onChat={onChat} onClose={() => setDiscuss(false)}/>}
  </main>;
}
