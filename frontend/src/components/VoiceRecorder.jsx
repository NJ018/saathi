import { useEffect, useRef, useState } from "react";
import { Icon } from "./Ui";
import AudioPlayer from "./AudioPlayer";
import { formatDuration } from "../lib/state";
import useVoiceCapture from "../lib/useVoiceCapture";

export default function VoiceRecorder({ onCancel, onRecorded, onPlayback, busy }) {
  const { status, seconds, recording, error, start, stop, discard } = useVoiceCapture();
  const startButton = useRef(null);
  const [emptyError, setEmptyError] = useState("");
  useEffect(() => { startButton.current?.focus(); }, []);

  function begin() {
    setEmptyError("");
    start();
  }

  async function send() {
    const result = status === "recording" ? await stop() : recording;
    if (!result) return;
    if (!result.blob.size) setEmptyError("Record a little message first.");
    else onRecorded(result.blob, result.seconds);
  }

  const active = status === "recording";
  const ready = status === "recorded";
  return <section className="voice-recorder" aria-label="Voice message recorder">
    <div className="recording-info">
      <span className={`recording-status${active ? " recording" : ""}`} role="status"><i/>
        {active ? "Recording…" : ready ? "Ready to send" : status === "requesting" ? "Waiting for microphone…" : status === "stopping" ? "Preparing preview…" : "Voice message"}
      </span>
      <span className="recording-timer">{formatDuration(seconds)}</span>
    </div>
    {ready && recording && <div className="recording-preview"><AudioPlayer blob={recording.blob} seconds={recording.seconds} onPlayback={onPlayback}/><button className="text-button" onClick={begin}>Record again</button></div>}
    {(error || emptyError) && <p className="recording-error" role="alert">{error || emptyError}</p>}
    <div className="recording-actions">
      <button className="button soft small" onClick={() => { discard(); onCancel(); }}>Cancel</button>
      {active && <button className="button soft small" onClick={stop}>Stop &amp; preview</button>}
      {active || ready ? <button className="button primary small" onClick={send} disabled={busy}><Icon name="send" size={16}/>Send recording</button>
        : <button className="button primary small" ref={startButton} disabled={status !== "idle" || busy} onClick={begin}><Icon name="mic" size={17}/>Start recording</button>}
    </div>
  </section>;
}
