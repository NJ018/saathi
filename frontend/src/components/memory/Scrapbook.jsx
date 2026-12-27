import { useEffect, useId, useRef, useState } from "react";
import { parseLocalDay } from "../../lib/dates";
import { download } from "../../lib/journal/backup";
import { backupJson, parseBackup, planRestore } from "../../lib/scrapbook/backup";
import { daysLeftLabel, daysUntil, deviceZone, goalAchievementId, label, labelLanguage, sameZone, scrapbookMarkdown, sections } from "../../lib/scrapbook/records";
import { readBackupCopy, removeBackupCopy } from "../../lib/scrapbook/store";
import Dialog from "../Dialog";
import { Icon, Portrait } from "../Ui";
import { AchievementOffer, ConfirmDialog, dayText, problemText, RecordEditor, RestoreDialog, ScrapbookConflicts } from "./ScrapbookDialogs";

export const tones = { event: "peach", goal: "sage", achievement: "gold", moment: "lilac", keepsake: "rose" };
export const icons = { event: "calendar", goal: "flag", achievement: "trophy", moment: "heart", keepsake: "bookmark" };

// Decoration only: hidden from screen readers, drawn here rather than loaded as images.
export const Ribbon = () => <svg className="scrapbook-ribbon" viewBox="0 0 28 36" width="28" height="36" aria-hidden="true" focusable="false">
  <path d="M9 19 5 34l4-2 3 3 2-14ZM19 19l4 15-4-2-3 3-2-14Z"/><circle cx="14" cy="13" r="10"/><circle cx="14" cy="13" r="6" fill="none"/></svg>;
export const QuoteMark = () => <svg className="scrapbook-quote-mark" viewBox="0 0 32 24" width="26" height="20" aria-hidden="true" focusable="false">
  <path d="M2 24V14C2 6 6 1 13 0l1 3c-4 1-6 4-6 8h6v13Zm17 0V14c0-8 4-13 11-14l1 3c-4 1-6 4-6 8h6v13Z"/></svg>;
export const Leaf = () => <span className="scrapbook-leaf" aria-hidden="true"><Icon name="leaf" size={18}/></span>;

function Card({ record, language, heading, date, children, actions, focused, mark }) {
  const titleId = useId();
  const card = useRef(null);
  // After the page has taken focus for the new screen (AppLayout), so the linked card keeps it.
  useEffect(() => {
    if (!focused) return undefined;
    const timer = setTimeout(() => {
      card.current?.scrollIntoView?.({ block: "center" });
      card.current?.focus({ preventScroll: true });
    }, 0);
    return () => clearTimeout(timer);
  }, [focused]);
  return <article ref={card} className={`memory-card scrapbook-card${focused ? " scrapbook-focused" : ""}`} data-tone={tones[record.type]}
    data-kind={record.type} data-record={record.id} aria-labelledby={titleId} tabIndex={focused ? -1 : undefined}>
    <header className="memory-card-heading">
      <span className="memory-card-category"><Icon name={icons[record.type]} size={16}/>
        <span lang={labelLanguage(language)}>{label(record.type, language)}</span></span>
      {date}
    </header>
    <div className="scrapbook-title-row">{mark}<h4 id={titleId} className="scrapbook-card-title">{heading}</h4></div>
    {children}
    <footer className="memory-card-footer"><div className="memory-card-actions" role="group" aria-label={`Controls for ${heading}`}>{actions}</div></footer>
  </article>;
}

export function TearOff({ day }) {
  const date = parseLocalDay(day);
  if (!date) return null;
  return <time className="scrapbook-date" dateTime={day} aria-label={dayText(day)}>
    <span aria-hidden="true">{date.toLocaleDateString(undefined, { month: "short" })}</span>
    <strong aria-hidden="true">{date.getDate()}</strong></time>;
}

// Headings take focus when the overview or the side column jumps to them.
function Section({ id, title, count, empty, hint, action, children }) {
  return <section className="scrapbook-section" aria-labelledby={id}>
    <header className="scrapbook-section-heading"><h3 id={id} tabIndex={-1}>{title}{count > 0 && <> <small>· {count}</small></>}</h3>{action}</header>
    {count ? children : <><p className="scrapbook-empty">{empty}</p>{hint && <p className="scrapbook-hint">{hint}</p>}</>}
  </section>;
}

