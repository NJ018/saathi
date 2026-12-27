import { Fragment, useEffect, useId, useRef, useState } from "react";
import { formatLocalDay } from "../../lib/dates";
import { detailExpiry, detailOrigin, filterMemories, groupMemoriesByMonth, memoryCategories, otherMemoryCategory } from "../../lib/memoryLane";
import { daysLeftLabel, daysUntil, label, labelLanguage, sections } from "../../lib/scrapbook/records";
import useScrapbook, { useToday } from "../../lib/scrapbook/useScrapbook";
import useSavedMemories from "../../lib/useSavedMemories";
import { useMemoryChannel, useMemorySummary } from "../../lib/useMemorySync";
import { forgetMemory, setMemorySharing } from "../../api/client";
import Dialog from "../Dialog";
import { Icon, Portrait } from "../Ui";
import { MemoryConfirmation, MemoryPrivacy } from "./MemoryDialogs";
import { DetailForm, ExportDetails, HiddenDetails, KeepForm, PauseSwitch } from "./SavedDetailForms";
import Scrapbook, { icons, Leaf, QuoteMark, Ribbon, TearOff } from "./Scrapbook";
import { prefersReducedMotion } from "../../lib/motion";

const emptyFilters = { companion: "", category: "", query: "" };
const dateOptions = { day: "numeric", month: "short", year: "numeric" };
// The side column appears from this width of page content: about a 1,366 px screen with the navigation open
// (docs/MEMORY_LANE.md#look-and-layout). Below it, its parts sit in the sections they belong to.
const SIDE_COLUMN = 1000;

function useWide(min) {
  const ref = useRef(null);
  const [wide, setWide] = useState(false);
  useEffect(() => {
    if (!ref.current || typeof ResizeObserver !== "function") return undefined;
    const observer = new ResizeObserver(([entry]) => setWide(entry.contentRect.width >= min));
    observer.observe(ref.current);
    return () => observer.disconnect();
  }, [min]);
  return [ref, wide];
}

// Scrolls to a heading or card and moves focus there, without smooth scrolling if the device or Settings asks for less motion.
function reveal(node, block = "start") {
  if (!node) return;
  const still = prefersReducedMotion();
  node.scrollIntoView?.({ block, behavior: still ? "auto" : "smooth" });
  if (!node.hasAttribute("tabindex")) node.setAttribute("tabindex", "-1");
  node.focus({ preventScroll: true });
}
const revealId = id => reveal(document.getElementById(id));
const revealRecord = id => reveal([...document.querySelectorAll("[data-record]")].find(node => node.dataset.record === id), "center");

function MemoryCard({ memory, busy, onEdit, onKeep, onDelete, onShare }) {
  const category = Object.hasOwn(memoryCategories, memory.kind) ? memoryCategories[memory.kind] : otherMemoryCategory;
  return <article className="memory-card memory-index" data-tone={category.tone}>
    <header className="memory-card-heading">
      <span className="memory-card-category"><Icon name={category.icon} size={16}/>{category.cardLabel}</span>
      {memory.savedAt && <time dateTime={memory.savedAt.toISOString()}>Saved {memory.savedAt.toLocaleDateString(undefined, dateOptions)}</time>}
    </header>
    <blockquote>{memory.quote}</blockquote>
    <p className="memory-card-facts"><span>{detailOrigin(memory, memory.companion.name)}</span>{memory.expiresAt && <span>{detailExpiry(memory)}</span>}</p>
    <footer className="memory-card-footer">
      <div className="memory-owner"><Portrait image={memory.companion.image}/><span><strong>{memory.companion.name}</strong>
        <small><Icon name={memory.shared ? "people" : "lock"} size={13}/>{memory.shared ? "Shared with companions" : "Private to this companion"}</small></span></div>
      <div className="memory-card-actions" aria-label={`Controls for ${memory.quote}`} role="group">
        <button className="text-button" disabled={busy} onClick={onShare}>{memory.shared ? "Make private" : "Share"}</button>
        <button className="text-button memory-edit" disabled={busy} onClick={onEdit}>Edit</button>
        <button className="text-button" disabled={busy} onClick={onKeep}>{memory.kept ? "Keep for longer" : "Keep"}</button>
        <button className="text-button memory-delete" disabled={busy} onClick={onDelete}>Delete</button>
      </div>
    </footer>
  </article>;
}

