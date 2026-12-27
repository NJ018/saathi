import { useId, useState } from "react";
import { createMemory, exportMemories, forgetMemory, setMemoryPause, updateMemory } from "../../api/client";
import { localDay } from "../../lib/dates";
import { download } from "../../lib/journal/backup";
import { DETAIL_LENGTH, detailExpiry, detailProblem, keepChoices, keptUntil, memoryCategories, otherMemoryCategory,
  readDetail } from "../../lib/memoryLane";

// Saved-detail forms shared by Memory Lane (in dialogs) and Settings' Manage memory (in place). Every change is
// made against the version the user saw; nothing here calls a model.

function conflictNote(current) {
  return `This detail was changed somewhere else. It now reads “${current.quote}”.`;
}

function StatusNote({ deviceOn, paused }) {
  if (paused) return <p className="detail-note">Saved details are paused on all devices, so companions won’t use this until you resume them.</p>;
  if (!deviceOn) return <p className="detail-note">Saved details are off on this device, so companions won’t use this here until you turn them on.</p>;
  return null;
}

// Writes a new detail, or rewords one (`detail` with its `companion`). Over-long or refused text can go to the
// scrapbook instead, when `onScrapbook` is given.
export function DetailForm({ accountId, companions = [], detail, companion, deviceOn, paused, onSaved, onGone, onCancel, onScrapbook }) {
  const editing = Boolean(detail);
  const [base, setBase] = useState(detail);
  const [persona, setPersona] = useState(companion?.key ?? companions[0]?.key ?? "");
  const [kind, setKind] = useState(detail?.kind ?? "preference");
  const [quote, setQuote] = useState(detail?.quote ?? "");
  const [shared, setShared] = useState(false);
  const [keepDays, setKeepDays] = useState(365);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [note, setNote] = useState("");
  const [tried, setTried] = useState(false);
  const ids = { shared: useId(), keep: useId(), hint: useId() };
  const who = editing ? companion : companions.find(item => item.key === persona);
  const text = quote.trim();
  const problem = detailProblem(quote);
  const unchanged = editing && text === base.quote && kind === base.kind;
  const category = memoryCategories[kind] ?? otherMemoryCategory;

  async function save(event) {
    event.preventDefault();
    setTried(true);
    if (busy || problem || unchanged || !who) return;
    setBusy(true);
    setError(null);
    setNote("");
    try {
      const saved = editing
        ? await updateMemory(accountId, companion.key, base.id, { version: base.version,
          ...(text !== base.quote ? { quote: text } : {}), ...(kind !== base.kind ? { kind } : {}) })
        : await createMemory(accountId, { persona, kind, quote: text, shared, keep_days: keepDays });
      onSaved(readDetail(saved), who);
    } catch (issue) {
      if (issue.code === "version_conflict" && issue.current) {
        setBase(readDetail(issue.current));
        setNote(`${conflictNote(issue.current)} Save again to use your wording instead.`);
      } else if (editing && issue.status === 404) {
        setError({ text: "This detail was deleted or has expired, so it can’t be changed." });
        onGone?.(base);
      } else setError({ text: issue.message, reason: issue.reason });
    } finally {
      setBusy(false);
    }
  }

  return <form className="detail-form" onSubmit={save} noValidate>
    {editing && <div className="detail-current"><small>Current wording</small><blockquote>{base.quote}</blockquote></div>}
    {!editing && <label className="setting-field">Companion<select value={persona} disabled={busy} onChange={event => setPersona(event.target.value)}>
      {companions.map(item => <option key={item.key} value={item.key}>{item.name}</option>)}</select></label>}
    <label className="setting-field">Category<select value={kind} disabled={busy} onChange={event => setKind(event.target.value)}>
      {Object.entries(memoryCategories).map(([key, item]) => <option key={key} value={key}>{item.label}</option>)}
      {!Object.hasOwn(memoryCategories, kind) && <option value={kind}>{otherMemoryCategory.label}</option>}
    </select></label>
    <label className="memory-edit-input">{editing ? "New wording" : "Detail"}
      <textarea value={quote} rows={3} maxLength={DETAIL_LENGTH.max} disabled={busy} aria-describedby={ids.hint}
        aria-invalid={tried && Boolean(problem)} onChange={event => { setQuote(event.target.value); setError(null); }}/></label>
    <p className="detail-hint" id={ids.hint}>{[...text].length} of {DETAIL_LENGTH.max} characters. One short line, in any language.
      {kind === "style" && " For example: “I prefer short answers” or “Hinglish is fine”."}</p>
    {tried && problem && <p className="memory-dialog-error" role="alert">{problem}</p>}
    {!editing && <>
      <fieldset className="detail-choice"><legend>Who may use it</legend>
        <label><input type="radio" name={ids.shared} checked={!shared} disabled={busy} onChange={() => setShared(false)}/>Only {who?.name ?? "this companion"}</label>
        <label><input type="radio" name={ids.shared} checked={shared} disabled={busy} onChange={() => setShared(true)}/>Shared with your companions</label>
      </fieldset>
      <label className="setting-field">Keep it for<select value={keepDays} disabled={busy} onChange={event => setKeepDays(Number(event.target.value))}>
        {keepChoices.map(choice => <option key={choice.days} value={choice.days}>{choice.label}</option>)}</select></label>
      <div className="detail-review"><small>What will be saved</small>
        <blockquote>{text || "Nothing yet"}</blockquote>
        <p>{category.label} · {shared ? "Shared with your companions" : `Only ${who?.name ?? "this companion"}`} · Kept until {keptUntil(keepDays)}</p>
      </div>
    </>}
    {editing && <>
      <p className="detail-note">Earlier messages and conversation checkpoints aren’t changed. {companion.name} may still see the old wording in earlier messages of an ongoing conversation.</p>
      {!base.kept && <p className="detail-note">Editing keeps this detail, so it isn’t removed to make room for new ones. {detailExpiry({ ...base, kept: true })}.</p>}
    </>}
    <StatusNote deviceOn={deviceOn} paused={paused}/>
    {note && <p className="detail-note" role="status">{note}</p>}
    {error && <p className="memory-dialog-error" role="alert">{error.text}
      {error.reason === "not_allowed" && onScrapbook && <button type="button" className="text-button" onClick={() => onScrapbook(text)}>Keep it in your scrapbook instead</button>}</p>}
    {busy && <p role="status">Saving…</p>}
    <div className="memory-dialog-actions">
      <button type="button" className="button soft" disabled={busy} onClick={onCancel}>Cancel</button>
      <button className="button primary" disabled={busy || unchanged || !who}>{editing ? "Save changes" : "Save detail"}</button>
    </div>
  </form>;
}

