import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { clearGroup, deleteGroup, getGroup, getGroupMessages, getGroups, markGroupRead, sendGroupMessage } from "../../api/client";
import { groupSignals, matchesSearch, membersOf, mergeMessages, newTurnId, previewText, recheckDelay, replyDelay, sendErrorText } from "../../lib/groups";
import { formatChatTimestamp } from "../../lib/state";
import Dialog from "../Dialog";
import { Icon } from "../Ui";
import { ClearDialog, DeleteDialog, EditGroupDialog, GroupArtwork, GroupInfo, MembersDialog, NewGroupDialog } from "./GroupDetails";
import GroupThread from "./GroupThread";

// Below this width the info panel becomes a drawer over the conversation; phones use a dialog.
const COMPACT_LAYOUT = "(max-width: 1120px)";
// Below this width (tablets in portrait) the rooms list and the conversation take turns, so the
// conversation gets the whole width. Keep in step with group-chats.css.
const SINGLE_PANE = "(max-width: 960px)";
// Refusals that stored nothing: the message goes back in the box.
const NOT_STORED = new Set(["turn_in_progress", "too_many_generations", "rate_limited", "not_enough_companions"]);
const FAILURE_OF = { reply_failed: "no_reply", usage_limit_reached: "usage_limit", turn_cancelled: "cancelled",
  provider_error: "provider_error", provider_timeout: "provider_timeout", service_unavailable: "provider_error",
  busy: "busy", ai_paused: "ai_paused" };

function useMedia(media) {
  const [matches, setMatches] = useState(() => window.matchMedia?.(media).matches ?? false);
  useEffect(() => {
    const query = window.matchMedia?.(media);
    if (!query) return undefined;
    const update = () => setMatches(query.matches);
    query.addEventListener?.("change", update);
    return () => query.removeEventListener?.("change", update);
  }, [media]);
  return matches;
}

const activity = group => Date.parse(group.last_message_at ?? group.created_at) || 0;
const byActivity = list => [...list].sort((a, b) => activity(b) - activity(a));
const newestSeq = items => items.reduce((most, message) => (message.local ? most : Math.max(most, message.seq ?? 0)), 0);

