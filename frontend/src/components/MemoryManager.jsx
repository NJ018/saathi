import { useEffect, useState } from "react";
import { forgetMemory, getMemories, setMemorySharing } from "../api/client";

export default function MemoryManager({ accountId, companions: choices, defaultPersona }) {
  const [persona, setPersona] = useState(defaultPersona || choices[0]?.key || "");
  const [memories, setMemories] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [loadError, setLoadError] = useState(false);
  const [busy, setBusy] = useState(false);
  const [revision, setRevision] = useState(0);

  useEffect(() => {
    if (!persona) return;
    let active = true;
    setLoading(true);
    setError("");
    setLoadError(false);
    getMemories(accountId, persona).then(value => { if (active) setMemories(value); })
      .catch(issue => { if (active) { setError(issue.message); setLoadError(true); } })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [accountId, persona, revision]);

  async function remove(id) {
    setBusy(true);
    setError("");
    try { await forgetMemory(accountId, persona, id); setMemories(previous => id ? previous.filter(item => item.id !== id) : []); }
    catch (issue) { setError(issue.message); }
    finally { setBusy(false); }
  }

  async function share(item) {
    setBusy(true);
    setError("");
    try {
      const { shared } = await setMemorySharing(accountId, persona, item.id, !item.shared);
      setMemories(previous => previous.map(detail => detail.id === item.id ? { ...detail, shared } : detail));
    } catch (issue) { setError(issue.message); }
    finally { setBusy(false); }
  }

  return <section className="saved-details">
    <h3>Saved details</h3>
    <p>Details start private to each companion. You can share individual details with your other companions. Making a detail private again stops future sharing. Previous messages stay in their chat.</p>
    <label className="setting-field">Companion<select value={persona} disabled={busy || !choices.length} onChange={event => setPersona(event.target.value)}>{choices.map(item => <option key={item.key} value={item.key}>{item.name}</option>)}</select></label>
    {error && <p role="alert">{error} {loadError && <button className="text-button" onClick={() => setRevision(value => value + 1)}>Try again</button>}</p>}
    {!choices.length ? <p>Choose a companion to see their saved details.</p> : loading ? <p role="status">Loading saved details…</p> : !loadError && (memories.length ? <>
      <ul>{memories.map(item => <li key={item.id}><div><span>{item.quote}</span><small>{item.shared ? "Shared with companions" : "Private to this companion"}</small></div>
        <div className="memory-actions"><button className="text-button" disabled={busy} onClick={() => share(item)} aria-label={`${item.shared ? "Make private" : "Share"} ${item.quote}`}>{item.shared ? "Make private" : "Share"}</button><button className="text-button" disabled={busy} onClick={() => remove(item.id)} aria-label={`Forget ${item.quote}`}>Forget</button></div></li>)}</ul>
      <button className="button soft small" disabled={busy} onClick={() => remove()}>Forget all saved details for this companion</button>
    </> : <p>No saved details for this companion.</p>)}
  </section>;
}