// Keeps a detail saved from a chat, or sets a new date for one already kept. Either way the date runs from today.
export function KeepForm({ accountId, detail, companion, onSaved, onGone, onCancel }) {
  const [base, setBase] = useState(detail);
  const [days, setDays] = useState(365);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const name = useId();
  const sooner = base.expiresAt && Date.now() + days * 86_400_000 < base.expiresAt.getTime();

  async function save(event) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    setNote("");
    try {
      onSaved(readDetail(await updateMemory(accountId, companion.key, base.id, { version: base.version, keep_days: days })), companion);
    } catch (issue) {
      if (issue.code === "version_conflict" && issue.current) {
        setBase(readDetail(issue.current));
        setNote(`${conflictNote(issue.current)} Choose again to keep it.`);
      } else if (issue.status === 404) {
        setError("This detail was deleted or has expired.");
        onGone?.(base);
      } else setError(issue.message);
    } finally {
      setBusy(false);
    }
  }

  return <form className="detail-form" onSubmit={save}>
    <blockquote>{base.quote}</blockquote>
    <p className="detail-note">{detailExpiry(base)}.</p>
    <fieldset className="detail-choice"><legend>Keep it for</legend>
      {keepChoices.map(choice => <label key={choice.days}><input type="radio" name={name} checked={days === choice.days} disabled={busy}
        onChange={() => setDays(choice.days)}/>{choice.label} from today</label>)}
    </fieldset>
    <p className="detail-note">It will be kept until {keptUntil(days)}{sooner ? ", sooner than now" : ""}.
      {!base.kept && " Kept details are never removed to make room for details saved from chats."}</p>
    {note && <p className="detail-note" role="status">{note}</p>}
    {error && <p className="memory-dialog-error" role="alert">{error}</p>}
    <div className="memory-dialog-actions">
      <button type="button" className="button soft" disabled={busy} onClick={onCancel}>Cancel</button>
      <button className="button primary" disabled={busy}>{base.kept ? "Keep for longer" : "Keep this detail"}</button>
    </div>
  </form>;
}