function MemoryFilters({ filters, companions, hasOther, setFilters }) {
  function change(key, value) { setFilters(previous => ({ ...previous, [key]: value })); }
  return <div className="memory-filters" aria-label="Search and filter saved details" role="group">
    <div className="search-field"><Icon name="search" size={18}/><input type="search" aria-label="Search memories" placeholder="Find a saved detail…"
      value={filters.query} onChange={event => change("query", event.target.value)}/>
      {filters.query && <button className="clear-chat-search" aria-label="Clear search" onClick={() => change("query", "")}><Icon name="close" size={16}/></button>}
    </div>
    <select aria-label="Filter by companion" value={filters.companion} onChange={event => change("companion", event.target.value)}>
      <option value="">All companions</option>
      {companions.map(companion => <option key={companion.key} value={companion.key}>{companion.name}</option>)}
    </select>
    <select aria-label="Filter by category" value={filters.category} onChange={event => change("category", event.target.value)}>
      <option value="">All categories</option>
      {Object.entries(memoryCategories).map(([kind, category]) => <option key={kind} value={kind}>{category.label}</option>)}
      {(hasOther || filters.category === "other") && <option value="other">{otherMemoryCategory.label}</option>}
    </select>
  </div>;
}

function savingStatus(enabled, paused) {
  if (paused) return "Paused on all devices";
  return `Saving and reuse ${enabled ? "on" : "off"}`;
}

const addTypes = [["event", "A date you want to remember"], ["goal", "Something you’re working towards"],
  ["achievement", "Something you’re proud of"], ["keepsake", "Words or a memory, in your own words"]];

// "Add to your scrapbook": a disclosure, not a menu, so each choice is an ordinary button.
function AddMenu({ disabled, onChoose }) {
  const [open, setOpen] = useState(false);
  const box = useRef(null);
  const listId = useId();
  useEffect(() => {
    if (!open) return undefined;
    const away = event => { if (!box.current?.contains(event.target)) setOpen(false); };
    const escape = event => {
      if (event.key !== "Escape") return;
      setOpen(false);
      box.current?.querySelector("button")?.focus();
    };
    document.addEventListener("pointerdown", away);
    document.addEventListener("keydown", escape);
    return () => {
      document.removeEventListener("pointerdown", away);
      document.removeEventListener("keydown", escape);
    };
  }, [open]);
  return <div className="memory-add" ref={box}>
    <button type="button" className="button soft" disabled={disabled} aria-expanded={open} aria-controls={listId} onClick={() => setOpen(!open)}>
      <Icon name="plus" size={15}/>Add to your scrapbook</button>
    {open && <ul id={listId} className="memory-add-list">{addTypes.map(([type, hint]) => <li key={type}>
      <button type="button" onClick={() => { setOpen(false); onChoose(type); }}><Icon name={icons[type]} size={17}/>
        <span><strong>New {label(type, "english").toLowerCase()}</strong><small>{hint}</small></span></button></li>)}</ul>}
  </div>;
}

// Paper, a pressed leaf and a bookmark by day; faint stars over the lamp-lit page in the evening.
function HeroArt() {
  return <>
    <div className="memory-hero-art" aria-hidden="true"><span/><span><Icon name="leaf" size={63}/></span><span><Icon name="bookmark" size={23}/></span></div>
    <svg className="memory-stars" viewBox="0 0 260 90" aria-hidden="true" focusable="false">
      {[[18, 22, 1.4], [64, 8, 1], [112, 30, 1.6], [168, 12, 1.1], [214, 36, 1.3], [246, 10, .9], [90, 64, .9], [196, 74, 1]].map(([cx, cy, r]) =>
        <circle key={`${cx}-${cy}`} cx={cx} cy={cy} r={r}/>)}
      <path d="M140 46l2 5 5 2-5 2-2 5-2-5-5-2 5-2Z"/>
    </svg>
  </>;
}

const shortDay = day => formatLocalDay(day, dateOptions);
const shortDate = value => value.toLocaleDateString(undefined, dateOptions);
const plural = (count, one, many = `${one}s`) => `${count} ${count === 1 ? one : many}`;
const activeGoal = goal => !["completed", "archived"].includes(goal.status);

