// Reading text aloud with the device's own speech voices. It costs nothing and sends nothing to JoySide AI.
// Only voices that run on the device (`localService`) are used: some browsers also list online voices,
// which send the text to the browser maker's servers, and those are never chosen, not even as a fallback.
// Which voices exist depends on the device: many have no Hindi voice, and then Hindi isn't offered
// rather than being read by an English voice.
import { useCallback, useEffect, useRef, useState } from "react";

export function deviceVoiceFor(language, voices) {
  const own = voices.filter(voice => voice.localService === true);
  if (language === "hindi") return own.find(voice => /^hi\b/i.test(voice.lang)) ?? null;
  return own.find(voice => /^en[-_]IN\b/i.test(voice.lang)) ?? own.find(voice => /^en\b/i.test(voice.lang)) ?? null;
}

export function useDeviceVoice(language) {
  const synth = typeof window === "undefined" ? null : window.speechSynthesis ?? null;
  const [voices, setVoices] = useState(() => synth?.getVoices?.() ?? []);
  const [speaking, setSpeaking] = useState(false);
  const current = useRef(null);

  useEffect(() => {
    if (!synth) return undefined;
    const load = () => setVoices(synth.getVoices());
    load();
    synth.addEventListener?.("voiceschanged", load);
    return () => synth.removeEventListener?.("voiceschanged", load);
  }, [synth]);

  const stop = useCallback(() => {
    if (current.current) synth?.cancel();
    current.current = null;
    setSpeaking(false);
  }, [synth]);

  useEffect(() => stop, [stop]);

  const voice = window.SpeechSynthesisUtterance ? deviceVoiceFor(language, voices) : null;
  const speak = useCallback(text => {
    if (!voice || !text) return;
    synth.cancel();
    const utterance = new window.SpeechSynthesisUtterance(text);
    utterance.voice = voice;
    utterance.lang = voice.lang;
    utterance.rate = 0.88;
    // Cancelling or an interruption ends with an error event, not always with "end".
    utterance.onend = utterance.onerror = () => { if (current.current === utterance) { current.current = null; setSpeaking(false); } };
    current.current = utterance;
    setSpeaking(true);
    synth.speak(utterance);
  }, [synth, voice]);

  return { available: Boolean(voice), supported: Boolean(synth), speaking, speak, stop };
}
