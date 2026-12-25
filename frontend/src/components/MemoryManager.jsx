import { useEffect, useState } from "react";
import { forgetAllMemories, forgetMemory, getMemories, setMemorySharing } from "../api/client";
import { detailExpiry, detailOrigin, memoryCategories, otherMemoryCategory, validDetails } from "../lib/memoryLane";
import { useMemoryChannel, useMemorySummary } from "../lib/useMemorySync";
import { DetailForm, ExportDetails, HiddenDetails, KeepForm, PauseSwitch } from "./memory/SavedDetailForms";

// Settings' Manage memory: one companion's saved details at a time, with the same edit, keep, share and delete
// actions as Memory Lane. Both stay in step through the account's memory channel.
export default function MemoryManager({ accountId, companions: choices, defaultPersona, deviceOn }) {
  const [persona, setPersona] = useState(defaultPersona || choices[0]?.key || "");
  const [memories, setMemories] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [loadError, setLoadError] = useState(false);
  const [busy, setBusy] = useState(false);
  const [revision, setRevision] = useState(0);
  const [panel, setPanel] = useState(null);
  const [notice, setNotice] = useState("");
  const { summary, failed: summaryFailed, reload: reloadSummary, setSummary } = useMemorySummary(accountId);
  const announce = useMemoryChannel(accountId, change => {
    if (change.type !== "settings" && (!change.persona || change.persona === persona)) setRevision(value => value + 1);
    reloadSummary();
  });
  const companion = choices.find(item => item.key === persona);
  const name = companion?.name ?? "this companion";
  const counts = new Map(summary?.companions.map(item => [item.persona, item.count]));

  useEffect(() => {
    if (!persona) return;
    let active = true;
    setLoading(true);
    setError("");
    setLoadError(false);
    getMemories(accountId, persona).then(value => { if (active) setMemories(validDetails(value)); })
      .catch(issue => { if (active) { setError(issue.message); setLoadError(true); } })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [accountId, persona, revision]);

  function changed(type, message, key = persona) {
    announce(type, key);
    reloadSummary();
    setNotice(message);
  }

  async function act(work) {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await work();
    } catch (issue) {
      setError(issue.message);
      if (issue.status === 404) setRevision(value => value + 1);
    } finally {
      setBusy(false);
    }
  }

  const remove = id => act(async () => {
    await forgetMemory(accountId, persona, id);
    setMemories(previous => id ? previous.filter(item => item.id !== id) : []);
    changed("deleted", id ? "Saved detail deleted." : `Every saved detail for ${name} was deleted.`);
  });

  const share = item => act(async () => {
    const { shared, version } = await setMemorySharing(accountId, persona, item.id, !item.shared);
    setMemories(previous => previous.map(detail => detail.id === item.id ? { ...detail, shared, version: version ?? detail.version } : detail));
    changed("shared", shared ? "Detail shared with companions." : `Detail is private to ${name}.`);
  });

  const forgetEverything = () => act(async () => {
    await forgetAllMemories(accountId);
    setMemories([]);
    setPanel(null);
    changed("deleted", "Every saved detail was deleted.", null);
  });

  function saved(detail, owner, message) {
    setPanel(null);
    if (owner.key !== persona) {
      // Written for another companion: show that companion's list, which loads it.
      setPersona(owner.key);
      changed("changed", message, owner.key);
      return;
    }
    setMemories(previous => previous.some(item => item.id === detail.id)
      ? previous.map(item => item.id === detail.id ? detail : item) : [detail, ...previous]);
    changed("changed", message);
  }

  function gone(detail) {
    setMemories(previous => previous.filter(item => item.id !== detail.id));
    reloadSummary();
  }

  let body;
  if (panel?.type === "create" || panel?.type === "edit") {
    const editing = panel.type === "edit";
    body = <div className="memory-panel"><h4>{editing ? "Edit saved detail" : "Remember a detail"}</h4>
      <DetailForm accountId={accountId} companions={choices} companion={companion} detail={panel.detail} deviceOn={deviceOn}
        paused={summary?.paused} onGone={gone} onCancel={() => setPanel(null)}
        onSaved={(detail, owner) => saved(detail, owner, editing ? "Saved detail updated." : `Saved for ${owner.name}.`)}/></div>;
  } else if (panel?.type === "keep") {
    body = <div className="memory-panel"><h4>{panel.detail.kept ? "Keep for longer" : "Keep this detail"}</h4>
      <KeepForm accountId={accountId} detail={panel.detail} companion={companion} onGone={gone} onCancel={() => setPanel(null)}
        onSaved={(detail, owner) => saved(detail, owner, `${detailExpiry(detail)}.`)}/></div>;
  } else if (panel?.type === "forget-all") {
    body = <div className="memory-panel" role="group" aria-label="Forget every saved detail"><h4>Forget every saved detail?</h4>
      <p>This deletes every saved detail for every companion, including any you can’t open. Chats, conversation checkpoints and your scrapbook aren’t changed. It can’t be undone.</p>
      <div className="memory-dialog-actions"><button className="button soft" disabled={busy} onClick={() => setPanel(null)}>Cancel</button>
        <button className="button memory-danger" disabled={busy} onClick={forgetEverything}>Forget every saved detail</button></div></div>;
  } else if (!choices.length) {
    body = <p>Choose a companion to see their saved details.</p>;
  } else if (loading) {
    body = <p role="status">Loading saved details…</p>;
  } else if (!loadError) {
    body = <>
      {memories.length ? <ul>{memories.map(item => {
        const category = memoryCategories[item.kind] ?? otherMemoryCategory;
        return <li key={item.id}><div><span>{item.quote}</span>
          <small>{item.shared ? "Shared with companions" : "Private to this companion"}</small>
          <small className="memory-facts">{category.cardLabel} · {detailOrigin(item, name)} · {detailExpiry(item)}</small></div>
          <div className="memory-actions">
            <button className="text-button" disabled={busy} onClick={() => share(item)} aria-label={`${item.shared ? "Make private" : "Share"} ${item.quote}`}>{item.shared ? "Make private" : "Share"}</button>
            <button className="text-button" disabled={busy} onClick={() => { setNotice(""); setPanel({ type: "edit", detail: item }); }} aria-label={`Edit ${item.quote}`}>Edit</button>
            <button className="text-button" disabled={busy} onClick={() => { setNotice(""); setPanel({ type: "keep", detail: item }); }}
              aria-label={`${item.kept ? "Keep for longer" : "Keep"} ${item.quote}`}>{item.kept ? "Keep for longer" : "Keep"}</button>
            <button className="text-button" disabled={busy} onClick={() => remove(item.id)} aria-label={`Forget ${item.quote}`}>Forget</button>
          </div></li>;
      })}</ul> : <p>No saved details for this companion.</p>}
      <div className="memory-manager-actions">
        <button className="button soft small" disabled={busy || !companion} onClick={() => { setNotice(""); setPanel({ type: "create" }); }}>Remember a detail</button>
        {memories.length > 0 && <button className="button soft small" disabled={busy} onClick={() => remove()}>Forget all saved details for this companion</button>}
      </div>
    </>;
  }

  return <section className="saved-details">
    <h3>Saved details</h3>
    <p>Details start private to each companion. You can share individual details with your other companions. Making a detail private again stops future sharing. Previous messages stay in their chat.</p>
    {summary && <PauseSwitch accountId={accountId} summary={summary} onSummary={setSummary} announce={announce}/>}
    {summaryFailed && <p className="memory-dialog-error">Couldn’t check whether saved details are paused. <button className="text-button" onClick={reloadSummary}>Try again</button></p>}
    <HiddenDetails accountId={accountId} summary={summary} onSummary={setSummary} announce={announce}/>
    <label className="setting-field">Companion<select value={persona} disabled={busy || Boolean(panel) || !choices.length}
      onChange={event => { setNotice(""); setPersona(event.target.value); }}>
      {choices.map(item => <option key={item.key} value={item.key}>{item.name}{counts.get(item.key) ? ` · ${counts.get(item.key)} saved` : ""}</option>)}</select></label>
    {notice && <p role="status">{notice}</p>}
    {error && <p role="alert">{error} {loadError && <button className="text-button" onClick={() => setRevision(value => value + 1)}>Try again</button>}</p>}
    {body}
    {!panel && <div className="memory-manager-footer">
      <ExportDetails accountId={accountId}/>
      <button className="text-button memory-delete" disabled={busy} onClick={() => { setNotice(""); setPanel({ type: "forget-all" }); }}>Forget every saved detail…</button>
    </div>}
  </section>;
}
