import { useEffect, useState } from "react";
import { forgetMemory, getMemories } from "../api/client";
import { PERSONA_DETAILS } from "../lib/state";

export default function MemoryManager({ accountId, personas, defaultPersona }) {
  const [persona, setPersona] = useState(defaultPersona || "friend");
  const [memories, setMemories] = useState([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    let active = true;
    setLoading(true); setError(""); setMemories([]);
    getMemories(accountId, persona).then(value => { if (active) setMemories(value); }).catch(issue => { if (active) setError(issue.message); }).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [accountId, persona, revision]);
  async function remove(id) {
    setBusy(true); setError("");
    try { await forgetMemory(accountId, persona, id); setMemories(previous => id ? previous.filter(item => item.id !== id) : []); }
    catch (issue) { setError(issue.message); }
    finally { setBusy(false); }
  }
  return <section className="saved-details"><h3>Details you chose to remember</h3><p>Only saved when you opt in. Details are kept separately for each companion and expire after 90 days by default. Review or forget them here.</p><label className="setting-field">Companion<select aria-label="Saved details companion" value={persona} disabled={busy} onChange={event => setPersona(event.target.value)}>{personas.map(item => <option key={item.key} value={item.key}>{PERSONA_DETAILS[item.key]?.title || item.label}</option>)}</select></label>{loading ? <p role="status">Loading saved details…</p> : error ? <p role="alert">{error} <button className="text-button" onClick={() => setRevision(value => value + 1)}>Try again</button></p> : memories.length ? <><ul>{memories.map(item => <li key={item.id}><span>{item.quote}</span><button className="text-button" disabled={busy} onClick={() => remove(item.id)} aria-label={`Forget ${item.quote}`}>Forget</button></li>)}</ul><button className="button soft small" disabled={busy} onClick={() => remove()}>Forget all saved details for this companion</button></> : <p>No saved details for this companion.</p>}</section>;
}