// At a glance: how much of each kind is kept and when, as links to the sections. It repeats no saved text.
function Overview({ saved, savedState, book, unreadable, today, language }) {
  const latest = saved.reduce((best, memory) => memory.savedAt && (!best || memory.savedAt > best) ? memory.savedAt : best, null);
  const tiles = [{
    id: "memory-timeline-title", kind: "detail", tone: "lilac", icon: "book", title: "Saved details",
    value: savedState === "error" ? "Couldn’t load" : savedState === "loading" && !saved.length ? "Loading…" : saved.length ? `${saved.length} saved` : "None yet",
    line: savedState === "failed" ? "Some companions couldn’t load" : latest ? `Saved ${shortDate(latest)}` : "Short facts companions may use",
  }];
  if (unreadable) tiles.push({ id: "scrapbook-unreadable", kind: "keepsake", tone: "rose", icon: "bookmark", title: "Your scrapbook",
    value: "Can’t be read here", line: "Nothing has been changed" });
  else if (book) {
    const [moment] = book.moments;
    const [next] = book.events.coming;
    const [achievement] = book.achievements;
    const keepsakeDay = book.keepsakes.find(item => item.day)?.day;
    const goals = book.goals.filter(activeGoal).length;
    tiles.push(
      { id: "scrapbook-moments", kind: "moment", tone: "lilac", icon: icons.moment, title: label("moments", language), mark: <QuoteMark/>,
        value: book.moments.length ? `${book.moments.length} kept` : "None yet",
        line: moment?.messageDate ? `On ${shortDate(new Date(moment.messageDate))}` : "Kept from your saved chats" },
      { id: "scrapbook-events", kind: "event", tone: "peach", icon: icons.event, title: label("events", language), mark: next && <TearOff day={next.date}/>,
        value: book.events.coming.length ? `${book.events.coming.length} coming up` : "Nothing coming up",
        line: next ? [`On ${shortDay(next.date)}`, daysLeftLabel(daysUntil(next.date, today))] : "Dates you choose to remember" },
      { id: "scrapbook-goals", kind: "achievement", tone: "gold", icon: icons.achievement, title: label("goals_and_achievements", language), mark: <Ribbon/>,
        value: goals || book.achievements.length ? `${plural(goals, "goal")} · ${plural(book.achievements.length, "achievement")}` : "None yet",
        line: achievement ? `Completed ${shortDay(achievement.date)}` : "No streaks, no scores" },
      { id: "scrapbook-keepsakes", kind: "keepsake", tone: "rose", icon: icons.keepsake, title: label("keepsakes", language), mark: <Leaf/>,
        value: book.keepsakes.length ? `${book.keepsakes.length} kept` : "None yet",
        line: keepsakeDay ? `On ${shortDay(keepsakeDay)}` : "The little things worth keeping" },
    );
  }
  return <section className="memory-overview" aria-labelledby="memory-overview-title">
    <h2 id="memory-overview-title">Overview</h2>
    <nav aria-label="Memory Lane sections"><ul className="memory-tiles">{tiles.map(tile => <li key={tile.id}>
      <a className="memory-tile" href={`#${tile.id}`} data-kind={tile.kind} data-tone={tile.tone} onClick={event => { event.preventDefault(); revealId(tile.id); }}>
        <span className="memory-tile-kind"><Icon name={tile.icon} size={15}/><span lang={tile.kind === "detail" ? undefined : labelLanguage(language)}>{tile.title}</span></span>
        <strong>{tile.value}</strong>
        <small>{Array.isArray(tile.line) ? tile.line.map((part, index) => <Fragment key={part}>{index > 0 && " · "}<span className="memory-tile-part">{part}</span></Fragment>) : tile.line}</small>{tile.mark && <span className="memory-tile-mark" aria-hidden="true">{tile.mark}</span>}
      </a></li>)}</ul></nav>
  </section>;
}

