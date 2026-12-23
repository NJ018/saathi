import { useEffect, useRef, useState } from "react";
import { Icon, Waveform } from "./Ui";
import { formatDuration } from "../lib/state";

export default function AudioPlayer({ src, blob, seconds = 0, speed = "1", volume = 1, muted = false, autoPlay = false,
  label = "voice note", onPlayback, onPlayingChange }) {
  const audio = useRef(null);
  const [objectUrl, setObjectUrl] = useState("");
  const [playing, setPlaying] = useState(false);
  const [duration, setDuration] = useState(0);
  const [elapsed, setElapsed] = useState(0);
  const [error, setError] = useState("");
  const source = blob ? objectUrl : src;
  const length = duration || seconds;
  const progress = length > 0 ? Math.min(1, elapsed / length) : 0;

  useEffect(() => {
    if (!blob) return;
    const url = URL.createObjectURL(blob);
    setObjectUrl(url);
    return () => URL.revokeObjectURL(url);
  }, [blob]);

  useEffect(() => {
    if (audio.current) {
      audio.current.playbackRate = Number(speed);
      audio.current.volume = volume;
    }
  }, [speed, volume, source]);

  useEffect(() => {
    const player = audio.current;
    return () => { if (player && !player.paused) player.pause(); };
  }, []);

  async function toggle() {
    const player = audio.current;
    setError("");
    try {
      if (!player.paused) player.pause();
      else {
        if (player.ended) player.currentTime = 0;
        await player.play();
      }
    } catch {
      setError("Playback is unavailable. You can try again.");
    }
  }

  function updateDuration(event) {
    const mediaLength = event.currentTarget.duration;
    if (Number.isFinite(mediaLength)) setDuration(mediaLength);
  }

  function seek(event) {
    const position = Number(event.target.value);
    audio.current.currentTime = position;
    setElapsed(position);
  }

  return <div className="audio-player">
    <audio ref={audio} src={source || undefined} preload="metadata" muted={muted} autoPlay={autoPlay} onDurationChange={updateDuration}
      onTimeUpdate={event => setElapsed(event.currentTarget.currentTime)}
      onPlay={event => { onPlayback?.(event.currentTarget); setPlaying(true); }}
      onPlaying={event => onPlayingChange?.(true, event.currentTarget)}
      onWaiting={event => onPlayingChange?.(false, event.currentTarget)}
      onPause={event => { setPlaying(false); onPlayingChange?.(false, event.currentTarget); }}
      onEnded={event => { setPlaying(false); onPlayingChange?.(false, event.currentTarget); }}
      onError={event => {
        setPlaying(false);
        onPlayingChange?.(false, event.currentTarget);
        setError("Playback is unavailable. You can try again.");
      }}/>
    <button type="button" className="audio-play" aria-label={`${playing ? "Pause" : "Play"} ${label}`} onClick={toggle} disabled={!source}>
      <Icon name={playing ? "pause" : "play"} size={20}/>
    </button>
    <div className="audio-track" style={{ "--audio-progress": `${progress * 100}%` }}>
      <Waveform animated={playing}/>
      <input aria-label={`${label[0].toUpperCase()}${label.slice(1)} progress`} aria-valuetext={`${formatDuration(elapsed)} of ${formatDuration(length)}`}
        type="range" min="0" max={length || 1} step="0.1" value={Math.min(elapsed, length)} disabled={!length} onChange={seek}/>
    </div>
    <span className="audio-time">{formatDuration(playing || elapsed > 0 ? elapsed : length)}</span>
    {error && <p className="audio-error" role="alert">{error}</p>}
  </div>;
}