function Unreadable({ scrapbook }) {
  const [confirm, setConfirm] = useState(false);
  const [problem, setProblem] = useState("");
  if (scrapbook.status === "unavailable") return <section id="scrapbook-unreadable" tabIndex={-1} className="memory-side-card scrapbook-unreadable" role="alert">
    <h3>The scrapbook can’t be used on this device</h3>
    <p>Your browser isn’t letting JoySide AI use its storage, so scrapbook items can’t be saved here or shown.</p>
  </section>;
  return <section id="scrapbook-unreadable" tabIndex={-1} className="memory-side-card scrapbook-unreadable" role="alert">
    <h3>The scrapbook on this device can’t be read</h3>
    <p>{scrapbook.newer ? "It was saved by a newer version of JoySide AI. Update JoySide AI to see it, or download it."
      : "Nothing has been changed. You can download the saved data, or start a new scrapbook. A copy of the old data is kept in this browser until you remove it."}</p>
    <div className="memory-dialog-actions">
      <button type="button" className="button soft" onClick={() => { if (!download("joyside-ai-scrapbook-unreadable.txt", scrapbook.raw, "text/plain")) setProblem("This browser can’t download files here."); }}>Download the saved data</button>
      {!scrapbook.newer && <button type="button" className="button soft" onClick={() => setConfirm(true)}>Start a new scrapbook</button>}
    </div>
    {problem && <p className="memory-dialog-error">{problem}</p>}
    {confirm && <Dialog title="Start a new scrapbook?" className="memory-dialog" onClose={() => setConfirm(false)}>
      <p>A copy of the data that can’t be read is kept in this browser first. You can download or remove it under Backup and restore.</p>
      <div className="memory-dialog-actions"><button className="button soft" onClick={() => setConfirm(false)}>Cancel</button>
        <button className="button soft" onClick={() => {
          const result = scrapbook.replaceUnreadable({ keepCopy: true });
          if (result.error) setProblem(result.error === "backup" ? "There isn’t room to keep a copy, so nothing was changed." : problemText(result.error));
          setConfirm(false);
        }}>Keep a copy and start again</button></div>
    </Dialog>}
  </section>;
}

