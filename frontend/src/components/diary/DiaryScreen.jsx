import { useEffect, useRef, useState } from "react";
import { formatChatTimestamp } from "../../lib/state";
import { formatLocalDay, localDay, monthStart, parseLocalDay } from "../../lib/dates";
import { moods } from "../../lib/moods";
import { download } from "../../lib/journal/backup";
import { draftsKey, dropDraftsFor, readDrafts } from "../../lib/journal/drafts";
import { PRESET_TAGS, emptyFilters, entryTitle, filterEntries, knownMood, tagLabel } from "../../lib/journal/entries";
import { journalKey, readJournal, removeLocalEntry, replaceUnreadable, saveLocalEntry } from "../../lib/journal/local";
import { gratitudePrompt, promptAt, promptIndexFor } from "../../lib/journal/prompts";
import useCloudJournal from "../../lib/journal/useCloudJournal";
import Dialog from "../Dialog";
import { Icon, MoodFace } from "../Ui";
import { CloudGlyph, EmptyArt, PromptArt, Sprig } from "./DiaryArt";
import DiaryCalendar from "./DiaryCalendar";
import DiaryDiscuss from "./DiaryDiscuss";
import { KeepKeepsake } from "../memory/KeepDialogs";
import DiaryEditor from "./DiaryEditor";

const PREVIEW_CHARS = 220;

function preview(text) {
  const characters = [...text.trim()];
  return characters.length > PREVIEW_CHARS ? `${characters.slice(0, PREVIEW_CHARS).join("").trimEnd()}…` : characters.join("");
}

function EntryCard({ entry, draft, showPreview, onOpen }) {
  const date = options => formatLocalDay(entry.day, options);
  const mood = knownMood(entry.mood);
  const edited = entry.updatedAt ? formatChatTimestamp(entry.updatedAt) : "";
  return <article className="diary-entry diary-paper" data-tone={mood?.tone ?? "none"}>
    <time className="diary-entry-date" dateTime={entry.day}>
      <span>{date({ weekday: "short" })}</span> <strong>{date({ day: "numeric" })}</strong> <span>{date({ month: "short", year: "numeric" })}</span>
    </time>
    <div className="diary-entry-body">
      <div className="diary-entry-meta">{mood && <span className="diary-entry-mood"><MoodFace mood={mood}/>{mood.label}</span>}
        <span className={`diary-badge${entry.location === "cloud" ? " diary-badge-cloud" : ""}`}>{entry.location === "cloud" ? "Cloud" : "On this device"}</span>
        {draft && <span className="diary-badge diary-badge-warn">{draft.state === "failed" ? "Not saved yet" : draft.state === "conflict" ? "Two versions" : "Unsaved changes"}</span>}</div>
      <h3><button onClick={onOpen}>{entryTitle(entry)}<Icon name="arrow" size={17}/></button></h3>
      {showPreview && <p className="diary-entry-preview">{preview(entry.body)}</p>}
      <div className="diary-entry-foot">
        {entry.tags.length > 0 && <ul aria-label="Entry tags">{entry.tags.map(tag => <li key={tag}>{tagLabel(tag)}</li>)}</ul>}
        {edited && <small>Edited {edited}</small>}
        {entry.copyKept && <small>A copy is also kept on this device</small>}
      </div>
    </div>
  </article>;
}

function EmptyEntries({ filters, hasEntries, onWrite, onClear }) {
  const searching = filters.query.trim() || filters.mood || filters.tags.length || filters.from || filters.to || filters.location;
  const kind = searching ? "search" : filters.day ? "day" : filters.gratitude ? "gratitude" : "journal";
  const title = { search: "No matching entries", day: "A blank page for this day", gratitude: "No gratitude notes yet",
    journal: hasEntries ? "A blank page" : "Every story begins with a page" }[kind];
  const text = searching ? "Try a different search or clear the filters." : filters.gratitude ? "Start with one small thing you’re grateful for."
    : hasEntries || filters.day ? "Write down something you’d like to remember." : "Start with a thought, a feeling, or a detail from your day.";
  const action = { day: "Write an entry", gratitude: "Write a gratitude note", journal: hasEntries ? "Write an entry" : "Write your first entry" }[kind];
  return <div className="diary-empty diary-paper" data-kind={kind}>
    <EmptyArt kind={kind}/>
    <div><h3>{title}</h3><p>{text}</p>
      {searching ? <button className="text-button" onClick={onClear}>Clear filters</button>
        : <button className="button primary diary-empty-write" onClick={onWrite}><Icon name="pen" size={15}/>{action}</button>}</div>
  </div>;
}

