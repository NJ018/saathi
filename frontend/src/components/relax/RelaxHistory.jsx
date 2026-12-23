import { useCallback, useEffect, useState } from "react";
import { deleteRelaxHistory, deleteRelaxSession, getRelaxHistory, getRelaxStats } from "../../api/client";
import { activityById } from "../../lib/relax/catalog";
import { forgetIntention, keepOnlyIntention, relaxErrorText } from "../../lib/relax/session";
import { spoken } from "../../lib/relax/timer";
import { Icon } from "../Ui";

const OUTCOME = {
  timer: "Complete", user: "Finished", away: "Finished while you were away", early: "Ended early",
  idle: "Closed after a week without activity",
};

function when(iso) {
  return iso ? new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "";
}

// What the server recorded, and nothing else: sessions are counted from their records, and a reflection,
// intention or conversation is never part of one.
function Record({ item, onDelete }) {
  const [confirming, setConfirming] = useState(false);
  const activity = activityById(item.activity);
  const study = item.activity === "study";
  const details = [OUTCOME[item.finished] ?? "Finished"];
  if (study && item.focus_ms != null) details.push(`${spoken(item.focus_ms)} focused`, `${item.rounds ?? 0} ${item.rounds === 1 ? "round" : "rounds"}`);
  else if (item.duration_ms != null) details.push(spoken(item.duration_ms));
  return <li className="relax-record" data-tone={activity.tone}>
    <span className="relax-activity-icon"><Icon name={activity.icon} size={18}/></span>
    <div><strong>{activity.name}</strong><small>{when(item.completed_at ?? item.started_at)} · {details.join(" · ")}</small></div>
    {confirming
      ? <span className="relax-delete-confirm"><button type="button" className="button primary" onClick={() => onDelete(item)}>Delete</button>
        <button type="button" className="button soft" onClick={() => setConfirming(false)}>Keep</button></span>
      : <button type="button" className="icon-button" aria-label={`Delete the ${activity.name.toLowerCase()} record from ${when(item.completed_at ?? item.started_at)}`}
        onClick={() => setConfirming(true)}><Icon name="trash" size={16}/></button>}
  </li>;
}

// `openSession` is the ID of the session still open, if any: deleting history never touches it, so its
// focus intention is the only one this browser keeps afterwards.
export default function RelaxHistory({ accountId, refreshKey, openSession = null }) {
  const [open, setOpen] = useState(false);
  const [stats, setStats] = useState(null);
  const [items, setItems] = useState([]);
  const [cursor, setCursor] = useState(null);
  const [problem, setProblem] = useState("");
  const [loading, setLoading] = useState(false);
  const [clearing, setClearing] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setProblem("");
    try {
      const [summary, page] = await Promise.all([getRelaxStats(accountId), getRelaxHistory(accountId)]);
      setStats(summary);
      setItems(page.items);
      setCursor(page.next_cursor);
    } catch (error) {
      setProblem(relaxErrorText(error));
    } finally {
      setLoading(false);
    }
  }, [accountId]);

  useEffect(() => { if (open) load(); }, [open, load, refreshKey]);

  async function more() {
    try {
      const page = await getRelaxHistory(accountId, { cursor });
      setItems(list => [...list, ...page.items.filter(item => !list.some(known => known.id === item.id))]);
      setCursor(page.next_cursor);
    } catch (error) {
      setProblem(relaxErrorText(error));
    }
  }

  // Only this record goes; older pages already shown stay, and the totals are read again.
  async function remove(item) {
    try {
      await deleteRelaxSession(accountId, item.id);
    } catch (error) {
      if (error?.code !== "session_not_found") { setProblem(relaxErrorText(error)); return; }
    }
    forgetIntention(accountId, item.id);
    setItems(list => list.filter(known => known.id !== item.id));
    try {
      setStats(await getRelaxStats(accountId));
    } catch (error) {
      setProblem(relaxErrorText(error));
    }
  }

  async function clearAll() {
    setClearing(false);
    try {
      await deleteRelaxHistory(accountId);
      keepOnlyIntention(accountId, openSession);
    } catch (error) {
      setProblem(relaxErrorText(error));
    }
    load();
  }

  return <section className="relax-history" aria-labelledby="relax-history-title">
    <header>
      <h2 id="relax-history-title">Your Relax history</h2>
      <button type="button" className="button soft" aria-expanded={open} onClick={() => setOpen(value => !value)}>{open ? "Hide history" : "Show history"}</button>
    </header>
    {open && <>
      {loading && !stats && <p role="status" className="relax-player-note">Loading your history…</p>}
      {problem && <p role="alert" className="relax-load-error">{problem} <button type="button" className="text-button" onClick={load}>Try again</button></p>}
      {stats && <dl className="relax-stats">
        <div><dt>Sessions completed</dt><dd>{stats.completed}</dd></div>
        <div><dt>Ended early</dt><dd>{stats.ended_early}</dd></div>
        <div><dt>Focus time</dt><dd>{spoken(stats.focus_ms)}</dd></div>
        <div><dt>Relaxation time</dt><dd>{spoken(stats.relaxation_ms)}</dd></div>
      </dl>}
      {stats && <p className="relax-player-note"><Icon name="info" size={15}/>Counted from your session records over the last {stats.retention_days} days. Records are deleted after {stats.retention_days} days, or sooner if you delete them. Reflections, focus intentions and conversations are never part of a record.</p>}
      {stats && !items.length && <p className="relax-player-note">No finished sessions yet.</p>}
      {items.length > 0 && <ul className="relax-records">{items.map(item => <Record key={item.id} item={item} onDelete={remove}/>)}</ul>}
      <div className="relax-history-actions">
        {cursor && <button type="button" className="button soft" onClick={more}>Show older sessions</button>}
        {items.length > 0 && !clearing && <button type="button" className="button soft" onClick={() => setClearing(true)}>Delete all history</button>}
      </div>
      {clearing && <div className="relax-history-confirm" role="alertdialog" aria-label="Delete all Relax history?">
        <p>Delete every finished Relax Together record? Your statistics start again from zero. A session still in progress is kept.</p>
        <button type="button" className="button primary" onClick={clearAll}>Delete all</button>
        <button type="button" className="button soft" onClick={() => setClearing(false)}>Keep my history</button>
      </div>}
    </>}
  </section>;
}