// The personal scrapbook: moments, events, goals, achievements and keepsakes kept on this device only.
// Nothing here creates a saved detail, reaches a companion or makes a request. `scrapbook` is the page's
// useScrapbook, which its overview and side column read too.
// `focusItem` is a record to scroll to and focus, from a link. `chatOf(source)` says whether a moment's chat can be opened ("open"), is saved here but hidden ("hidden"), or is
// gone; `onOpenChat` opens it. `draft` opens a new record with some fields filled in, once.
export default function Scrapbook({ accountId, scrapbook, today, companions, language, draft, onDraftUsed, chatOf, onOpenChat, focusItem }) {
  const [dialog, setDialog] = useState(null);
  const [notice, setNotice] = useState("");
  const [failure, setFailure] = useState("");
  const [backupCopy, setBackupCopy] = useState(() => readBackupCopy(accountId));
  const fileId = useId();
  useEffect(() => setBackupCopy(readBackupCopy(accountId)), [accountId, scrapbook.status]);
  useEffect(() => {
    if (!draft) return;
    setNotice("");
    setFailure("");
    setDialog({ type: "new", kind: draft.type, initial: draft.fields });
    onDraftUsed?.();
  }, [draft, onDraftUsed]);

  if (scrapbook.status !== "ready") return <Unreadable scrapbook={scrapbook}/>;
  const { events, goals, achievements, moments, keepsakes } = sections(scrapbook.records, today);
  const companionOf = key => companions.find(companion => companion.key === key);
  const nameOf = key => companionOf(key)?.name ?? "A companion";
  const zone = deviceZone();

  function open(next) { setNotice(""); setFailure(""); setDialog(next); }
  function done(result, message) {
    if (result.error) { setFailure(problemText(result.error)); return result; }
    setDialog(null);
    setFailure("");
    setNotice(message);
    return result;
  }

  function save(type, record, fields, id) {
    if (!record) {
      const result = scrapbook.createRecord({ id, type, ...fields, ...(type === "keepsake" ? { origin: "manual" } : {}) });
      if (result.error) return result;
      return done(result, result.unchanged ? "That was already saved." : `${label(type, "english")} saved on this device.`);
    }
    const completing = type === "goal" && fields.status === "completed" && record.status !== "completed";
    const result = scrapbook.updateRecord(record.id, completing ? { ...fields, completedAt: Date.now() } : fields, record.version);
    if (result.error) return result;
    done(result, result.unchanged ? "Nothing changed." : "Saved on this device.");
    if (completing && !result.unchanged) setDialog({ type: "offer", goal: result.record });
    return result;
  }

  function quick(record, changes, message) {
    const completing = record.type === "goal" && changes.status === "completed";
    const result = scrapbook.updateRecord(record.id, completing ? { ...changes, completedAt: Date.now() } : changes, record.version);
    done(result, message);
    if (completing && !result.error) setDialog({ type: "offer", goal: result.record });
  }

  function recordAchievement(goal, fields) {
    let result = scrapbook.createRecord({ id: goalAchievementId(goal.id), type: "achievement", ...fields });
    if (result.error === "deleted") result = scrapbook.createRecord({ id: crypto.randomUUID(), type: "achievement", ...fields });
    if (result.error === "exists") return done({}, "This goal’s achievement is already in your scrapbook.");
    if (result.error) return result;
    return done(result, result.unchanged ? "This goal’s achievement is already in your scrapbook." : "Achievement saved on this device.");
  }

  async function chooseFile(event) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    setNotice("");
    const parsed = parseBackup(await file.text());
    if (parsed.error) { setFailure(parsed.error); return; }
    setFailure("");
    setDialog({ type: "restore", plan: planRestore(scrapbook.value.records, parsed.records) });
  }

  function exportFile(kind) {
    const text = kind === "json" ? backupJson(scrapbook.value)
      : scrapbookMarkdown(scrapbook.records, { unsupported: scrapbook.unsupported.length, companionName: nameOf, language, today });
    if (!download(`joyside-ai-scrapbook-${today}.${kind === "json" ? "json" : "md"}`, text, kind === "json" ? "application/json" : "text/markdown")) {
      setFailure("This browser can’t download files here.");
    }
  }

  const add = type => <button type="button" className="button soft scrapbook-add" onClick={() => open({ type: "new", kind: type })}>
    <Icon name="plus" size={15}/>New {label(type, "english").toLowerCase()}</button>;
  const edit = record => () => open({ type: "edit", record });
  const remove = record => () => open({ type: "delete", record });
  const editRemove = record => <>
    <button type="button" className="text-button" onClick={edit(record)}>Edit</button>
    <button type="button" className="text-button memory-delete" onClick={remove(record)}>Delete</button></>;

  const eventCard = event => {
    const days = daysUntil(event.date, today);
    return <Card key={event.id} focused={focusItem === event.id} record={event} language={language} heading={event.title} date={<TearOff day={event.date}/>}
      actions={<>{event.status === "upcoming" && days < 0 && <button type="button" className="text-button" onClick={() => quick(event, { status: "done" }, "Marked as done.")}>Mark as done?</button>}
        {editRemove(event)}</>}>
      <p className="scrapbook-meta">
        <span lang={labelLanguage(language)}>{label(event.category, language)}</span>
        {event.status === "upcoming" ? <strong>{daysLeftLabel(days)}</strong> : <span lang={labelLanguage(language)}>{label(event.status, language)}</span>}
        {event.time && <span>{event.time}{event.timeZone ? ` (${event.timeZone})` : ""}</span>}
        {event.companion && <span>With {nameOf(event.companion)}</span>}
      </p>
      {event.time && event.timeZone && zone && !sameZone(event.timeZone, zone) && <p className="scrapbook-note">The time is in {event.timeZone}. This device uses {zone}.</p>}
      {event.description && <p className="scrapbook-text">{event.description}</p>}
    </Card>;
  };

  return <section className="scrapbook" aria-labelledby="scrapbook-title">
    <header className="memory-timeline-heading scrapbook-heading">
      <div><h2 id="scrapbook-title">Your scrapbook</h2>
        <p>Kept on this device only. Companions never see it, and nothing here is sent anywhere.</p></div>
    </header>
    {notice && <p className="memory-feedback" role="status">{notice}</p>}
    {failure && !dialog && <p className="memory-load-error" role="alert">{failure}</p>}
    <ScrapbookConflicts conflicts={scrapbook.conflicts} language={language} onResolve={scrapbook.resolveConflict}/>

    <Section id="scrapbook-moments" title={label("moments", language)} count={moments.length}
      empty="Messages you choose to keep from your saved chats will appear here, as copies on this device."
      hint="To keep one, open a saved chat and choose the bookmark beside a message.">
      <div className="scrapbook-list">{moments.map(moment => {
        const companion = companionOf(moment.companion);
        const heading = moment.author === "me" ? `You, to ${nameOf(moment.companion)}` : nameOf(moment.companion);
        const chat = moment.source ? chatOf?.(moment.source) : null;
        return <Card key={moment.id} focused={focusItem === moment.id} record={moment} language={language} heading={heading}
          mark={companion && <Portrait image={companion.image}/>}
          date={moment.messageDate && <time dateTime={moment.messageDate}>On {new Date(moment.messageDate).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" })}</time>}
          actions={<>{chat === "open" && <button type="button" className="text-button" onClick={() => onOpenChat(moment.source)}>Open conversation</button>}
            {editRemove(moment)}</>}>
          {moment.exchange?.map((item, index) => <figure key={index} className="scrapbook-exchange">
            <figcaption>{item.author === "me" ? "You" : nameOf(moment.companion)}</figcaption><blockquote>{item.text}</blockquote></figure>)}
          <div className="scrapbook-quote"><QuoteMark/><blockquote>{moment.text}</blockquote></div>
          {moment.caption && <p className="scrapbook-text scrapbook-caption">{moment.caption}</p>}
          {moment.tags.length > 0 && <ul className="scrapbook-tags" aria-label="Tags">{moment.tags.map(tag => <li key={tag}>{tag}</li>)}</ul>}
          {moment.source && chat !== "open" && <p className="scrapbook-note">{chat === "hidden"
            ? "The original chat is saved on this device, but can’t be opened while saved chats are off or that companion is unavailable."
            : "The original chat isn’t on this device any more."}</p>}
        </Card>;
      })}</div>
    </Section>

    <Section id="scrapbook-events" title={label("events", language)} count={events.coming.length + events.passed.length + events.settled.length}
      empty="Events you add, with the date you choose, will wait here." action={add("event")}>
      {[["Coming up", events.coming], ["Date passed", events.passed], ["Done or cancelled", events.settled]].map(([name, items]) => items.length > 0
        && <section key={name} className="scrapbook-group" aria-label={name}><h4 className="scrapbook-subheading">{name}</h4>
          <div className="scrapbook-list">{items.map(eventCard)}</div></section>)}
    </Section>

    <Section id="scrapbook-goals" title={label("goals", language)} count={goals.length} empty="Goals change only when you change them. No streaks, no scores."
      action={add("goal")}>
      <div className="scrapbook-list">{goals.map(goal => <Card key={goal.id} focused={focusItem === goal.id} record={goal} language={language} heading={goal.title}
        date={goal.targetDate && <time dateTime={goal.targetDate}>Target {dayText(goal.targetDate)}</time>}
        actions={<>{!["completed", "archived"].includes(goal.status) && <button type="button" className="text-button"
          onClick={() => quick(goal, { status: "completed" }, "Goal marked as completed.")}>Mark completed</button>}{editRemove(goal)}</>}>
        <p className="scrapbook-meta"><span className="scrapbook-status" data-status={goal.status} lang={labelLanguage(language)}>{label(goal.status, language)}</span></p>
        {goal.description && <p className="scrapbook-text">{goal.description}</p>}
      </Card>)}</div>
    </Section>

    <Section id="scrapbook-achievements" title={label("achievements", language)} count={achievements.length}
      empty="Something you’re proud of can be kept here, in your own words." action={add("achievement")}>
      <div className="scrapbook-list">{achievements.map(item => {
        const goal = item.goalId && scrapbook.records.find(record => record.id === item.goalId && record.type === "goal");
        return <Card key={item.id} focused={focusItem === item.id} record={item} language={language} heading={item.title} mark={<Ribbon/>}
          date={<time dateTime={item.date}>Completed {dayText(item.date)}</time>} actions={editRemove(item)}>
          {goal && <p className="scrapbook-meta"><span>Goal: {goal.title}</span></p>}
          {item.reflection && <p className="scrapbook-text">{item.reflection}</p>}
        </Card>;
      })}</div>
    </Section>

    <Section id="scrapbook-keepsakes" title={label("keepsakes", language)} count={keepsakes.length}
      empty="The little things worth keeping will find a place here." action={add("keepsake")}>
      <div className="scrapbook-list">{keepsakes.map(item => <Card key={item.id} focused={focusItem === item.id} record={item} language={language}
        heading={item.title || label("keepsake", language)} mark={<Leaf/>} date={item.day && <time dateTime={item.day}>{dayText(item.day)}</time>} actions={editRemove(item)}>
        <p className="scrapbook-text">{item.text}</p>
      </Card>)}</div>
    </Section>

    {scrapbook.unsupported.length > 0 && <p className="scrapbook-note" role="note">
      {scrapbook.unsupported.length} {scrapbook.unsupported.length === 1 ? "item was" : "items were"} saved by a newer version of JoySide AI. They’re kept as they are and included in the JSON backup.</p>}

    <section className="memory-side-card scrapbook-backup" aria-labelledby="scrapbook-backup-title">
      <h3 id="scrapbook-backup-title" tabIndex={-1}>Backup and restore</h3>
      <p>Files are made in this browser and hold readable private text. Keep them somewhere safe.</p>
      <div className="memory-dialog-actions">
        <button type="button" className="button soft" onClick={() => exportFile("json")}>Download a backup (JSON)</button>
        <button type="button" className="button soft" onClick={() => exportFile("markdown")}>Download a readable copy</button>
        <label className="button soft" htmlFor={fileId}>Choose a backup file</label>
        <input id={fileId} className="sr-only" type="file" accept="application/json,.json" onChange={chooseFile}/>
      </div>
      {backupCopy !== null && <p className="scrapbook-note">A copy of earlier scrapbook data that couldn’t be read is kept in this browser.
        <button type="button" className="text-button" onClick={() => { if (!download("joyside-ai-scrapbook-unreadable.txt", backupCopy, "text/plain")) setFailure("This browser can’t download files here."); }}>Download it</button>
        <button type="button" className="text-button memory-delete" onClick={() => { if (removeBackupCopy(accountId)) setBackupCopy(null); }}>Remove it</button></p>}
      {(scrapbook.value.records.length > 0) && <button type="button" className="text-button memory-delete" onClick={() => open({ type: "clear" })}>Delete everything in the scrapbook</button>}
    </section>

    {dialog?.type === "new" && <RecordEditor type={dialog.kind} initial={dialog.initial} today={today} companions={companions} goals={goals} language={language}
      onSave={(fields, id) => save(dialog.kind, null, fields, id)} onClose={() => setDialog(null)}/>}
    {dialog?.type === "edit" && <RecordEditor type={dialog.record.type} record={dialog.record} today={today} companions={companions}
      goals={goals.filter(goal => goal.id !== dialog.record.id)} language={language}
      onSave={fields => save(dialog.record.type, dialog.record, fields)} onClose={() => setDialog(null)}/>}
    {dialog?.type === "offer" && <AchievementOffer goal={dialog.goal} today={today}
      onSave={fields => recordAchievement(dialog.goal, fields)} onClose={() => setDialog(null)}/>}
    {dialog?.type === "delete" && <ConfirmDialog title={`Delete this ${label(dialog.record.type, "english").toLowerCase()}?`} confirmLabel="Delete"
      error={failure} onClose={() => setDialog(null)}
      onConfirm={() => done(scrapbook.removeRecord(dialog.record.id, dialog.record.version), "Deleted from this device.")}>
      <p>It’s removed from this device. It can’t be brought back unless it’s in a backup file.</p>
    </ConfirmDialog>}
    {dialog?.type === "clear" && <ConfirmDialog title="Delete everything in your scrapbook?" confirmLabel="Delete everything" error={failure}
      onClose={() => setDialog(null)} onConfirm={() => done(scrapbook.removeRecords(null), "The scrapbook on this device is empty.")}>
      <p>This removes {scrapbook.value.records.length} {scrapbook.value.records.length === 1 ? "item" : "items"} from this device
        {scrapbook.unsupported.length ? `, including ${scrapbook.unsupported.length} this version can’t show` : ""}. Download a backup first if you might want them.
        Saved details and chats aren’t affected.</p>
    </ConfirmDialog>}
    {dialog?.type === "restore" && <RestoreDialog plan={dialog.plan} language={language} error={failure} onClose={() => setDialog(null)}
      onConfirm={(add, replace) => {
        const result = scrapbook.restoreRecords({ add, replace });
        if (result.error) { setFailure(problemText(result.error)); return; }
        const parts = [`Restored ${result.added} ${result.added === 1 ? "item" : "items"}`];
        if (result.replaced) parts.push(`replaced ${result.replaced}`);
        done(result, `${parts.join(" and ")}. ${dialog.plan.same.length} ${dialog.plan.same.length === 1 ? "was" : "were"} already here.`);
      }}/>}
  </section>;
}
