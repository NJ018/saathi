import { useState } from "react";
import { filterMemories, groupMemoriesByMonth, memoryCategories, otherMemoryCategory, scrapbookPreviews } from "../../lib/memoryLane";
import useSavedMemories from "../../lib/useSavedMemories";
import { forgetMemory, setMemorySharing } from "../../api/client";
import { Icon, Portrait } from "../Ui";
import { MemoryConfirmation, MemoryEditPreview, MemoryPrivacy, ScrapbookPreview } from "./MemoryDialogs";

const emptyFilters = { companion: "", category: "", query: "" };
const dateOptions = { day: "numeric", month: "short", year: "numeric" };

function MemoryCard({ memory, busy, onEdit, onDelete, onShare }) {
  const category = Object.hasOwn(memoryCategories, memory.kind) ? memoryCategories[memory.kind] : otherMemoryCategory;
  return <article className="memory-card" data-tone={category.tone}>
    <header className="memory-card-heading">
      <span className="memory-card-category"><Icon name={category.icon} size={16}/>{category.cardLabel}</span>
      {memory.savedAt && <time dateTime={memory.savedAt.toISOString()}>Saved {memory.savedAt.toLocaleDateString(undefined, dateOptions)}</time>}
    </header>
    <blockquote>{memory.quote}</blockquote>
    <footer className="memory-card-footer">
      <div className="memory-owner"><Portrait image={memory.companion.image}/><span><strong>{memory.companion.name}</strong>
        <small><Icon name={memory.shared ? "people" : "lock"} size={13}/>{memory.shared ? "Shared with companions" : "Private to this companion"}</small></span></div>
      <div className="memory-card-actions" aria-label={`Controls for ${memory.quote}`} role="group">
        <button className="text-button" disabled={busy} onClick={onShare}>{memory.shared ? "Make private" : "Share"}</button>
        <button className="text-button memory-edit" disabled={busy} onClick={onEdit}>Edit <small>Preview</small></button>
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

function MemoryAside({ enabled, onPreview, onEdit }) {
  return <aside className="memory-aside" aria-label="Memory settings and previews">
    <section className="memory-side-card memory-permissions" aria-labelledby="memory-permissions-title">
      <header><span className="memory-side-icon"><Icon name="lock" size={19}/></span><h2 id="memory-permissions-title">Memory privacy</h2></header>
      <p>Saved details start private to the companion that saved them. You can share or delete each detail here.</p>
      <span className="memory-save-status" data-enabled={enabled}>Saving and reuse {enabled ? "on" : "off"}</span>
    </section>
    <section className="memory-side-card memory-preview-list" aria-labelledby="memory-preview-title">
      <h2 id="memory-preview-title">Scrapbook previews</h2>
      <ul>{Object.entries(scrapbookPreviews).map(([key, preview]) => <li key={key}>
        <button className="memory-preview-button" data-tone={preview.tone} onClick={() => onPreview(key)}>
          <span className="memory-side-icon"><Icon name={preview.icon} size={20}/></span>
          <span><strong>{preview.title}</strong><small>{preview.summary}</small></span><Icon name="chevron" size={16}/>
        </button>
      </li>)}</ul>
      <button className="text-button memory-edit-sample" onClick={onEdit}>Try editing a detail <Icon name="arrow" size={15}/></button>
    </section>
  </aside>;
}

export default function MemoryLane({ accountId, companions, loading, error, onRetry, preferences, onPreferences, navigate }) {
  const saved = useSavedMemories(accountId, companions);
  const [filters, setFilters] = useState(emptyFilters);
  const [dialog, setDialog] = useState(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [actionError, setActionError] = useState("");
  const filtered = filterMemories(saved.memories, filters);
  const timeline = groupMemoriesByMonth(filtered);
  const hasFilters = Boolean(filters.query.trim() || filters.companion || filters.category);
  const pending = loading || saved.pending;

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
        setNotice("Saved detail deleted.");
      } else {
        const { shared } = await setMemorySharing(accountId, scope, memory.id, action === "share");
        saved.update(scope, entries => entries.map(entry => entry.id === memory.id ? { ...entry, shared } : entry));
        setNotice(shared ? "Detail shared with companions." : `Detail is private to ${memory.companion.name}.`);
      }
      setDialog(null);
    } catch (issue) {
      setActionError(issue.message);
    } finally {
      setBusy(false);
    }
  }

  return <main className="screen-page memory-lane" tabIndex={-1}>
    <div className="memory-content">
      <header className="memory-hero">
        <div><h1>Memory Lane</h1><p>A scrapbook of little things you’ve let Saathi keep.</p>
          <button className="button soft" onClick={() => openDialog({ type: "privacy" })}><Icon name="lock" size={16}/>Privacy settings</button></div>
        <div className="memory-hero-art" aria-hidden="true"><span/><span><Icon name="leaf" size={63}/></span><span><Icon name="bookmark" size={23}/></span></div>
      </header>
      <div className="memory-layout">
        <section className="memory-timeline" aria-labelledby="memory-timeline-title">
          <header className="memory-timeline-heading"><h2 id="memory-timeline-title">Saved details</h2>
            {hasFilters && <button className="text-button" onClick={() => setFilters(emptyFilters)}>Reset filters</button>}</header>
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
            <h3>{hasFilters ? "No matching details" : "Your scrapbook is waiting"}</h3>
            <p>{hasFilters ? "Try another search or clear the filters."
              : "When you let Saathi keep a preference, goal or event from a chat, it will appear here."}</p>
          </div>}
          {timeline.map(group => <section className="memory-month" key={group.key} aria-label={group.label}>
            <h3>{group.label}</h3>
            {group.memories.map(memory => <MemoryCard key={`${memory.companion.key}:${memory.id}`} memory={memory} busy={busy}
              onEdit={() => openDialog({ type: "edit", memory })} onDelete={() => openDialog({ type: "delete", memory })}
              onShare={() => memory.shared ? updateMemory(memory, "private") : openDialog({ type: "share", memory })}/>)}
          </section>)}
        </section>
        <MemoryAside enabled={preferences.saveDetails}
          onPreview={preview => openDialog({ type: "scrapbook", preview })} onEdit={() => openDialog({ type: "edit" })}/>
      </div>
    </div>
    {dialog?.type === "privacy" && <MemoryPrivacy preferences={preferences} onPreferences={onPreferences} navigate={navigate} onClose={() => setDialog(null)}/>}
    {dialog?.type === "scrapbook" && <ScrapbookPreview type={dialog.preview} companion={companions.find(companion => companion.key === "aarav")} onClose={() => setDialog(null)}/>}
    {dialog?.type === "edit" && <MemoryEditPreview memory={dialog.memory} onClose={() => setDialog(null)}/>}
    {(dialog?.type === "share" || dialog?.type === "delete") && <MemoryConfirmation memory={dialog.memory} type={dialog.type}
      error={actionError} busy={busy} onClose={() => setDialog(null)} onConfirm={() => updateMemory(dialog.memory, dialog.type)}/>}
  </main>;
}
