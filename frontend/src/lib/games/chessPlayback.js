import { lastSeq } from "./ludo.js";
import { frameTime, SPEEDS, vary } from "./ludoPace.js";

// How a companion's chess move plays out on screen. Presentation only: the server has already
// saved the move, and none of this says anything about how well the companion plays.

// Milliseconds at Normal speed. The server says how hard a move looked (action.pace). With the frames
// after it, a whole turn takes about 1–1.5 s when forced, 1.5–3 s usually and up to 4 s when complex.
const THINK = { forced: [150, 600], simple: [500, 1200], normal: [800, 2100], complex: [1400, 3100] };
export const PACE = { pick: 260, slide: 380, settle: 240 };

// Which part of that range each companion tends towards, and what they seem to be doing.
const MANNER = {
  aarav: { range: [0, 0.5], thinking: "is plotting something…" },
  meera: { range: [0.1, 0.9], thinking: "is following a hunch…" },
  arjun: { range: [0.1, 0.6], thinking: "is working it out…" },
  ananya: { range: [0.4, 1], thinking: "is planning ahead…" },
  papa: { range: [0.6, 1], thinking: "is studying the board…" },
  maa: { range: [0.35, 0.9], thinking: "is looking it over…" },
  kabir: { range: [0.4, 0.9], thinking: "is taking a moment…" },
  aditya: { range: [0, 0.55], thinking: "is sizing you up…" },
  kiara: { range: [0, 1], thinking: "is deciding…" },
};
const EVEN = { range: [0.2, 0.8], thinking: "is thinking…" };

export function manner(key) {
  return MANNER[key] ?? EVEN;
}

export function thinkingTime(key, pace, seq) {
  const [low, high] = THINK[pace] ?? THINK.normal;
  const [from, to] = manner(key).range;
  return vary([low + (high - low) * from, low + (high - low) * to], seq);
}

// How long a frame lasts. Time the engine already spent counts as thinking, so a slow answer
// doesn't make the wait longer.
export function chessFrameTime(frame, speed) {
  if (frame.stage !== "think") return frameTime(frame, speed);
  return Math.max(0, Math.round(frame.ms * (SPEEDS[speed] ?? SPEEDS.normal).pauses - frame.spent));
}

// Think, lift the piece, slide it, take it in. Until the piece moves a frame carries the match as it
// was (`match`, `men`), so the result isn't given away early. `still` is for people who ask for less motion.
export function playReply(previous, next, { before, spent = 0, still = false }) {
  const step = next.moves.at(-1);
  const isReply = previous.id === next.id && step?.actor === "companion" && step.action.type === "move"
    && step.seq === lastSeq(previous) + 1;
  if (!isReply) return [];
  const { seq, action } = step;
  const held = { seq: seq - 1, match: previous, men: before };
  const think = { ...held, stage: "think", ms: thinkingTime(next.companion, action.pace, seq), spent };
  if (still) return [think];
  return [think, { ...held, stage: "pick", ms: PACE.pick, picked: action.from },
    { stage: "slide", ms: PACE.slide, seq, leaving: before.filter(man => man.square === action.captured?.square),
      sound: moveSound(action) },
    { stage: "settle", ms: PACE.settle, seq }];
}

export function moveSound(action) {
  return action.check ? "check" : action.captured ? "capture" : action.castle ? "castle" : "move";
}