// Shown instead of the journal when stored data can't be read. Nothing is written until the user chooses.
function Unreadable({ accountId, journal, onReplaced }) {
  const [confirm, setConfirm] = useState(false);
  const [problem, setProblem] = useState("");
  function save() {
    if (!download("joyside-ai-diary-unreadable.txt", journal.raw, "text/plain")) setProblem("This browser can’t download files here.");
  }
  function replace(keepCopy) {
    const result = replaceUnreadable(accountId, { keepCopy });
    if (result.ok) { setConfirm(false); onReplaced(); }
    else if (result.error === "backup") setProblem("There isn’t room in this browser to keep a copy. Download the data first, then you can replace it without a copy.");
    else setProblem("This browser couldn’t start a new journal. Your data is unchanged.");
  }
  return <section className="diary-recovery diary-paper" role="alert" aria-labelledby="diary-recovery-title">
    <h2 id="diary-recovery-title">Your diary on this device can’t be read</h2>
    <p>The saved data isn’t in a form this version of JoySide AI understands{journal.status === "invalid" ? " (it may be damaged)" : ""}. It hasn’t been changed or deleted, and nothing will be written over it unless you choose to.</p>
    <div className="diary-recovery-actions"><button className="button soft" onClick={save}>Download the unreadable data</button>
      <button className="button soft" onClick={() => { setProblem(""); setConfirm(true); }}>Start a new journal…</button></div>
    {problem && !confirm && <p className="diary-error">{problem}</p>}
    {confirm && <Dialog title="Start a new journal?" className="settings-confirm" onClose={() => setConfirm(false)}>
      <p>The unreadable data will be replaced by an empty journal. JoySide AI keeps a copy in this browser first, if there’s room. Download it before you continue if you may want it later.</p>
      {problem && <p className="diary-error" role="alert">{problem}</p>}
      <div className="settings-confirm-actions"><button className="button soft" onClick={() => setConfirm(false)}>Cancel</button>
        <button className="button soft" onClick={save}>Download first</button>
        {problem.startsWith("There isn’t room") ? <button className="button diary-danger" onClick={() => replace(false)}>Replace without a copy</button>
          : <button className="button diary-danger" onClick={() => replace(true)}>Keep a copy and start fresh</button>}</div>
    </Dialog>}
  </section>;
}

function CloudNotice({ cloud, onOpenSettings }) {
  if (cloud.status === "loading") return <p className="diary-notice" role="status">Loading your cloud journal…</p>;
  if (cloud.status === "error") return <p className="diary-notice diary-notice-cloud" role="alert"><CloudGlyph/>{cloud.error} <button className="text-button" onClick={cloud.reload}>Try again</button></p>;
  if (cloud.settings && !cloud.writable) return <p className="diary-notice diary-notice-cloud" role="status"><CloudGlyph/>
    {cloud.settings.available ? "The cloud journal is off." : "The cloud journal isn’t available right now."} New entries are saved on this device.
    {cloud.entries.length > 0 && " Entries already in the cloud can still be read, downloaded and deleted."}
    {onOpenSettings && <> <button className="text-button" onClick={onOpenSettings}>Cloud journal settings</button></>}</p>;
  return null;
}

