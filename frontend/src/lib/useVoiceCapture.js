import { useCallback, useEffect, useRef, useState } from "react";

export default function useVoiceCapture() {
  const attempt = useRef(0);
  const requesting = useRef(false);
  const live = useRef(null);
  const microphoneMuted = useRef(false);
  const [status, setStatus] = useState("idle");
  const [seconds, setSeconds] = useState(0);
  const [recording, setRecording] = useState(null);
  const [muted, setMuted] = useState(false);
  const [error, setError] = useState("");

  const release = useCallback(() => {
    attempt.current++;
    requesting.current = false;
    const capture = live.current;
    live.current = null;
    if (!capture) return;
    if (capture.recorder.state === "recording") capture.recorder.stop();
    capture.stream.getTracks().forEach(track => track.stop());
    capture.resolve?.(null);
  }, []);

  useEffect(() => release, [release]);
  useEffect(() => {
    if (status !== "recording") return;
    const timer = setInterval(() => {
      if (live.current) setSeconds((Date.now() - live.current.startedAt) / 1000);
    }, 250);
    return () => clearInterval(timer);
  }, [status]);

  function discard() {
    release();
    setStatus("idle");
    setRecording(null);
    setSeconds(0);
    setError("");
  }

  function setMicrophoneMuted(value) {
    microphoneMuted.current = value;
    live.current?.stream.getTracks().forEach(track => { track.enabled = !value; });
    setMuted(value);
  }

  async function start() {
    if (requesting.current || live.current || microphoneMuted.current) return;
    const revision = ++attempt.current;
    requesting.current = true;
    setError("");
    setRecording(null);
    setSeconds(0);
    setStatus("requesting");
    let stream;
    try {
      if (!navigator.mediaDevices?.getUserMedia || !globalThis.MediaRecorder) throw new Error("Recording isn’t supported in this browser. Try a recent browser on localhost or HTTPS.");
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (revision !== attempt.current) {
        stream.getTracks().forEach(track => track.stop());
        return;
      }
      stream.getTracks().forEach(track => { track.enabled = !microphoneMuted.current; });
      const recorder = new MediaRecorder(stream);
      const capture = { recorder, stream, startedAt: Date.now(), duration: 0 };
      const chunks = [];
      live.current = capture;
      recorder.ondataavailable = event => { if (event.data.size) chunks.push(event.data); };
      recorder.onstop = () => {
        if (live.current !== capture) return;
        live.current = null;
        stream.getTracks().forEach(track => track.stop());
        const blob = new Blob(chunks, { type: recorder.mimeType || chunks[0]?.type || "audio/webm" });
        const result = { blob, seconds: capture.duration || (Date.now() - capture.startedAt) / 1000 };
        setRecording(result);
        setSeconds(result.seconds);
        setStatus("recorded");
        capture.resolve?.(result);
      };
      recorder.onerror = () => {
        if (live.current !== capture) return;
        release();
        setStatus("idle");
        setError("The recording stopped unexpectedly. Please try again.");
      };
      recorder.start();
      setStatus("recording");
    } catch (issue) {
      if (revision !== attempt.current) return;
      if (live.current) release();
      else stream?.getTracks().forEach(track => track.stop());
      setStatus("idle");
      setError(issue.name === "NotAllowedError" ? "Microphone access was denied. Allow it in your browser, then try again." : issue.message || "Your microphone couldn’t be opened.");
    } finally {
      if (revision === attempt.current) requesting.current = false;
    }
  }

  function stop() {
    const capture = live.current;
    if (capture?.recorder.state !== "recording") return Promise.resolve(null);
    capture.duration = (Date.now() - capture.startedAt) / 1000;
    setSeconds(capture.duration);
    setStatus("stopping");
    return new Promise(resolve => {
      capture.resolve = resolve;
      capture.recorder.stop();
    });
  }

  return { status, seconds, recording, muted, error, start, stop, discard, setMicrophoneMuted };
}
