import AudioPlayer from "./AudioPlayer";
import { keepable } from "../lib/scrapbook/moments";
import { Icon, Portrait } from "./Ui";

// `onKeep` is given only in saved chats; `onManageMemory` opens the companion's saved details, offered under a
// reply to a request to forget something.
export default function MessageBubble({ message, persona, speed, grouped, animate, recording, onPlayback, busy, onRetry, onDiscard,
  onKeep, onManageMemory }) {
  const { from, text, audio, voice, crisis, createdAt, status, failure } = message;
  if (from === "system") return <p className="notice" role={message.error ? "alert" : undefined}><Icon name="info" size={14}/>{text}</p>;

  const time = createdAt == null ? null : new Date(createdAt);
  const hasTime = time && Number.isFinite(time.getTime());
  const hasAudio = Boolean(audio || recording);
  const isVoice = hasAudio || voice;
  const label = from === "me" ? "You" : persona.name;
  const sending = status === "sending";
  const failed = status === "failed";
  // A voice note has no transcript until the server answers.
  const transcript = sending || failed ? null : text;
  const canKeep = Boolean(onKeep) && keepable(message);
  const memoryLink = from === "bot" && message.forgetRequest && onManageMemory;

  const bubble = <div className={`bubble ${from}${crisis ? " crisis" : ""}${isVoice ? " voice-bubble" : ""}${sending ? " sending" : ""}${failed ? " failed" : ""}`}>
    {isVoice && <span className="voice-bubble-label"><Icon name="mic" size={13}/>Voice note</span>}
    {hasAudio ? <>
      <AudioPlayer src={audio ? `data:audio/mpeg;base64,${audio}` : undefined} blob={recording?.blob}
        seconds={recording?.seconds} speed={speed} onPlayback={onPlayback}/>
      {transcript != null && <details><summary>Read transcript</summary><p className="bubble-text">{transcript}</p></details>}
    </> : <p className="bubble-text">{text}</p>}
    {hasTime && <time className="bubble-time" dateTime={time.toISOString()}>{time.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}</time>}
  </div>;

  return <article className={`message-row ${from}${grouped ? " message-grouped" : ""}${animate ? " message-new" : ""}${status ? " message-status" : ""}`}
    aria-label={label} data-message-id={message.id}>
    {from === "bot" && <div className="message-avatar-slot">{!grouped && <Portrait image={persona.image} className="message-avatar"/>}</div>}
    {memoryLink ? <div className="message-stack">{bubble}
      <button type="button" className="text-button message-memory-link" onClick={onManageMemory}>Manage what {persona.name} keeps</button></div> : bubble}
    {canKeep && <button type="button" className="icon-button message-keep" aria-label="Keep this moment" title="Keep this moment"
      onClick={() => onKeep(message)}><Icon name="bookmark" size={15}/></button>}
    {failed && <div className="message-failure">
      <p role="alert"><Icon name="info" size={13}/>{failure?.text || "This message wasn’t sent."}</p>
      <div className="message-failure-actions">
        {failure?.retryable && onRetry && <button type="button" className="text-button" disabled={busy}
          onClick={() => onRetry(message)}>{failure.restart ? "Start fresh" : "Retry"}</button>}
        {onDiscard && <button type="button" className="text-button" onClick={() => onDiscard(message)}>Remove</button>}
      </div>
    </div>}
  </article>;
}