// The account-wide pause. It can only switch saved details off everywhere; resuming turns nothing on.
export function PauseSwitch({ accountId, summary, onSummary, announce }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function change(paused) {
    setBusy(true);
    setError("");
    try {
      const result = await setMemoryPause(accountId, paused);
      onSummary(previous => previous && { ...previous, paused: result?.paused === true });
      announce("settings");
    } catch (issue) {
      setError(issue.message);
    } finally {
      setBusy(false);
    }
  }

  return <div className="memory-pause">
    <label className="preference-toggle"><span><strong>Pause saved details on all devices</strong>
      <small>While paused, no companion uses or saves details, whatever each device is set to. Resuming turns nothing on: each device keeps its own setting.</small></span>
      <input type="checkbox" role="switch" checked={summary.paused} disabled={busy} onChange={event => change(event.target.checked)}/><i aria-hidden="true"/>
    </label>
    {error && <p className="memory-dialog-error" role="alert">{error}</p>}
  </div>;
}

// Details kept for companions this account can't open (a Partner companion without an adult profile). Their
// text is never shown, but they can always be deleted.
export function HiddenDetails({ accountId, summary, onSummary, announce }) {
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const hidden = summary?.companions.filter(item => !item.accessible && item.count > 0) ?? [];
  const total = hidden.reduce((sum, item) => sum + item.count, 0);
  if (!total) return null;

  async function remove() {
    setBusy(true);
    setError("");
    try {
      for (const item of hidden) {
        await forgetMemory(accountId, item.persona);
        onSummary(previous => previous && { ...previous, companions: previous.companions.filter(entry => entry.persona !== item.persona) });
        announce("deleted", item.persona);
      }
      setConfirming(false);
    } catch (issue) {
      setError(issue.message);
    } finally {
      setBusy(false);
    }
  }

  return <div className="memory-hidden" role="note">
    <p>{total} saved {total === 1 ? "detail is" : "details are"} kept for companions you can’t open, such as Partner companions. Their text isn’t shown here.</p>
    {confirming ? <div className="memory-dialog-actions">
      <span>Delete {total === 1 ? "it" : "them"}? This can’t be undone.</span>
      <button type="button" className="button soft" disabled={busy} onClick={() => setConfirming(false)}>Cancel</button>
      <button type="button" className="button memory-danger" disabled={busy} onClick={remove}>Delete {total === 1 ? "it" : `all ${total}`}</button>
    </div> : <button type="button" className="text-button memory-delete" onClick={() => setConfirming(true)}>Delete {total === 1 ? "it" : "them"}</button>}
    {error && <p className="memory-dialog-error" role="alert">{error}</p>}
  </div>;
}

// A JSON file of every saved detail this account may open, made from GET /memories/export.
export function ExportDetails({ accountId }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function save() {
    setBusy(true);
    setError("");
    try {
      const data = await exportMemories(accountId);
      if (!download(`joyside-ai-saved-details-${localDay(new Date())}.json`, JSON.stringify(data, null, 2))) setError("This browser can’t download files here.");
    } catch (issue) {
      setError(issue.message);
    } finally {
      setBusy(false);
    }
  }

  return <div className="memory-export">
    <button type="button" className="button soft small" disabled={busy} onClick={save}>Download saved details (JSON)</button>
    <small>The file holds readable private text.</small>
    {error && <p className="memory-dialog-error" role="alert">{error}</p>}
  </div>;
}
