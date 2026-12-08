import { Fragment, useEffect, useRef, useState } from "react";
import MessageBubble from "./MessageBubble";
import VoiceRecorder from "./VoiceRecorder";
import { formatChatTimestamp } from "../lib/state";
import { Icon, Portrait } from "./Ui";

export default function ChatWindow({ persona, messages, threads = [], selectedId, busy, typing, mobile, onBack,
  onSend, onRecorded, onInfo, onThread, voiceReplies, onVoiceReplies, speed }) {
  const [input, setInput] = useState("");
  const [recording, setRecording] = useState(false);
  const messageList = useRef(null);
  const title = useRef(null);
  const voiceButton = useRef(null);
  const restoreVoiceFocus = useRef(false);
  const history = threads.filter(thread => thread.firstMessage || thread.chat.id === selectedId);

  useEffect(() => {
    const list = messageList.current;
    list.scrollTop = list.scrollHeight;
  }, [messages, typing]);
  useEffect(() => {
    if (mobile) title.current?.focus({ preventScroll: true });
  }, [mobile]);
  useEffect(() => {
    if (!recording && restoreVoiceFocus.current) {
      voiceButton.current?.focus();
      restoreVoiceFocus.current = false;
    }
  }, [recording]);

  function submit(event) {
    event.preventDefault();
    const text = input.trim();
    if (!text || busy) return;
    onSend(text);
    setInput("");
  }

  function closeRecorder() {
    restoreVoiceFocus.current = true;
    setRecording(false);
  }

  let previousDay;
  return <main className="chat-screen">
    <header className="chat-header">
      <div className="chat-header-main">
        {mobile && <button className="icon-button chat-back" aria-label="Back to companions" onClick={onBack}><Icon name="back" size={23}/></button>}
        <Portrait image={persona.image}/>
        <div className="chat-heading">
          <h1 ref={title} tabIndex={-1}>{persona.name}</h1>
          <p>{persona.role} <span>· AI companion</span></p>
        </div>
        <div className="chat-header-actions">
          {persona.voice_enabled && <button className="icon-button voice-replies" aria-label="Occasional voice replies" title="Occasional voice replies"
            aria-pressed={voiceReplies} onClick={onVoiceReplies}><Icon name={voiceReplies ? "volume" : "volume-off"} size={20}/></button>}
          <button className="icon-button" aria-label="About this companion" title="About this companion" onClick={onInfo}><Icon name="info" size={20}/></button>
        </div>
      </div>
      {history.length > 1 && <label className="chat-history"><span>Conversation</span><select value={selectedId} onChange={event => onThread(event.target.value)}>
        {history.map(({ chat, firstMessage, timestamp }, index) => <option key={chat.id} value={chat.id}>
          {index === 0 ? "Latest chat" : formatChatTimestamp(timestamp) || "Earlier chat"}{firstMessage && ` · ${firstMessage.text.slice(0, 65)}`}
        </option>)}
      </select></label>}
    </header>
    <div className="messages" ref={messageList} role="log" aria-label="Conversation messages" aria-live="polite" tabIndex={0}>
      {messages.map(entry => {
        const day = entry.from !== "system" && formatChatTimestamp(entry.createdAt, { dayOnly: true });
        const dayChanged = day && day !== previousDay;
        if (day) previousDay = day;
        return <Fragment key={entry.id}>
          {dayChanged && <div className="conversation-date">{day}</div>}
          <MessageBubble message={entry} persona={persona} speed={speed}/>
        </Fragment>;
      })}
      {typing && <div className="message-row bot"><Portrait image={persona.image} className="message-avatar"/><div className="typing-bubble" role="status" aria-label="Your companion is typing"><i/><i/><i/></div></div>}
    </div>
    <div className="composer-area">
      {recording ? <VoiceRecorder onCancel={closeRecorder} onRecorded={blob => { closeRecorder(); onRecorded(blob); }} busy={busy}/>
        : <form className="composer" onSubmit={submit}>
          <label className="sr-only" htmlFor="chat-message">Your message</label>
          <input id="chat-message" value={input} onChange={event => setInput(event.target.value)} placeholder="Type a message…" autoComplete="off" maxLength={12000}/>
          <button type="button" ref={voiceButton} className="icon-button mic-button" aria-label="Record a voice message" title="Record a voice message" disabled={busy} onClick={() => setRecording(true)}><Icon name="mic" size={21}/></button>
          <button className="send-button" aria-label="Send message" disabled={busy || !input.trim()}><Icon name="send" size={20}/></button>
        </form>}
      <p className="composer-disclaimer">A thoughtful AI companion. Not a substitute for professional care.</p>
    </div>
  </main>;
}