function Permissions({ accountId, summary, onSummary, announce, level: Heading }) {
  return <section className="memory-side-card memory-permissions" aria-labelledby="memory-permissions-title">
    <header><span className="memory-side-icon"><Icon name="lock" size={19}/></span><Heading id="memory-permissions-title">Memory permissions</Heading></header>
    <p>Saved details start private to the companion that saved them. You can share, keep or delete each one, or pause them all.</p>
    {summary && <PauseSwitch accountId={accountId} summary={summary} onSummary={onSummary} announce={announce}/>}
    <ExportDetails accountId={accountId}/>
  </section>;
}

function Storage({ unreadable }) {
  return <section className="memory-side-card memory-storage" aria-labelledby="memory-storage-title">
    <h2 id="memory-storage-title">Two kinds of memory</h2>
    <p className="scrapbook-note"><strong>Saved details</strong> are short facts your companions may use in later chats. They’re kept by JoySide AI’s server.</p>
    <p className="scrapbook-note"><strong>Your scrapbook</strong> holds moments, events, goals, achievements and keepsakes on this device. Companions never see it.</p>
    {!unreadable && <a className="text-button memory-storage-link" href="#scrapbook-backup-title"
      onClick={event => { event.preventDefault(); revealId("scrapbook-backup-title"); }}>Back up your scrapbook</a>}
  </section>;
}

// Only in the side column: the sections below list these in full.
function NextEvents({ events, today }) {
  return <section className="memory-side-card memory-next" aria-labelledby="memory-next-title">
    <h2 id="memory-next-title">Next events</h2>
    {events.length ? <ul className="memory-side-list">{events.slice(0, 3).map(event => <li key={event.id}>
      <button type="button" className="memory-side-item" onClick={() => revealRecord(event.id)}><TearOff day={event.date}/>
        <span><strong>{event.title}</strong><small>{daysLeftLabel(daysUntil(event.date, today))}{event.time ? ` · ${event.time}` : ""}</small></span></button></li>)}</ul>
      : <p className="scrapbook-note">Nothing coming up. Events you add will wait here.</p>}
    {events.length > 3 && <a className="text-button" href="#scrapbook-events" onClick={event => { event.preventDefault(); revealId("scrapbook-events"); }}>
      See all {events.length} coming up</a>}
  </section>;
}

function Goals({ goals, language }) {
  return <section className="memory-side-card memory-goals" aria-labelledby="memory-goals-title">
    <h2 id="memory-goals-title" lang={labelLanguage(language)}>{label("goals", language)}</h2>
    {goals.length ? <ul className="memory-side-list">{goals.slice(0, 4).map(goal => <li key={goal.id}>
      <button type="button" className="memory-side-item" onClick={() => revealRecord(goal.id)}><span className="memory-side-flag"><Icon name="flag" size={16}/></span>
        <span><strong>{goal.title}</strong><small lang={labelLanguage(language)}>{label(goal.status, language)}</small></span></button></li>)}</ul>
      : <p className="scrapbook-note">No goals in progress.</p>}
    {goals.length > 4 && <a className="text-button" href="#scrapbook-goals" onClick={event => { event.preventDefault(); revealId("scrapbook-goals"); }}>
      See all {goals.length} goals</a>}
  </section>;
}

