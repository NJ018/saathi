import AudioPlayer from "./AudioPlayer";
import { Icon, Portrait } from "./Ui";

export default function MessageBubble({ message, persona, speed, grouped, animate, recording, onPlayback }) {
  const { from, text, audio, voice, crisis, createdAt } = message;
  if (from === "system") return <p className="notice" role={message.error ? "alert" : undefined}><Icon name="info" size={14}/>{text}</p>;

  const time = createdAt == null ? null : new Date(createdAt);
  const hasTime = time && Number.isFinite(time.getTime());
  const hasAudio = Boolean(audio || recording);
  const isVoice = hasAudio || voice;
  const label = from === "me" ? "You" : persona.name;

  return <article className={`message-row ${from}${grouped ? " message-grouped" : ""}${animate ? " message-new" : ""}`} aria-label={label}>
    {from === "bot" && <div className="message-avatar-slot">{!grouped && <Portrait image={persona.image} className="message-avatar"/>}</div>}
    <div className={`bubble ${from}${crisis ? " crisis" : ""}${isVoice ? " voice-bubble" : ""}`}>
      {isVoice && <span className="voice-bubble-label"><Icon name="mic" size={13}/>Voice note</span>}
      {hasAudio ? <>
        <AudioPlayer src={audio ? `data:audio/mpeg;base64,${audio}` : undefined} blob={recording?.blob}
          seconds={recording?.seconds} speed={speed} onPlayback={onPlayback}/>
        <details><summary>Read transcript</summary><p className="bubble-text">{text}</p></details>
      </> : <p className="bubble-text">{text}</p>}
      {hasTime && <time className="bubble-time" dateTime={time.toISOString()}>{time.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}</time>}
    </div>
  </article>;
}