// A short, accurate summary of where this journal is kept right now, for the header.
function storageState(journal, cloud) {
  if (journal.status === "unavailable") return ["problem", "This browser’s storage isn’t available"];
  if (journal.status !== "ready") return ["problem", "Your diary on this device needs attention"];
  if (!cloud) return ["device", "Saved in this browser only"];
  if (cloud.status === "loading") return ["pending", "Checking your cloud journal…"];
  if (cloud.status === "error") return ["problem", "Cloud journal not reachable · saved in this browser"];
  if (cloud.writable) return ["cloud", "Saved in this browser and your cloud journal"];
  return ["device", `${cloud.settings?.available ? "Cloud journal off" : "Cloud journal unavailable"} · saved in this browser`];
}

function StorageCard({ cloud, onOpenSettings }) {
  return <section className="diary-storage diary-paper" aria-labelledby="diary-storage-heading">
    <header className="diary-aside-heading"><Icon name="lock" size={17}/><h2 id="diary-storage-heading">Storage and privacy</h2></header>
    <p><strong>{cloud?.writable ? "Saved in this browser, and in your cloud journal for entries you choose." : "Saved in this browser."}</strong> Anyone with access to this browser profile may be able to read entries kept here.</p>
    {onOpenSettings && <button className="text-button" onClick={onOpenSettings}><Icon name="settings" size={15}/>Storage, export and privacy</button>}
  </section>;
}

function Drafts({ drafts, entries, onOpen, onDiscard }) {
  if (!drafts.length) return null;
  return <section className="diary-drafts diary-paper" aria-labelledby="diary-drafts-title">
    <h2 id="diary-drafts-title">Unsaved drafts</h2>
    <p>Kept on this device so your writing isn’t lost. Continue one, or discard it.</p>
    <ul>{drafts.map(draft => {
      const entry = entries.find(item => item.id === draft.entryId);
      const name = draft.fields.title.trim() || (entry ? entryTitle(entry) : preview(draft.fields.body).slice(0, 40) || "Untitled draft");
      return <li key={draft.id}><span><strong>{name}</strong><small>{formatChatTimestamp(draft.savedAt)} · {draft.location === "cloud" ? "cloud entry" : "this device"}</small></span>
        <button className="text-button" onClick={() => onOpen(draft)}>Continue writing</button>
        <button className="text-button" onClick={() => onDiscard(draft)}>Discard</button></li>;
    })}</ul>
  </section>;
}