export default function MemoryLane({ accountId, companions, language, loading, error, onRetry, preferences, onPreferences, navigate,
  chatOf, onOpenChat, focusItem }) {
  const saved = useSavedMemories(accountId, companions);
  const scrapbook = useScrapbook(accountId);
  const today = useToday();
  const [content, wide] = useWide(SIDE_COLUMN);
  const { summary, reload: reloadSummary, setSummary } = useMemorySummary(accountId);
  // Settings or another tab changed saved details: load the companion's list again.
  const announce = useMemoryChannel(accountId, change => {
    if (change.type !== "settings") saved.reload(change.persona);
    reloadSummary();
  });
  const [draft, setDraft] = useState(null);
  const [filters, setFilters] = useState(emptyFilters);
  const [dialog, setDialog] = useState(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [actionError, setActionError] = useState("");
  const filtered = filterMemories(saved.memories, filters);
  const timeline = groupMemoriesByMonth(filtered);
  const hasFilters = Boolean(filters.query.trim() || filters.companion || filters.category);
  const pending = loading || saved.pending;
  const book = scrapbook.status === "ready" ? sections(scrapbook.records, today) : null;
  const unreadable = scrapbook.status !== "ready";
  const savedState = error ? "error" : pending ? "loading" : saved.failed.length ? "failed" : "ready";
  const paused = summary?.paused;
  const permissions = level => <Permissions accountId={accountId} summary={summary} onSummary={setSummary} announce={announce} level={level}/>;

  function openDialog(value) {
    setNotice("");
    setActionError("");
    setDialog(value);
  }

  async function updateMemory(memory, action) {
    if (busy) return;
    setBusy(true);
    setNotice("");
    setActionError("");
    const scope = memory.companion.key;
    try {
      if (action === "delete") {
        await forgetMemory(accountId, scope, memory.id);
        saved.update(scope, entries => entries.filter(entry => entry.id !== memory.id));
        announce("deleted", scope);
        setNotice("Saved detail deleted.");
      } else {
        const { shared, version } = await setMemorySharing(accountId, scope, memory.id, action === "share");
        saved.update(scope, entries => entries.map(entry => entry.id === memory.id ? { ...entry, shared, version: version ?? entry.version } : entry));
        announce("shared", scope);
        setNotice(shared ? "Detail shared with companions." : `Detail is private to ${memory.companion.name}.`);
      }
      setDialog(null);
    } catch (issue) {
      setActionError(issue.message);
      if (issue.status === 404) saved.reload(scope);
    } finally {
      setBusy(false);
    }
  }

  function stored(detail, owner, message) {
    const { companion, ...previous } = dialog.memory ?? {};
    saved.update(owner.key, entries => entries.some(entry => entry.id === detail.id)
      ? entries.map(entry => entry.id === detail.id ? { ...previous, ...detail } : entry) : [detail, ...entries]);
    announce("changed", owner.key);
    setDialog(null);
    setNotice(message);
  }

  function gone(memory) {
    saved.update(memory.companion.key, entries => entries.filter(entry => entry.id !== memory.id));
  }

  return <main className="screen-page memory-lane" tabIndex={-1}>
    <div className="memory-content" ref={content}>
      <header className="memory-hero">
        <div className="memory-hero-copy"><h1>Memory Lane</h1><p>A scrapbook of little things you’ve let JoySide AI keep.</p>
          <div className="memory-status-row">
            <p className="memory-status" data-state={paused ? "paused" : preferences.saveDetails ? "on" : "off"}>
              <Icon name={paused ? "pause" : preferences.saveDetails ? "check" : "lock"} size={14}/><strong>Saved details</strong>
              <span>{savingStatus(preferences.saveDetails, paused)}</span></p>
            <button className="text-button memory-privacy-button" onClick={() => openDialog({ type: "privacy" })}><Icon name="lock" size={15}/>Privacy settings</button>
          </div>
          <div className="memory-hero-actions">
            <button className="button primary" disabled={!companions.length} onClick={() => openDialog({ type: "create" })}><Icon name="plus" size={15}/>Remember a detail</button>
            <AddMenu disabled={unreadable} onChoose={type => setDraft({ type, fields: {} })}/>
          </div></div>
        <HeroArt/>
      </header>
      <div className="memory-layout" data-wide={wide || undefined}>
        <div className="memory-main">
        <Overview saved={saved.memories} savedState={savedState} book={book} unreadable={unreadable} today={today} language={language}/>
        <section className="memory-timeline" aria-labelledby="memory-timeline-title">
          <header className="memory-timeline-heading"><div><h2 id="memory-timeline-title" tabIndex={-1}>Saved details</h2>
            <p>Short facts your companions may use in later chats, kept by JoySide AI’s server.</p></div>
            <div className="memory-heading-actions">
              {hasFilters && <button className="text-button" onClick={() => setFilters(emptyFilters)}>Reset filters</button>}
              <button className="button soft" disabled={!companions.length} onClick={() => openDialog({ type: "create" })}><Icon name="plus" size={15}/>Remember a detail</button>
            </div></header>
          <HiddenDetails accountId={accountId} summary={summary} onSummary={setSummary} announce={announce}/>
          <MemoryFilters filters={filters} setFilters={setFilters} companions={companions}
            hasOther={saved.memories.some(memory => !Object.hasOwn(memoryCategories, memory.kind))}/>
          {notice && <p className="memory-feedback" role="status">{notice}</p>}
          {actionError && !dialog && <p className="memory-load-error" role="alert">{actionError}</p>}
          {error && <p className="memory-load-error" role="alert">{error} <button className="text-button" onClick={onRetry}>Try again</button></p>}
          {saved.failed.length > 0 && <p className="memory-load-error" role="alert">
            Couldn’t load saved details for {saved.failed.map(companion => companion.name).join(", ")}.
            <button className="text-button" onClick={saved.retry}>Retry failed companions</button>
          </p>}
          {pending && <p className="memory-feedback" role="status">Loading saved details…</p>}
          {!timeline.length && !pending && !error && !saved.failed.length && <div className="memory-empty">
            <span className="memory-empty-icon"><Icon name={hasFilters ? "search" : "book"} size={30}/></span>
            <h3>{hasFilters ? "No matching details" : "No saved details yet"}</h3>
            <p>{hasFilters ? "Try another search or clear the filters."
              : "When you let JoySide AI keep a preference, goal or event from a chat, it will appear here."}</p>
          </div>}
          {timeline.map(group => <section className="memory-month" key={group.key} aria-label={group.label}>
            <h3>{group.label}</h3>
            <div className="memory-month-cards">{group.memories.map(memory => <MemoryCard key={`${memory.companion.key}:${memory.id}`} memory={memory} busy={busy}
              onEdit={() => openDialog({ type: "edit", memory })} onKeep={() => openDialog({ type: "keep", memory })}
              onDelete={() => openDialog({ type: "delete", memory })}
              onShare={() => memory.shared ? updateMemory(memory, "private") : openDialog({ type: "share", memory })}/>)}</div>
          </section>)}
          {!wide && permissions("h3")}
        </section>
        <Scrapbook accountId={accountId} scrapbook={scrapbook} today={today} companions={companions} language={language} draft={draft}
          onDraftUsed={() => setDraft(null)} chatOf={chatOf} onOpenChat={onOpenChat} focusItem={focusItem}/>
        {!wide && <Storage unreadable={unreadable}/>}
        </div>
        {wide && <aside className="memory-aside" aria-label="Coming up, goals and privacy">
          {book && <NextEvents events={book.events.coming} today={today}/>}
          {book && <Goals goals={book.goals.filter(activeGoal)} language={language}/>}
          {permissions("h2")}
          <Storage unreadable={unreadable}/>
        </aside>}
      </div>
    </div>
    {dialog?.type === "privacy" && <MemoryPrivacy preferences={preferences} onPreferences={onPreferences} navigate={navigate} onClose={() => setDialog(null)}/>}
    {(dialog?.type === "create" || dialog?.type === "edit") && <Dialog title={dialog.type === "edit" ? "Edit saved detail" : "Remember a detail"}
      className="memory-dialog" onClose={() => setDialog(null)}>
      <DetailForm accountId={accountId} companions={companions} detail={dialog.memory} companion={dialog.memory?.companion}
        deviceOn={preferences.saveDetails} paused={summary?.paused} onGone={() => gone(dialog.memory)} onCancel={() => setDialog(null)}
        onScrapbook={text => { setDialog(null); setDraft({ type: "keepsake", fields: { text } }); }}
        onSaved={(detail, owner) => stored(detail, owner, dialog.type === "edit" ? "Saved detail updated." : `Saved for ${owner.name}.`)}/>
    </Dialog>}
    {dialog?.type === "keep" && <Dialog title={dialog.memory.kept ? "Keep for longer" : "Keep this detail"} className="memory-dialog" onClose={() => setDialog(null)}>
      <KeepForm accountId={accountId} detail={dialog.memory} companion={dialog.memory.companion} onGone={() => gone(dialog.memory)} onCancel={() => setDialog(null)}
        onSaved={(detail, owner) => stored(detail, owner, `${detailExpiry(detail)}.`)}/>
    </Dialog>}
    {(dialog?.type === "share" || dialog?.type === "delete") && <MemoryConfirmation memory={dialog.memory} type={dialog.type}
      error={actionError} busy={busy} onClose={() => setDialog(null)} onConfirm={() => updateMemory(dialog.memory, dialog.type)}/>}
  </main>;
}
