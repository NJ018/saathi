import { useCallback, useEffect, useRef, useState } from "react";

export default function usePreviewAudio() {
  const [sound, setSound] = useState(false);
  const [voice, setVoice] = useState(false);
  const [localVoice, setLocalVoice] = useState(null);
  const audio = useRef(null);
  const speechStarted = useRef(false);
  const Audio = globalThis.AudioContext || globalThis.webkitAudioContext;

  useEffect(() => {
    const synth = window.speechSynthesis;
    if (!synth) return;
    function loadVoices() {
      setLocalVoice(synth.getVoices().find(option => option.localService && /^en\b/i.test(option.lang)) ?? null);
    }
    loadVoices();
    synth.addEventListener("voiceschanged", loadVoices);
    return () => synth.removeEventListener("voiceschanged", loadVoices);
  }, []);

  const stopVoice = useCallback(() => {
    if (speechStarted.current) window.speechSynthesis?.cancel();
  }, []);

  useEffect(() => () => {
    stopVoice();
    audio.current?.close().catch(() => {});
  }, [stopVoice]);

  async function chime(frequency = 440) {
    if (!sound || !Audio) return;
    try {
      audio.current ??= new Audio();
      const context = audio.current;
      if (context.state === "suspended") await context.resume();
      const tone = context.createOscillator();
      const envelope = context.createGain();
      const start = context.currentTime;
      tone.type = "triangle";
      tone.frequency.value = frequency;
      envelope.gain.setValueAtTime(0.065, start);
      envelope.gain.exponentialRampToValueAtTime(0.001, start + 0.15);
      tone.connect(envelope).connect(context.destination);
      tone.start(start);
      tone.stop(start + 0.16);
      tone.onended = () => { tone.disconnect(); envelope.disconnect(); };
    } catch {
      // The visual preview works even if the device rejects audio playback.
    }
  }

  const speak = useCallback(text => {
    if (!voice || !localVoice || !text || !window.SpeechSynthesisUtterance) return;
    stopVoice();
    const utterance = new window.SpeechSynthesisUtterance(text);
    utterance.voice = localVoice;
    utterance.lang = localVoice.lang;
    utterance.rate = 0.92;
    speechStarted.current = true;
    window.speechSynthesis.speak(utterance);
  }, [voice, localVoice, stopVoice]);

  return { sound, setSound, voice, setVoice, soundAvailable: Boolean(Audio), voiceAvailable: Boolean(localVoice), chime, speak, stopVoice };
}
