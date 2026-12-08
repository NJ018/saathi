import { useLayoutEffect, useRef, useState } from "react";
import { customGroupTemplate, groupPreviews, resolvePreviewGroup } from "../../lib/groupPreviews";
import { Icon } from "../Ui";
import { GroupArtwork, GroupMemberList, GroupSettings, GroupSetup } from "./GroupDetails";
import GroupThread from "./GroupThread";

const emptyRoom = { draft: "", notes: [], accents: true };
const newGroup = { ...customGroupTemplate, memberKeys: [] };

export default function GroupChats({ companions, profileName, mobile, loading, error, onRetry }) {
  const [selectedId, setSelectedId] = useState(null);
  const [custom, setCustom] = useState(null);
  const [weekend, setWeekend] = useState(null);
  const [rooms, setRooms] = useState({});
  const [dialog, setDialog] = useState(null);
  const heading = useRef(null);
  const threadHeading = useRef(null);
  const shouldFocus = useRef(false);
  const roster = new Map(companions.map(companion => [companion.key, companion]));
  const groups = groupPreviews.map(preset => resolvePreviewGroup(preset.id === "weekend" && weekend ? weekend : preset, roster));
  if (custom) groups.push(resolvePreviewGroup(custom, roster));
  const group = groups.find(item => item.id === selectedId) ?? (mobile ? null : groups[0]);
  const room = rooms[group?.id] ?? emptyRoom;
  const threadOpen = mobile && Boolean(group) && !loading && !error;
  const canCreate = companions.length >= 2 && !loading && !error;

  useLayoutEffect(() => {
    if (!mobile || dialog || !shouldFocus.current) return;
    (threadOpen ? threadHeading.current : heading.current)?.focus({ preventScroll: true });
    shouldFocus.current = false;
  }, [mobile, threadOpen, dialog]);

  function select(id) {
    shouldFocus.current = mobile;
    setSelectedId(id);
  }

  function changeRoom(change) {
    setRooms(previous => ({ ...previous, [group.id]: { ...emptyRoom, ...previous[group.id], ...change } }));
  }

  function addNote(text) {
    const note = { id: crypto.randomUUID(), text, createdAt: Date.now() };
    setRooms(previous => ({ ...previous, [group.id]: {
      ...emptyRoom, ...previous[group.id], draft: "", notes: [...(previous[group.id]?.notes ?? []), note],
    } }));
  }

  function startCustom() {
    setDialog({ type: "setup", group: resolvePreviewGroup(custom ?? newGroup, roster) });
  }

  function saveSetup(details) {
    const isCustom = dialog.group.id === "custom";
    const original = isCustom ? (custom ?? newGroup) : groupPreviews.find(preset => preset.id === "weekend");
    const updated = { ...original, ...details };
    if (isCustom) setCustom(updated);
    else setWeekend(updated);
    select(updated.id);
    setDialog(null);
  }

  return <main className="screen-page group-chats" tabIndex={-1} data-thread-open={threadOpen || undefined}>
    {!threadOpen && <header className="group-page-header">
      <div><div className="group-title-row"><h1 ref={heading} tabIndex={-1}>Group Chats</h1><span>Preview</span></div>
        <p>Explore sample conversations with your favourite companions.</p></div>
      <button className="button primary group-create" onClick={startCustom} disabled={!canCreate}>
        <Icon name={custom ? "settings" : "plus"} size={18}/>{custom ? "Edit custom group" : "New group"}
      </button>
    </header>}
    {loading || error ? <div className="group-loading">
      {error ? <p role="alert">{error} <button className="text-button" onClick={onRetry}>Try again</button></p>
        : <p role="status">Finding your companions…</p>}
    </div> : <div className="group-workspace">
      {!threadOpen && <nav className="group-sidebar" aria-label="Preview groups">
        <h2>Rooms</h2>
        <ul>
          {groups.map(item => <li key={item.id}><button className="group-row" onClick={() => select(item.id)}
            aria-current={item.id === group?.id ? "true" : undefined}>
            <GroupArtwork group={item}/><span><strong>{item.name}</strong><small>{item.description}</small></span>
            <Icon name="chevron" size={15}/>
          </button></li>)}
        </ul>
        {!custom && <button className="group-row group-custom-row" onClick={startCustom} disabled={!canCreate}>
          <GroupArtwork group={{ ...newGroup, icon: "plus" }}/><span><strong>Custom Group</strong><small>Choose your own lineup</small></span>
          <Icon name="chevron" size={15}/>
        </button>}
      </nav>}
      {group && <>
        <GroupThread key={group.id} group={group} room={room} mobile={mobile} headingRef={threadHeading} onBack={() => select(null)}
          onSettings={() => setDialog({ type: "settings" })} onDraft={draft => changeRoom({ draft })} onAdd={addNote}/>
        <aside className="group-details" aria-label="Group members">
          <header><h2>Members</h2><span>{group.members.length + 1}</span></header>
          <GroupMemberList members={group.members} profileName={profileName}/>
          {group.id === "weekend" && <button className="button soft" disabled={!canCreate} onClick={() => setDialog({ type: "setup", group })}>
            Choose companions
          </button>}
        </aside>
      </>}
    </div>}
    {dialog?.type === "settings" && group && <GroupSettings group={group} profileName={profileName} accents={room.accents}
      onAccents={accents => changeRoom({ accents })} onEdit={() => setDialog({ type: "setup", group })} onClose={() => setDialog(null)}/>}
    {dialog?.type === "setup" && <GroupSetup group={dialog.group} companions={companions} onSave={saveSetup} onClose={() => setDialog(null)}/>}
  </main>;
}
