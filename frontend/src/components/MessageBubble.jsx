import { useEffect, useRef, useState } from "react";
import { Icon, Portrait, Waveform } from "./Ui";
import { formatDuration } from "../lib/state";
export function AudioPlayer({ src, speed = "1" }) {
  const audio = useRef(null);
  const [playing, setPlaying] = useState(false);
  const [duration, setDuration] = useState(0);
  const [elapsed, setElapsed] = useState(0);
  const [error, setError] = useState("");
  useEffect(() => { if (audio.current) audio.current.playbackRate = Number(speed); }, [speed]);
  async function toggle() { try { if (playing) audio.current.pause(); else await audio.current.play(); } catch { setError("This audio couldn’t be played. You can read the text below."); } }
  return <div className="audio-player"><audio ref={audio} src={src} preload="metadata" onLoadedMetadata={() => setDuration(audio.current.duration)} onTimeUpdate={() => setElapsed(audio.current.currentTime)} onPlay={() => setPlaying(true)} onPause={() => setPlaying(false)} onEnded={() => setPlaying(false)} onError={() => setError("Audio is unavailable. The message text is still here.")}/><button type="button" className="audio-play" aria-label={playing ? "Pause voice note" : "Play voice note"} onClick={toggle}><Icon name={playing ? "pause" : "play"} size={19}/></button><div className="audio-track"><Waveform animated={playing}/><input aria-label="Voice note progress" type="range" min="0" max={Number.isFinite(duration) && duration > 0 ? duration : 1} step="0.1" value={elapsed} onChange={e => { audio.current.currentTime = Number(e.target.value); setElapsed(Number(e.target.value)); }}/></div><span className="audio-time">{formatDuration(playing ? elapsed : duration)}</span>{error && <p className="audio-error" role="alert">{error}</p>}</div>;
}
export default function MessageBubble({ message, persona, speed }) {
  const { from, text, audio, crisis, createdAt } = message;
  if (from === "system") return <p className="notice" role={message.error ? "alert" : undefined}><Icon name="info" size={13}/>{text}</p>;
  const time = createdAt ? new Date(createdAt).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }) : "";
  return <article className={`message-row ${from}`}>{from === "bot" && <Portrait persona={persona.key} className="message-avatar"/>}<div className="message-content"><div className={`bubble ${from} ${crisis ? "crisis" : ""}`}>{audio ? <><AudioPlayer src={`data:audio/mpeg;base64,${audio}`} speed={speed}/><details><summary>Read the message</summary><p>{text}</p></details></> : <p>{text}</p>}</div><div className="message-meta"><time>{time}</time>{from === "me" && <span className="message-checks" aria-label="Sent"><Icon name="check" size={13}/><Icon name="check" size={13}/></span>}</div></div></article>;
}
