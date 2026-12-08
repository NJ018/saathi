import { useEffect, useRef, useState } from "react";
import { Icon } from "./Ui";
import { AudioPlayer } from "./MessageBubble";
import { formatDuration } from "../lib/state";

export default function VoiceRecorder({ onCancel, onRecorded, busy }) {
  const recorder = useRef(null);
  const stream = useRef(null);
  const mounted = useRef(true);
  const discarded = useRef(false);
  const stopping = useRef(null);
  const startedAt = useRef(0);
  const requesting = useRef(false);
  const startButton = useRef(null);
  const [status, setStatus] = useState("idle");
  const [seconds, setSeconds] = useState(0);
  const [blob, setBlob] = useState(null);
  const [preview, setPreview] = useState("");
  const [error, setError] = useState("");

  function releaseMicrophone() {
    stream.current?.getTracks().forEach(track => track.stop());
    stream.current = null;
  }

  function discard() {
    discarded.current = true;
    if (recorder.current?.state === "recording") recorder.current.stop();
    releaseMicrophone();
  }

  useEffect(() => {
    mounted.current = true;
    startButton.current?.focus();
    return () => {
      mounted.current = false;
      discard();
    };
  }, []);
  useEffect(() => {
    if (!blob) return;
    const url = URL.createObjectURL(blob);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [blob]);
  useEffect(() => {
    if (status !== "recording") return;
    const timer = setInterval(() => setSeconds((Date.now() - startedAt.current) / 1000), 250);
    return () => clearInterval(timer);
  }, [status]);

  async function start() {
    if (requesting.current || status === "recording") return;
    requesting.current = true;
    discarded.current = false;
    setError("");
    setStatus("requesting");
    setBlob(null);
    setPreview("");
    try {
      if (!navigator.mediaDevices?.getUserMedia || !globalThis.MediaRecorder) throw new Error("Recording isn’t supported in this browser. Try a recent browser on localhost or HTTPS.");
      const media = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (!mounted.current || discarded.current) {
        media.getTracks().forEach(track => track.stop());
        return;
      }
      stream.current = media;
      const rec = new MediaRecorder(media);
      const chunks = [];
      rec.ondataavailable = event => { if (event.data.size) chunks.push(event.data); };
      rec.onstop = () => {
        if (recorder.current !== rec) return;
        releaseMicrophone();
        const result = new Blob(chunks, { type: rec.mimeType || "audio/webm" });
        if (mounted.current && !discarded.current) { setBlob(result); setStatus("recorded"); }
        stopping.current?.(result);
        stopping.current = null;
      };
      rec.onerror = () => {
        if (recorder.current !== rec) return;
        releaseMicrophone();
        if (mounted.current) { setError("The recording stopped unexpectedly. Please try again."); setStatus("idle"); }
        stopping.current?.(null);
        stopping.current = null;
      };
      recorder.current = rec;
      rec.start();
      startedAt.current = Date.now();
      setSeconds(0);
      setStatus("recording");
    } catch (issue) {
      releaseMicrophone();
      if (mounted.current) {
        setStatus("idle");
        setError(issue.name === "NotAllowedError" ? "Microphone access was denied. Allow it in your browser, then try again." : issue.message || "Your microphone couldn’t be opened.");
      }
    } finally { requesting.current = false; }
  }

  function stop() {
    if (recorder.current?.state !== "recording") return Promise.resolve(null);
    setSeconds((Date.now() - startedAt.current) / 1000);
    setStatus("stopping");
    return new Promise(resolve => {
      stopping.current = resolve;
      recorder.current.stop();
    });
  }

  async function send() {
    const recording = status === "recording" ? await stop() : blob;
    if (!mounted.current || discarded.current) return;
    if (!recording?.size) setError("Record a little message first.");
    else onRecorded(recording);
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
    {ready && preview && <div className="recording-preview"><AudioPlayer src={preview}/><button className="text-button" onClick={start}>Record again</button></div>}
    {error && <p className="recording-error" role="alert">{error}</p>}
    <div className="recording-actions">
      <button className="button soft small" onClick={() => { discard(); onCancel(); }}>Cancel</button>
      {active && <button className="button soft small" onClick={stop}>Stop &amp; preview</button>}
      {active || ready ? <button className="button primary small" onClick={send} disabled={busy}><Icon name="send" size={16}/>Send recording</button>
        : <button className="button primary small" ref={startButton} disabled={status !== "idle" || busy} onClick={start}><Icon name="mic" size={17}/>Start recording</button>}
    </div>
  </section>;
}
