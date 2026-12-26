import { Fragment, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import MessageBubble from "./MessageBubble";
import ScreenLink from "./ScreenLink";
import VoiceRecorder from "./VoiceRecorder";
import { formatChatTimestamp } from "../lib/state";
import { SLOW_REPLY_MS } from "../lib/turns";
import { Icon, Portrait } from "./Ui";

const groupWindow = 5 * 60 * 1000;
const latestThreshold = 72;

export default function ChatWindow({ persona, messages, threads = [], selectedId, busy, responsePending, responseWaiting, sentRecordings,
  mobile, onBack, onSend, onRecorded, onInfo, onThread, onCancel, onRetry, onDiscard, voiceReplies, onVoiceReplies, speed, navigate, gameSearch,
  onKeep, onManageMemory, focusMessageId, onFocused }) {
  const [input, setInput] = useState("");
  const [recording, setRecording] = useState(false);
  const [atLatest, setAtLatest] = useState(true);
  const messageList = useRef(null);
  const followsLatest = useRef(true);
  const [initialMessages] = useState(() => new Set(messages.map(message => message.id)));
  const title = useRef(null);
  const textarea = useRef(null);
  const voiceButton = useRef(null);
  const restoreVoiceFocus = useRef(false);
  const activeAudio = useRef(null);
  const history = threads.filter(thread => thread.firstMessage || thread.chat.id === selectedId);
  const responseStatus = responseWaiting ? "Waiting for your connection…"
    : responsePending === "voice" ? "Working on your voice note…" : `${persona.name} is typing…`;
  const [slow, setSlow] = useState(false);
  const actions = useRef({});
  useLayoutEffect(() => { actions.current = { onRetry, onDiscard, onKeep, onManageMemory }; });
  const retry = useCallback(message => actions.current.onRetry?.(message), []);
  const discard = useCallback(message => actions.current.onDiscard?.(message), []);
  const keep = useCallback(message => actions.current.onKeep?.(message), []);
  const manageMemory = useCallback(() => actions.current.onManageMemory?.(), []);
  const canKeep = Boolean(onKeep);
  const canManage = Boolean(onManageMemory);

  useEffect(() => {
    setSlow(false);
    if (!responsePending || responseWaiting) return;
    const timer = setTimeout(() => setSlow(true), SLOW_REPLY_MS);
    return () => clearTimeout(timer);
  }, [responsePending, responseWaiting]);

  function stickToLatest() {
    const list = messageList.current;
    if (list && followsLatest.current) list.scrollTop = list.scrollHeight;
  }

  useLayoutEffect(stickToLatest, [messages, responsePending, recording]);
  // A message opened from a kept moment: show it instead of the latest one, once.
  useLayoutEffect(() => {
    if (!focusMessageId) return;
    const row = [...(messageList.current?.querySelectorAll("[data-message-id]") ?? [])].find(item => item.dataset.messageId === focusMessageId);
    onFocused?.();
    if (!row) return;
    followsLatest.current = false;
    setAtLatest(false);
    row.setAttribute("tabindex", "-1");
    row.classList.add("message-found");
    row.scrollIntoView?.({ block: "center" });
    // After the page has taken focus for the new screen (AppLayout).
    setTimeout(() => { if (row.isConnected) row.focus({ preventScroll: true }); }, 0);
  }, [focusMessageId, onFocused]);
  useLayoutEffect(() => {
    const field = textarea.current;
    if (!field) return;
    field.style.height = "auto";
    field.style.height = `${field.scrollHeight}px`;
    stickToLatest();
  }, [input, recording]);

  useEffect(() => {
    if (mobile) title.current?.focus({ preventScroll: true });
  }, [mobile]);
  useEffect(() => {
    if (!recording && restoreVoiceFocus.current) {
      voiceButton.current?.focus({ preventScroll: true });
      restoreVoiceFocus.current = false;
    }
  }, [recording]);

  function trackScroll(event) {
    const { scrollTop, scrollHeight, clientHeight } = event.currentTarget;
    followsLatest.current = scrollHeight - scrollTop - clientHeight <= latestThreshold;
    setAtLatest(followsLatest.current);
  }

  function jumpToLatest() {
    followsLatest.current = true;
    messageList.current.scrollTop = messageList.current.scrollHeight;
    messageList.current.focus({ preventScroll: true });
    setAtLatest(true);
  }

  function sendText() {
    const text = input.trim();
    if (!text || busy) return;
    // Refused (another tab changed a chat setting): the text stays to send again.
    if (onSend(text) === false) return;
    followsLatest.current = true;
    setAtLatest(true);
    setInput("");
  }

  function keyboardSend(event) {
    if (mobile || event.key !== "Enter" || event.shiftKey || event.nativeEvent.isComposing || event.keyCode === 229) return;
    event.preventDefault();
    sendText();
  }

  function closeRecorder() {
    restoreVoiceFocus.current = true;
    setRecording(false);
  }

  const playAudio = useCallback(player => {
    if (activeAudio.current && activeAudio.current !== player && !activeAudio.current.paused) activeAudio.current.pause();
    activeAudio.current = player;
  }, []);

  const bubbles = useMemo(() => {
    let previousDay;
    let previousMessage;
    return messages.map(entry => {
      const day = entry.from === "system" ? "" : formatChatTimestamp(entry.createdAt, { dayOnly: true });
      const dayChanged = day && day !== previousDay;
      const gap = new Date(entry.createdAt).getTime() - new Date(previousMessage?.createdAt).getTime();
      const grouped = !dayChanged && entry.from === previousMessage?.from && gap >= 0 && gap <= groupWindow
        && Boolean(entry.crisis) === Boolean(previousMessage?.crisis);
      if (day) previousDay = day;
      previousMessage = entry.from === "system" ? null : entry;
      return <Fragment key={entry.id}>
        {dayChanged && <div className="conversation-date"><span>{day}</span></div>}
        <MessageBubble message={entry} persona={persona} speed={speed} grouped={grouped}
          animate={!initialMessages.has(entry.id)} recording={sentRecordings?.get(entry.id)} onPlayback={playAudio}
          busy={busy} onRetry={retry} onDiscard={discard} onKeep={canKeep ? keep : undefined} onManageMemory={canManage ? manageMemory : undefined}/>
      </Fragment>;
    });
  }, [messages, persona, speed, initialMessages, sentRecordings, playAudio, busy, retry, discard, canKeep, keep, canManage, manageMemory]);

  return <main className="chat-screen">
    <header className="chat-header">
      <div className="chat-header-main">
        {mobile && <button className="icon-button chat-back" aria-label="Back to companions" onClick={onBack}><Icon name="back" size={22}/></button>}
        <Portrait image={persona.image}/>
        <div className="chat-heading">
          <h1 ref={title} tabIndex={-1}>{persona.name}</h1>
          <p>{persona.role} <span>· AI companion</span></p>
        </div>
        <div className="chat-header-actions">
          <ScreenLink className="chat-play" to="play-together" search={gameSearch} navigate={navigate} aria-label={`Play games with ${persona.name}`} title={`Play games with ${persona.name}`}>
            <Icon name="gamepad" size={19}/><span>Play</span>
          </ScreenLink>
          {persona.voice_enabled && <button className="icon-button voice-replies" aria-label="Occasional voice replies" title="Occasional voice replies"
            aria-pressed={voiceReplies} onClick={onVoiceReplies}><Icon name={voiceReplies ? "volume" : "volume-off"} size={19}/></button>}
          <button className="icon-button" aria-label="About this companion" title="About this companion" aria-haspopup="dialog" onClick={onInfo}><Icon name="info" size={20}/></button>
        </div>
      </div>
      {history.length > 1 && <label className="chat-history"><span>Conversation</span><select value={selectedId} onChange={event => onThread(event.target.value)}>
        {history.map(({ chat, firstMessage, timestamp }, index) => <option key={chat.id} value={chat.id}>
          {index === 0 ? "Latest chat" : formatChatTimestamp(timestamp) || "Earlier chat"}{firstMessage && ` · ${firstMessage.text.slice(0, 65)}`}
        </option>)}
      </select></label>}
    </header>
    <div className="chat-message-area">
      <div className="messages" ref={messageList} onScroll={trackScroll} role="log" aria-label="Conversation messages" tabIndex={0}>
        <div className="message-flow">
          {bubbles}
          {responsePending && <div className="message-row bot typing-row">
            <div className="message-avatar-slot"><Portrait image={persona.image} className="message-avatar"/></div>
            <div className="typing-stack">
              <div className="typing-bubble" role="status" aria-label={responseStatus}>
                <span className="typing-dots" aria-hidden="true"><i/><i/><i/></span>
                <span>{responseStatus}</span>
              </div>
              <div className="typing-actions">
                {slow && <span>Taking longer than usual.</span>}
                {onCancel && <button type="button" className="text-button" onClick={onCancel}>Stop waiting</button>}
              </div>
            </div>
          </div>}
        </div>
      </div>
      {!atLatest && <button className="jump-to-latest" onClick={jumpToLatest}><Icon name="down" size={17}/>Jump to latest</button>}
    </div>
    <div className="composer-area">
      {recording ? <VoiceRecorder onCancel={closeRecorder} onPlayback={playAudio} onRecorded={(blob, seconds) => {
        followsLatest.current = true;
        setAtLatest(true);
        closeRecorder();
        onRecorded(blob, seconds);
      }} busy={busy}/>
        : <form className="composer" onSubmit={event => { event.preventDefault(); sendText(); }}>
          <button type="button" ref={voiceButton} className="icon-button mic-button" aria-label="Record a voice message" title="Record a voice message" disabled={busy} onClick={() => setRecording(true)}><Icon name="mic" size={21}/></button>
          <label className="sr-only" htmlFor="chat-message">Your message</label>
          <textarea id="chat-message" ref={textarea} rows={1} value={input} onChange={event => setInput(event.target.value)} onKeyDown={keyboardSend}
            placeholder={`Message ${persona.name}…`} autoComplete="off" maxLength={12000}/>
          <button className="send-button" aria-label="Send message" disabled={busy || !input.trim()}><Icon name="send" size={19}/></button>
        </form>}
      <p className="composer-disclaimer">A thoughtful AI companion. Not a substitute for professional care.</p>
    </div>
  </main>;
}
