import { useEffect, useRef, useState } from "react";
import { Icon, Portrait, Waveform } from "./Ui";
import { AudioPlayer } from "./MessageBubble";
import { formatDuration, PERSONA_DETAILS } from "../lib/state";

export default function VoiceRecorder({ persona, onCancel, onRecorded, busy }) {
  const recorder = useRef(null);
  const stream = useRef(null);
  const mounted = useRef(true);
  const discarded = useRef(false);
  const stopping = useRef(null);
  const startedAt = useRef(0);
  const requesting = useRef(false);
  const [status, setStatus] = useState("idle");
  const [seconds, setSeconds] = useState(0);
  const [blob, setBlob] = useState(null);
  const [preview, setPreview] = useState("");
  const [error, setError] = useState("");
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; discarded.current = true; if (recorder.current?.state === "recording") recorder.current.stop(); stream.current?.getTracks().forEach(track => track.stop()); }; }, []);
  useEffect(() => { if (!blob) return; const url = URL.createObjectURL(blob); setPreview(url); return () => URL.revokeObjectURL(url); }, [blob]);
  useEffect(() => { if (status !== "recording") return; const timer = setInterval(() => setSeconds((Date.now() - startedAt.current) / 1000), 250); return () => clearInterval(timer); }, [status]);
  async function start() {
    if (requesting.current || status === "recording") return;
    requesting.current = true; setError(""); setStatus("requesting"); setBlob(null);
    try {
      if (!navigator.mediaDevices?.getUserMedia || !globalThis.MediaRecorder) throw new Error("Recording isn’t supported in this browser. Try a recent browser on localhost or HTTPS.");
      const media = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (!mounted.current) { media.getTracks().forEach(track => track.stop()); return; }
      stream.current = media; discarded.current = false;
      const rec = new MediaRecorder(media);
      const chunks = [];
      rec.ondataavailable = event => { if (event.data.size) chunks.push(event.data); };
      rec.onstop = () => {
        media.getTracks().forEach(track => track.stop());
        const result = new Blob(chunks, { type: rec.mimeType || "audio/webm" });
        if (mounted.current && !discarded.current) { setBlob(result); setStatus("recorded"); }
        stopping.current?.(result); stopping.current = null;
      };
      rec.onerror = () => { media.getTracks().forEach(track => track.stop()); if (mounted.current) { setError("The recording stopped unexpectedly. Please try again."); setStatus("idle"); } stopping.current?.(null); stopping.current = null; };
      recorder.current = rec; rec.start(); startedAt.current = Date.now(); setSeconds(0); setStatus("recording");
    } catch (issue) {
      stream.current?.getTracks().forEach(track => track.stop());
      if (mounted.current) { setStatus("idle"); setError(issue.name === "NotAllowedError" ? "Microphone access was denied. Allow it in your browser, then try again." : issue.message || "Your microphone couldn’t be opened."); }
    } finally { requesting.current = false; }
  }
  function stop() { return new Promise(resolve => { if (recorder.current?.state !== "recording") { resolve(blob); return; } stopping.current = resolve; recorder.current.stop(); }); }
  function cancel() { discarded.current = true; if (recorder.current?.state === "recording") recorder.current.stop(); stream.current?.getTracks().forEach(track => track.stop()); onCancel(); }
  async function send() { const recording = status === "recording" ? await stop() : blob; if (!recording?.size) { setError("Record a little message first."); return; } if (mounted.current) onRecorded(recording); }
  return <main className="voice-screen"><button className="back-link" onClick={cancel}><Icon name="back" size={16}/>Back to Chat</button><div className="voice-companion"><Portrait persona={persona.key}/><div><h1>{PERSONA_DETAILS[persona.key].title}</h1><p><i/>Voice Message</p></div></div><div className="voice-center"><Waveform large animated={status === "recording"}/><div className={`recording-status ${status === "recording" ? "recording" : ""}`} role="status"><i/>{status === "recording" ? "Recording…" : status === "recorded" ? "Ready to send" : status === "requesting" ? "Waiting for microphone…" : "A little space for your voice"}</div><div className="recording-timer">{formatDuration(seconds)}</div><p>Speak naturally about whatever’s on your mind.</p>{status === "recorded" && preview && <div className="recording-preview"><AudioPlayer src={preview}/><button className="text-button" onClick={start}>Record again</button></div>}{error && <p className="recording-error" role="alert">{error}</p>}<div className="recording-actions"><button className="button soft" onClick={cancel}><Icon name="close" size={18}/>Cancel</button>{status === "idle" || status === "requesting" ? <button className="button primary" disabled={status === "requesting" || busy} onClick={start}><Icon name="mic" size={18}/>Start Recording</button> : <><button className="button primary" onClick={send} disabled={busy}><Icon name="send" size={18}/>Send Recording</button>{status === "recording" && <button className="text-button stop-preview" onClick={stop}>Stop & preview</button>}</>}</div></div><div className="voice-bottom-wave"/></main>;
}
