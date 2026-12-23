// Ambient loops through Web Audio. Nothing plays until `play` is called from a click: the audio context
// is created then, so no sound starts with the page. Each loop is downloaded and decoded the first time
// it's chosen and kept for the rest of the visit.
const RATE = 44_100;
const decodedLoops = new Map();

// Where the sound itself starts and ends in a decoded loop. Some browsers drop the encoder's lead-in
// (`priming` samples) while decoding and some keep it, so the buffer's length says which happened.
export function loopPoints(duration, sound) {
  const lead = sound.priming / RATE;
  const start = duration > sound.seconds + lead / 2 ? lead : 0;
  return { start, end: Math.min(duration, start + sound.seconds) };
}

// Volume as heard: a slider at half sounds about half as loud.
export const gainFor = (volume, muted) => (muted ? 0 : Math.min(1, Math.max(0, volume)) ** 2);

async function fetchLoop(file) {
  const response = await fetch(file);
  if (!response.ok) throw new Error(`audio ${response.status}`);
  return response.arrayBuffer();
}

function decoded(context, file, load) {
  if (!decodedLoops.has(file)) {
    const loading = load(file).then(data => context.decodeAudioData(data));
    loading.catch(() => decodedLoops.delete(file));
    decodedLoops.set(file, loading);
  }
  return decodedLoops.get(file);
}

export function forgetLoops() {
  decodedLoops.clear();
}

// `onChange({ state, sound })` reports idle, loading, playing, paused or error.
export function createAmbientPlayer({ onChange = () => {}, load = fetchLoop, AudioContextClass } = {}) {
  let context = null;
  let gain = null;
  let source = null;
  let sound = null;
  let state = "idle";
  let volume = 0.6;
  let muted = false;
  let asked = 0;

  const report = next => { state = next; onChange({ state, sound }); };
  const supported = () => Boolean(AudioContextClass ?? globalThis.AudioContext ?? globalThis.webkitAudioContext);

  function ensureContext() {
    if (context) return context;
    const Context = AudioContextClass ?? globalThis.AudioContext ?? globalThis.webkitAudioContext;
    context = new Context();
    gain = context.createGain();
    gain.gain.value = 0;
    gain.connect(context.destination);
    return context;
  }

  function fadeTo(level, seconds) {
    const now = context.currentTime;
    gain.gain.cancelScheduledValues(now);
    gain.gain.setValueAtTime(gain.gain.value, now);
    gain.gain.linearRampToValueAtTime(level, now + seconds);
  }

  function dropSource() {
    if (!source) return;
    try { source.stop(); } catch { /* never started */ }
    source.disconnect();
    source = null;
  }

  async function play(next) {
    if (sound?.id === next.id && state === "playing") return;
    if (sound?.id === next.id && state === "paused") return resume();
    const ask = ++asked;
    dropSource();
    sound = next;
    report("loading");
    try {
      ensureContext();
      if (context.state === "suspended") await context.resume();
      const buffer = await decoded(context, next.file, load);
      if (ask !== asked) return;                 // something else was chosen meanwhile
      const { start, end } = loopPoints(buffer.duration, next);
      source = context.createBufferSource();
      source.buffer = buffer;
      source.loop = true;
      source.loopStart = start;
      source.loopEnd = end;
      source.connect(gain);
      gain.gain.value = 0;
      source.start(0, start);
      fadeTo(gainFor(volume, muted), 0.8);
      report("playing");
    } catch {
      if (ask === asked) { dropSource(); report("error"); }
    }
  }

  async function pause() {
    asked += 1;
    if (state === "loading") { dropSource(); report("idle"); return; }
    if (state !== "playing") return;
    await context.suspend();
    gain.gain.cancelScheduledValues(context.currentTime);
    gain.gain.value = 0;
    report("paused");
  }

  async function resume() {
    if (state !== "paused" || !source) return;
    await context.resume();
    fadeTo(gainFor(volume, muted), 0.4);
    report("playing");
  }

  function stop() {
    asked += 1;
    dropSource();
    if (context?.state === "running") context.suspend().catch(() => {});
    const had = state !== "idle";
    sound = null;
    if (had) report("idle");
  }

  function setLevel(nextVolume, nextMuted) {
    volume = nextVolume;
    muted = nextMuted;
    if (gain && state === "playing") fadeTo(gainFor(volume, muted), 0.1);
  }

  function destroy() {
    stop();
    context?.close().catch(() => {});
    context = null;
    gain = null;
  }

  return {
    play, pause, resume, stop, setLevel, destroy, supported,
    get state() { return state; },
    get sound() { return sound; },
  };
}