// `intent` is a new entry another screen asked for (Mood Insights): a prompt, and a mood or writing the user
// chose to bring. It is held in memory only, used once and then dropped.
export default function DiaryScreen({ accountId, rows, mobile, loading, error, onRetry, language, preferences, navigate, onOpenSettings,
  intent = null, onIntentUsed = () => {}, onKept }) {
  const cloud = useCloudJournal(accountId, preferences?.diaryCloud === true);
  const today = localDay(new Date());
  const [journal, setJournal] = useState(() => readJournal(accountId));
  const [drafts, setDrafts] = useState(() => readDrafts(accountId));
  const [month, setMonth] = useState(() => monthStart(parseLocalDay(today)));
  const [filters, setFilters] = useState(emptyFilters);
  const [promptIndex, setPromptIndex] = useState(() => promptIndexFor(today));
  const [editor, setEditor] = useState(null);
  const [discuss, setDiscuss] = useState(null);
  // A copy of an excerpt in the scrapbook, only when the user asks for one.
  const [keeping, setKeeping] = useState(null);
  const [feedback, setFeedback] = useState("");
  // The Discuss button that opened the dialog gets focus back when it closes.
  const discussFrom = useRef(null);
  const keepDrafts = preferences?.diaryDrafts !== false;
  const prompt = promptAt(promptIndex, language);
  const ready = journal.status === "ready";

  // Device entries plus, when this device shows the cloud journal, the cloud ones. A device copy of an
  // uploaded entry is shown once, as the cloud entry, unless it was edited here after the upload.
  const entries = cloud ? cloud.merge(journal.entries) : journal.entries;
  const pending = new Map(drafts.map(draft => [`${draft.location}:${draft.entryId}`, draft]));
  const visibleEntries = filterEntries(entries, filters);
  const gratitudeCount = entries.filter(entry => entry.tags.includes("gratitude")).length;
  const hasFilters = filters.day || filters.query.trim() || filters.mood || filters.tags.length || filters.from || filters.to || filters.location;

  function reload() { setJournal(readJournal(accountId)); setDrafts(readDrafts(accountId)); }

  useEffect(() => {
    if (discuss || keeping || !discussFrom.current) return;
    if (discussFrom.current.isConnected) discussFrom.current.focus();
    discussFrom.current = null;
  }, [discuss, keeping]);

  useEffect(() => {
    function refresh(event) { if ([journalKey(accountId), draftsKey(accountId), null].includes(event.key)) reload(); }
    window.addEventListener("storage", refresh);
    return () => window.removeEventListener("storage", refresh);
  }, [accountId]);

  function updateFilters(fields) { setFilters(previous => ({ ...previous, ...fields })); }

  function openEditor(options = {}) {
    setFeedback("");
    setEditor({ day: filters.day || today, ...options });
  }

  function writeGratitude() { openEditor({ gratitude: true, prompt: gratitudePrompt(language) }); }

  useEffect(() => {
    if (!intent) return;
    onIntentUsed();
    if (!ready) { setFeedback("Your diary on this device can’t be read, so a new entry couldn’t be opened."); return; }
    openEditor({ prompt: intent.prompt || undefined, initial: { mood: intent.mood ?? "", body: intent.note ?? "" } });
  }, [intent]);

  function openDraft(draft) {
    const entry = entries.find(item => item.id === draft.entryId && item.location === draft.location);
    // A draft whose entry has since been deleted comes back as a new entry, never re-creating the old one.
    const restored = entry || draft.base === null ? draft : { ...draft, entryId: crypto.randomUUID(), base: null };
    openEditor({ entry, restored, day: draft.fields.day || today });
  }

  // An entry with unsaved writing kept on this device opens with that writing.
  function openEntry(entry) {
    const draft = keepDrafts && drafts.find(item => item.entryId === entry.id && item.location === entry.location);
    openEditor(draft ? { entry, restored: draft } : { entry });
  }

  function discardDraft(draft) {
    dropDraftsFor(accountId, draft.entryId);
    setDrafts(readDrafts(accountId));
  }

  function save({ id, location, base, fields }) {
    if (location === "cloud") return cloud.save({ id, base, fields });
    const result = saveLocalEntry(accountId, { id, base, fields });
    if (result.entry) reload();
    if (result.error && result.error !== "storage") return { message: "Your diary on this device can’t be read, so the entry wasn’t saved. Your writing is still here." };
    if (result.missing) return { gone: true, message: "This entry was deleted in another tab. You can save your writing as a new entry or copy it." };
    return result;
  }

  async function removeCloud({ id, base }) {
    const result = await cloud.remove({ id, base });
    if (result.ok) { dropDraftsFor(accountId, id); setDrafts(readDrafts(accountId)); }
    return result;
  }

  function remove({ id, location, base }) {
    if (location === "cloud") return removeCloud({ id, base });
    const result = removeLocalEntry(accountId, id, { base });
    if (result.entry || result.missing) {
      dropDraftsFor(accountId, id);
      reload();
      return { ok: true };
    }
    return result.error === "storage" ? { message: "This browser couldn’t delete the entry. Please try again." } : result;
  }

  function closeEditor({ saved, message } = {}) {
    setEditor(null);
    setDrafts(readDrafts(accountId));
    if (saved) {
      setMonth(monthStart(parseLocalDay(saved.day)));
      if (!filterEntries([saved], filters).length) {
        setFilters({ ...emptyFilters, day: filters.day ? saved.day : "", gratitude: filters.gratitude && saved.tags.includes("gratitude") });
      }
    }
    if (message) setFeedback(message);
  }

  const calendar = <DiaryCalendar month={month} selectedDay={filters.day} today={today} entries={entries} onMonth={setMonth}
    onDay={day => updateFilters({ day })}/>;
  const locations = cloud?.writable ? ["device", "cloud"] : ["device"];
  const openDrafts = drafts.filter(draft => !editor || draft.id !== editor.restored?.id);

  const [storageTone, storageLabel] = storageState(journal, cloud);
  const gratitudeCard = <section className="diary-gratitude diary-paper" aria-labelledby="diary-gratitude-heading">
    <Sprig className="diary-gratitude-sprig"/>
    <header className="diary-aside-heading"><Icon name="heart" size={18}/><h2 id="diary-gratitude-heading">Gratitude journal</h2></header>
    <p>{gratitudePrompt(language)}</p>
    {gratitudeCount > 0 && <p className="diary-gratitude-count">{gratitudeCount} {gratitudeCount === 1 ? "note" : "notes"} so far</p>}
    <div className="diary-gratitude-actions"><button className="button diary-gratitude-add" disabled={!ready} onClick={writeGratitude}><Icon name="plus" size={15}/>Add gratitude</button>
      {gratitudeCount > 0 && !filters.gratitude && <button className="text-button" onClick={() => setFilters({ ...emptyFilters, gratitude: true })}>View gratitude entries</button>}</div>
  </section>;
  const storageCard = <StorageCard cloud={cloud} onOpenSettings={onOpenSettings}/>;

  return <main className="screen-page diary-screen" tabIndex={-1}>
    <div className="diary-layout">
      <header className="diary-header">
        <div className="diary-title"><Sprig className="diary-title-sprig"/>
          <div><h1>My Diary</h1><p>A quiet place to put your thoughts into words.</p>
            <p className="diary-storage-state" data-tone={storageTone}><Icon name={storageTone === "problem" ? "info" : "lock"} size={13}/>{storageLabel}</p></div>
        </div>
        <button className="button primary diary-new" disabled={!ready} onClick={() => openEditor()}><Icon name="pen" size={17}/>New entry</button>
      </header>
      {cloud && <CloudNotice cloud={cloud} onOpenSettings={onOpenSettings}/>}
      {(journal.status === "invalid" || journal.status === "unsupported") && <Unreadable accountId={accountId} journal={journal} onReplaced={reload}/>}
      {journal.status === "unavailable" && <p className="diary-error diary-storage-error" role="alert"><Icon name="info" size={16}/>This browser isn’t letting JoySide AI use its storage, so entries can’t be read or saved on this device.</p>}
      {journal.unsupported.length > 0 && <p className="diary-notice" role="status">{journal.unsupported.length} saved {journal.unsupported.length === 1 ? "record" : "records"} can’t be shown in this version of JoySide AI. {journal.unsupported.length === 1 ? "It is" : "They are"} kept exactly as {journal.unsupported.length === 1 ? "it was" : "they were"}.{" "}
        <button className="text-button" onClick={() => download("joyside-ai-diary-records.json", JSON.stringify(journal.unsupported, null, 2))}>Download {journal.unsupported.length === 1 ? "it" : "them"}</button></p>}
      {keepDrafts && <Drafts drafts={openDrafts} entries={entries} onOpen={openDraft} onDiscard={discardDraft}/>}
      <div className="diary-columns">
        <section className="diary-prompt" aria-labelledby="diary-prompt-heading">
          <div className="diary-prompt-copy">
            <h2 id="diary-prompt-heading"><Icon name="sun" size={16}/>Today’s writing prompt</h2>
            <p className="diary-prompt-text">{prompt}</p>
            <div className="diary-prompt-actions"><button className="button primary diary-write" disabled={!ready} onClick={() => openEditor({ prompt })}><Icon name="pen" size={16}/>Write about it</button>
              <button className="text-button" onClick={() => setPromptIndex(index => index + 1)}><Icon name="restart" size={15}/>Another prompt</button></div>
          </div>
          <PromptArt/>
        </section>
        {/* The calendar filters the entries, so it comes before them: beside them on wide screens, above them on
            tablets, and on its own on phones, where the gratitude and storage cards follow the entries. */}
        {mobile ? calendar : <aside className="diary-side-column" aria-label="Calendar, gratitude and storage">{calendar}{gratitudeCard}{storageCard}</aside>}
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
            <select aria-label="Filter by tag" value="" onChange={event => event.target.value && updateFilters({ tags: [...new Set([...filters.tags, event.target.value])] })}>
              <option value="">{filters.tags.length ? "Add a tag" : "All tags"}</option>
              {[...new Set([...PRESET_TAGS.map(tag => tag.id), ...entries.flatMap(entry => entry.tags)])].filter(tag => !filters.tags.includes(tag))
                .map(tag => <option key={tag} value={tag}>{tagLabel(tag)}</option>)}
            </select>
            {cloud && <select aria-label="Filter by storage" value={filters.location} onChange={event => updateFilters({ location: event.target.value })}>
              <option value="">Everywhere</option><option value="device">On this device</option><option value="cloud">Cloud</option></select>}
            <details className="diary-more-filters"><summary><Icon name="calendar" size={15}/>Dates</summary>
              <label>From<input type="date" value={filters.from} max={filters.to || undefined} onChange={event => updateFilters({ from: event.target.value })}/></label>
              <label>To<input type="date" value={filters.to} min={filters.from || undefined} onChange={event => updateFilters({ to: event.target.value })}/></label>
            </details>
          </div>
          {filters.tags.length > 0 && <ul className="diary-active-tags" aria-label="Tag filters">{filters.tags.map(tag => <li key={tag}>
            <button className="diary-tag" aria-label={`Stop filtering by ${tagLabel(tag)}`} onClick={() => updateFilters({ tags: filters.tags.filter(item => item !== tag) })}>
              {tagLabel(tag)}<Icon name="close" size={13}/></button></li>)}</ul>}
          {hasFilters && <div className="diary-filter-summary"><p role="status">{visibleEntries.length} {visibleEntries.length === 1 ? "entry" : "entries"}{filters.day ? ` · ${formatLocalDay(filters.day)}` : ""}</p>
            {filters.day && ready && <button className="text-button" onClick={() => openEditor()}>Write for this day</button>}
            <button className="text-button" onClick={() => setFilters({ ...emptyFilters, gratitude: filters.gratitude })}>Reset filters</button>
          </div>}
          {visibleEntries.length > 0 ? <div className="diary-entry-list">{visibleEntries.map(entry => <EntryCard key={`${entry.location}:${entry.id}`} entry={entry}
            draft={pending.get(`${entry.location}:${entry.id}`)} showPreview={preferences?.diaryPreviews !== false} onOpen={() => openEntry(entry)}/>)}</div>
            : ready && <EmptyEntries filters={filters} hasEntries={entries.length > 0} onWrite={filters.gratitude ? writeGratitude : () => openEditor()}
              onClear={() => setFilters({ ...emptyFilters, gratitude: filters.gratitude })}/>}
          {feedback && <p className="diary-feedback" role="status">{feedback}</p>}
        </section>
        {mobile && <aside className="diary-side-column" aria-label="Gratitude and storage">{gratitudeCard}{storageCard}</aside>}
      </div>
    </div>
    {editor && <DiaryEditor key={editor.restored?.id ?? editor.entry?.id ?? "new"} accountId={accountId} entry={editor.entry} restored={editor.restored}
      day={editor.day} gratitude={editor.gratitude} prompt={editor.prompt} initial={editor.initial} locations={locations} defaultLocation={preferences?.diaryNewEntries}
      keepDrafts={keepDrafts} autosave={preferences?.diaryAutosave === true} onSave={save} onRemove={remove} onClose={closeEditor}
      onDiscuss={source => { discussFrom.current = document.activeElement; setDiscuss(source); }}
      onKeep={source => { discussFrom.current = document.activeElement; setKeeping(source); }} onNavigate={navigate}/>}
    {keeping && <KeepKeepsake accountId={accountId} title="Keep in Memory Lane" origin="diary" text={keeping.whole} selected={keeping.selected}
      day={keeping.day} heading={keeping.title} excerpt onOpen={onKept} onClose={() => setKeeping(null)}/>}
    {discuss && <DiaryDiscuss accountId={accountId} source={discuss} rows={rows} loading={loading} error={error} language={language}
      onRetry={onRetry} onClose={() => setDiscuss(null)}/>}
  </main>;
}