export default function GroupChats({ accountId, companions, roster: characters, profileName, mobile, loading, error, onRetry,
  requested = null, onRequestHandled = () => {} }) {
  const compact = useMedia(COMPACT_LAYOUT);
  const single = useMedia(SINGLE_PANE) || mobile;
  const roster = useMemo(() => new Map(characters.map(character => [character.key, character])), [characters]);
  const [groups, setGroups] = useState(null);
  const [listError, setListError] = useState("");
  const [listReload, setListReload] = useState(0);
  const [selectedId, setSelectedId] = useState(null);
  const [threads, setThreads] = useState({});
  const [drafts, setDrafts] = useState({});
  const [held, setHeld] = useState({});          // replies waiting to be shown, per group
  const [sending, setSending] = useState({});
  const [notices, setNotices] = useState({});
  const [requestNotice, setRequestNotice] = useState("");   // a link to a room this account doesn't have
  const [search, setSearch] = useState("");
  const [infoChoice, setInfoChoice] = useState(null);
  const [dialog, setDialog] = useState(null);
  const [looks, setLooks] = useState(0);       // counts fresh looks at the server, so saved details reload too
  const groupsRef = useRef(groups);
  const threadsRef = useRef(threads);
  const heldRef = useRef(held);
  const sendingRef = useRef(sending);
  const accountRef = useRef(accountId);
  const loads = useRef(new Map());
  const catchUps = useRef(new Map());
  const listLook = useRef(null);
  const signals = useRef(null);
  const lookAgain = useRef(null);
  const listHeading = useRef(null);
  const threadHeading = useRef(null);
  const focusTarget = useRef(null);
  groupsRef.current = groups;
  threadsRef.current = threads;
  heldRef.current = held;
  sendingRef.current = sending;
  accountRef.current = accountId;

  useEffect(() => {
    const controller = new AbortController();
    setListError("");
    getGroups(accountId, controller.signal).then(list => setGroups(byActivity(list))).catch(failure => {
      if (failure.name !== "AbortError") setListError(failure.message || "Your groups couldn’t be loaded.");
    });
    return () => controller.abort();
  }, [accountId, listReload]);

  useEffect(() => () => {
    for (const controller of [...loads.current.values(), ...catchUps.current.values()]) controller.abort();
    listLook.current?.abort();
  }, []);

  // Another tab changed a group, or the page is being looked at again: ask the server what's new.
  useEffect(() => {
    const channel = groupSignals(accountId, id => lookAgain.current?.(id));
    signals.current = channel;
    const shown = () => { if (document.visibilityState === "visible") lookAgain.current?.(null); };
    document.addEventListener("visibilitychange", shown);
    return () => {
      document.removeEventListener("visibilitychange", shown);
      channel.close();
      signals.current = null;
    };
  }, [accountId]);

  const group = groups?.find(item => item.id === selectedId) ?? (single ? null : groups?.[0]) ?? null;
  const thread = group ? threads[group.id] : undefined;
  const members = useMemo(() => (group ? membersOf(group, roster) : []), [group, roster]);
  const threadOpen = single && Boolean(group);
  const infoOpen = !mobile && Boolean(group) && (infoChoice ?? !compact);
  const waitingHere = group ? held[group.id] ?? [] : [];

  // A link from Home (`?group=<id>`) opens that room once the account's own rooms have loaded, and only if it is
  // one of them. Either way the address loses it.
  useEffect(() => {
    if (!requested || !Array.isArray(groups)) return;
    onRequestHandled();
    if (groups.some(item => item.id === requested)) select(requested);
    else setRequestNotice("This group no longer exists. It may have been deleted.");
  }, [requested, groups]);

  const loadThread = useCallback(async id => {
    loads.current.get(id)?.abort();
    const controller = new AbortController();
    loads.current.set(id, controller);
    setThreads(previous => ({ ...previous, [id]: { items: [], ...previous[id], loaded: false, error: "" } }));
    try {
      const page = await getGroupMessages(accountId, id, { signal: controller.signal });
      setThreads(previous => {
        const sendingNow = (previous[id]?.items ?? []).filter(message => message.local);
        return { ...previous, [id]: { items: mergeMessages(sendingNow, page.items), nextCursor: page.next_cursor, loaded: true,
          error: "", epoch: page.epoch } };
      });
    } catch (failure) {
      if (failure.name === "AbortError") return;
      setThreads(previous => ({ ...previous, [id]: { ...previous[id], loaded: false, error: "Messages couldn’t be loaded." } }));
    }
  }, [accountId]);

  useEffect(() => {
    if (group && !threadsRef.current[group.id]) loadThread(group.id);
  }, [group?.id, loadThread]);

  const storeGroup = useCallback(next => {
    const before = groupsRef.current?.find(item => item.id === next.id);
    setGroups(previous => byActivity((previous ?? []).map(item => (item.id === next.id ? next : item))));
    if (before && before.epoch !== next.epoch) {
      setHeld(previous => ({ ...previous, [next.id]: [] }));
      loadThread(next.id);
    }
  }, [loadThread]);

  // A fresh list from the server. Rooms cleared somewhere else since are loaded again.
  const storeGroups = useCallback(list => {
    const before = new Map((groupsRef.current ?? []).map(item => [item.id, item]));
    setGroups(byActivity(list));
    for (const next of list) {
      if (before.has(next.id) && before.get(next.id).epoch !== next.epoch && threadsRef.current[next.id]) {
        setHeld(previous => ({ ...previous, [next.id]: [] }));
        loadThread(next.id);
      }
    }
  }, [loadThread]);

  // Messages the server has that this page hasn't shown, such as another tab's. The user's go straight in;
  // replies wait their turn like any others.
  function absorb(id, page) {
    const known = new Set([...(threadsRef.current[id]?.items ?? []), ...(heldRef.current[id] ?? [])].map(message => message.id));
    const replies = page.items.filter(message => message.sender !== "user" && !known.has(message.id));
    setThreads(previous => ({ ...previous, [id]: { ...previous[id], items: mergeMessages(previous[id]?.items ?? [],
      page.items.filter(message => message.sender === "user")) } }));
    if (!replies.length) return;
    heldRef.current = { ...heldRef.current, [id]: [...(heldRef.current[id] ?? []), ...replies] };
    setHeld(previous => ({ ...previous, [id]: [...(previous[id] ?? []), ...replies] }));
  }

  async function refreshList() {
    if (!groupsRef.current) return;      // still loading, or failed and waiting for Try again
    const account = accountRef.current;
    listLook.current?.abort();
    const controller = new AbortController();
    listLook.current = controller;
    try {
      const list = await getGroups(account, controller.signal);
      if (accountRef.current === account) storeGroups(list);
    } catch {
      // Kept as it was. The next look tries again.
    }
  }

  // Not while this page is sending there: its own reply brings everything back.
  async function catchUp(id) {
    if (!id || sendingRef.current[id] || !threadsRef.current[id]?.loaded) return;
    const account = accountRef.current;
    catchUps.current.get(id)?.abort();
    const controller = new AbortController();
    catchUps.current.set(id, controller);
    try {
      const [latest, page] = await Promise.all([getGroup(account, id, controller.signal),
        getGroupMessages(account, id, { signal: controller.signal })]);
      if (accountRef.current !== account || sendingRef.current[id]) return;
      absorb(id, page);
      storeGroup(latest);
    } catch {
      // Deleted, signed out or offline: the list shows what changed, and the next look tries again.
    } finally {
      if (catchUps.current.get(id) === controller) catchUps.current.delete(id);
    }
  }

  // `id` is the group another tab changed, or null when the page is shown again.
  lookAgain.current = id => {
    refreshList();
    if (group && (!id || id === group.id)) catchUp(group.id);
    setLooks(value => value + 1);
  };

  const notify = id => signals.current?.notify(id);
  function changed(next) {
    storeGroup(next);
    notify(next.id);
  }

  function reveal(id, count = Infinity) {
    const waiting = heldRef.current[id] ?? [];
    if (!waiting.length) return;
    const shown = waiting.slice(0, count);
    heldRef.current = { ...heldRef.current, [id]: waiting.slice(shown.length) };
    setHeld(previous => ({ ...previous, [id]: (previous[id] ?? []).filter(message => !shown.includes(message)) }));
    setThreads(previous => ({ ...previous, [id]: { ...previous[id], items: mergeMessages(previous[id]?.items ?? [], shown) } }));
  }

  // One held reply at a time, each a little after the last. A JoySide AI safety message is never held.
  const nextHeld = waitingHere[0];
  useEffect(() => {
    if (!group || !nextHeld) return undefined;
    const timer = setTimeout(() => reveal(group.id, 1), nextHeld.sender === "safety" ? 0 : replyDelay(nextHeld.seq));
    return () => clearTimeout(timer);
  }, [group?.id, nextHeld?.id]);

  // Replies being written that this page didn't ask for, such as another tab's or its own from before a
  // reload: check back until they are in, then show them like any others.
  const elsewhere = Boolean(group?.generating) && !sending[group?.id];
  useEffect(() => {
    if (!group || !elsewhere || !thread?.loaded) return undefined;
    const id = group.id;
    const controller = new AbortController();
    const timer = setTimeout(async () => {
      try {
        const [latest, page] = await Promise.all([getGroup(accountId, id, controller.signal),
          getGroupMessages(accountId, id, { signal: controller.signal })]);
        absorb(id, page);
        storeGroup(latest);
      } catch (failure) {
        if (failure.name === "AbortError") return;
        // Gone or signed out: stop waiting. Anything else: try again after the same pause.
        const current = groupsRef.current?.find(item => item.id === id);
        if (current) storeGroup({ ...current, generating: ![401, 404].includes(failure.status) });
      }
    }, recheckDelay());
    return () => { clearTimeout(timer); controller.abort(); };
  }, [group, elsewhere, thread?.loaded]);

  // Replies the user has now seen are marked read on the server, which keeps the unread counts.
  const shownSeq = newestSeq(thread?.items ?? []);
  useEffect(() => {
    if (!group || !thread?.loaded || nextHeld || !group.unread || shownSeq <= group.read_seq) return;
    if (typeof document !== "undefined" && document.visibilityState === "hidden") return;
    markGroupRead(accountId, group.id, shownSeq).then(storeGroup).catch(() => {});
  }, [group?.id, group?.unread, thread?.loaded, shownSeq, nextHeld?.id]);

  useLayoutEffect(() => {
    if (!single || dialog || !focusTarget.current) return;
    (focusTarget.current === "thread" ? threadHeading.current : listHeading.current)?.focus({ preventScroll: true });
    focusTarget.current = null;
  }, [single, threadOpen, dialog]);

  function select(id) {
    setRequestNotice("");
    if (group && group.id !== id) reveal(group.id);    // moving on shows whatever was waiting
    focusTarget.current = single ? (id ? "thread" : "list") : null;
    setSelectedId(id);
    // Catch up with other tabs: the rooms on the way back to the list, a room on opening it again.
    if (id === null) refreshList();
    else if (id !== group?.id) catchUp(id);
  }

  function setNotice(id, text) {
    setNotices(previous => ({ ...previous, [id]: text }));
  }

  function updateMessage(id, turnId, change) {
    setThreads(previous => ({ ...previous, [id]: { ...previous[id], items: (previous[id]?.items ?? []).map(message => (
      message.sender === "user" && message.turn_id === turnId ? { ...message, ...change } : message)) } }));
  }

  async function send(target, text, turnId = newTurnId()) {
    reveal(target.id);
    setNotice(target.id, "");
    const existing = threadsRef.current[target.id]?.items.find(message => message.sender === "user" && message.turn_id === turnId);
    if (existing) updateMessage(target.id, turnId, { status: "sending", failure: null });
    else {
      const local = { id: `local-${turnId}`, local: true, sender: "user", text, turn_id: turnId, status: "sending",
        created_at: new Date().toISOString(), mentions: [], not_asked: [] };
      setThreads(previous => ({ ...previous, [target.id]: { loaded: true, ...previous[target.id],
        items: [...(previous[target.id]?.items ?? []), local] } }));
      setDrafts(previous => ({ ...previous, [target.id]: "" }));
    }
    setSending(previous => ({ ...previous, [target.id]: true }));
    const latest = groupsRef.current?.find(item => item.id === target.id) ?? target;
    try {
      const result = await sendGroupMessage(accountId, target.id, { text, turn_id: turnId, epoch: latest.epoch, base_seq: latest.last_seq });
      const [mine, ...replies] = result.messages;
      setThreads(previous => ({ ...previous, [target.id]: { ...previous[target.id],
        items: mergeMessages(previous[target.id]?.items ?? [], result.replayed ? result.messages : [mine]) } }));
      if (!result.replayed) setHeld(previous => ({ ...previous, [target.id]: [...(previous[target.id] ?? []), ...replies] }));
      storeGroup(result.group);
    } catch (failure) {
      const code = failure.code ?? (failure.status ? "" : "network");
      if (failure.group) storeGroup(failure.group);
      if (code === "conversation_cleared" || code === "stale_turn" || NOT_STORED.has(code)) {
        if (existing) updateMessage(target.id, turnId, { status: "failed", failure: existing.failure });
        else {
          setThreads(previous => ({ ...previous, [target.id]: { ...previous[target.id],
            items: (previous[target.id]?.items ?? []).filter(message => message.turn_id !== turnId || !message.local) } }));
          setDrafts(previous => ({ ...previous, [target.id]: previous[target.id] || text }));
        }
        setNotice(target.id, sendErrorText(failure) || (code === "stale_turn" || code === "conversation_cleared"
          ? "This conversation changed somewhere else, so your message wasn’t sent." : failure.message));
        if (code === "conversation_cleared" || code === "stale_turn") loadThread(target.id);
      } else {
        updateMessage(target.id, turnId, { status: "failed", failure: FAILURE_OF[code] ?? code ?? "network" });
        if (code === "usage_limit_reached") setNotice(target.id, failure.message);
      }
    } finally {
      setSending(previous => ({ ...previous, [target.id]: false }));
      notify(target.id);
    }
  }

  async function olderMessages() {
    const id = group.id;
    const current = threads[id];
    setThreads(previous => ({ ...previous, [id]: { ...previous[id], loadingOlder: true } }));
    try {
      const page = await getGroupMessages(accountId, id, { cursor: current.nextCursor });
      setThreads(previous => ({ ...previous, [id]: { ...previous[id], items: mergeMessages(previous[id].items, page.items),
        nextCursor: page.next_cursor, loadingOlder: false } }));
    } catch {
      setThreads(previous => ({ ...previous, [id]: { ...previous[id], loadingOlder: false } }));
      setNotice(id, "Earlier messages couldn’t be loaded.");
    }
  }

  async function clear(body) {
    const result = await clearGroup(accountId, group.id, body);
    if (body.conversation) {
      setHeld(previous => ({ ...previous, [group.id]: [] }));
      setThreads(previous => ({ ...previous, [group.id]: { items: [], loaded: true, nextCursor: null, epoch: result.epoch } }));
    }
    changed(result);
  }

  async function remove() {
    await deleteGroup(accountId, group.id);
    const id = group.id;
    setGroups(previous => previous.filter(item => item.id !== id));
    notify(id);
    setDialog(null);
    focusTarget.current = single ? "list" : null;
    setSelectedId(null);
  }

  function created(next) {
    setGroups(previous => byActivity([next, ...(previous ?? []).filter(item => item.id !== next.id)]));
    notify(next.id);
    setDialog(null);
    focusTarget.current = single ? "thread" : null;
    setSelectedId(next.id);
  }

  function openDialog(type) {
    setDialog({ type });
  }

  const canCreate = companions.length >= 2 && Array.isArray(groups);
  const visible = (groups ?? []).filter(item => matchesSearch(item, search, roster));
  const infoProps = group && { accountId, group, members, profileName, looks, onGroup: changed, onForget: () => notify(group.id),
    onDialog: openDialog };

  let body;
  if (loading || error) {
    body = <div className="group-loading">{error ? <p role="alert">{error} <button className="text-button" onClick={onRetry}>Try again</button></p>
      : <p role="status">Finding your companions…</p>}</div>;
  } else if (listError) {
    body = <div className="group-loading"><p role="alert">{listError}{" "}
      <button className="text-button" onClick={() => setListReload(value => value + 1)}>Try again</button></p></div>;
  } else if (!groups) {
    body = <div className="group-loading"><p role="status">Opening your groups…</p></div>;
  } else {
    body = <div className="group-workspace" data-info={infoOpen ? "open" : undefined}>
      {!threadOpen && <nav className="group-sidebar" aria-label="Group rooms">
        <header className="group-sidebar-header">
          <h2 ref={listHeading} tabIndex={-1}>Rooms</h2>
          <button className="button primary group-new" onClick={() => openDialog("new")} disabled={!canCreate}>
            <Icon name="plus" size={16}/>New group</button>
        </header>
        <label className="group-search"><Icon name="search" size={16}/>
          <input type="search" aria-label="Search groups" placeholder="Search groups" value={search}
            onChange={event => setSearch(event.target.value)}/></label>
        {requestNotice && <p className="group-request-notice" role="status">{requestNotice}</p>}
        <ul>
          {visible.map(item => <li key={item.id}><button className="group-row" onClick={() => select(item.id)}
            aria-current={item.id === group?.id ? "true" : undefined}>
            <GroupArtwork group={item} accountId={accountId}/>
            <span className="group-row-text"><strong>{item.name}</strong><small>{previewText(item, roster)}</small></span>
            <span className="group-row-meta">
              {item.last_message_at && <time dateTime={item.last_message_at}>{formatChatTimestamp(item.last_message_at)}</time>}
              {item.unread > 0 && <span className="group-unread">{item.unread}<span className="sr-only"> unread</span></span>}
            </span>
          </button></li>)}
        </ul>
        {!visible.length && <p className="group-sidebar-empty">{search ? "No groups match your search."
          : "No groups yet. Start one with New group."}</p>}
      </nav>}
      {group ? <GroupThread key={group.id} accountId={accountId} group={group} members={members} roster={roster} thread={thread}
        draft={drafts[group.id] ?? ""} waiting={Boolean(sending[group.id]) || elsewhere} next={nextHeld} notice={notices[group.id]}
        mobile={mobile} infoOpen={infoOpen} headingRef={threadHeading}
        onBack={single ? () => select(null) : undefined} onInfo={() => (mobile ? openDialog("info") : setInfoChoice(!infoOpen))}
        onDraft={draft => setDrafts(previous => ({ ...previous, [group.id]: draft }))} onSend={text => send(group, text)}
        onRetry={message => send(group, message.text, message.turn_id)} onOlder={olderMessages}
        onReload={() => loadThread(group.id)} onMembers={() => openDialog("members")}/>
        : !single && <div className="group-thread-placeholder"><h2>No group open</h2><p>Start one with New group.</p></div>}
      {infoOpen && <aside className="group-info" id={`group-info-${group.id}`} aria-label="Group info">
        {compact && <button className="icon-button group-info-close" aria-label="Close group info"
          onClick={() => setInfoChoice(false)}><Icon name="close"/></button>}
        <GroupInfo {...infoProps}/>
      </aside>}
    </div>;
  }

  return <main className="screen-page group-chats" tabIndex={-1} data-thread-open={threadOpen || undefined}>
    <h1 className="sr-only">Group Chats</h1>
    {body}
    {dialog?.type === "new" && <NewGroupDialog accountId={accountId} companions={companions} roster={roster} onCreated={created}
      onClose={() => setDialog(null)}/>}
    {group && dialog?.type === "info" && <Dialog title="Group info" className="group-dialog group-info-dialog" onClose={() => setDialog(null)}>
      <GroupInfo {...infoProps}/></Dialog>}
    {group && dialog?.type === "edit" && <EditGroupDialog accountId={accountId} group={group} onGroup={changed} onClose={() => setDialog(null)}/>}
    {group && dialog?.type === "members" && <MembersDialog accountId={accountId} group={group} members={members} companions={companions}
      roster={roster} onGroup={changed} onClose={() => setDialog(null)}/>}
    {group && dialog?.type === "clear" && <ClearDialog group={group} onClear={clear} onClose={() => setDialog(null)}/>}
    {group && dialog?.type === "delete" && <DeleteDialog group={group} onDelete={remove} onClose={() => setDialog(null)}/>}
  </main>;
}
