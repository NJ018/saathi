// How Ludo turns are paced on screen. Presentation only: by the time any of this is used the server
// has already saved the rolls and moves, and it never sees these numbers. A companion's pace says
// nothing about how well it plays; that is its level and style, in backend/app/games.

// Milliseconds at Normal speed. A pair is a range, and turns fall at different points in it.
export const PACE = {
  // A companion's turn. `ready` and `think` come from COMPANION_PACE instead.
  again: [250, 450],      // picking the die up again after a bonus
  roll: [600, 850],       // the die spinning
  read: [380, 520],       // the number showing, before anything moves
  pass: [650, 900],       // the number showing, with nothing to move
  after: [300, 520],      // a finished move, before anyone else plays
  // The user's turn, which needs less explaining
  yourRoll: 460,          // after the server's answer arrives
  yourRead: 420,
  yourPass: 1500,
  yourMove: 240,
  // Tokens, for everyone
  hop: 130,               // each square
  out: 340,               // leaving the yard
  capture: 440,           // a captured token going back to its yard
  home: 600,              // a token getting home
};

// After this many steps in one wait for the user, pauses shorten. Six is a plain round for three
// companions, so it is mostly bonus rolls that go quicker.
export const LONG_WAIT = { steps: 6, pauses: 0.6 };

// `pauses` stretches the waits between things happening, `motion` the dice and tokens themselves.
export const SPEEDS = {
  relaxed: { label: "Relaxed", pauses: 1.5, motion: 1.25 },
  normal: { label: "Normal", pauses: 1, motion: 1 },
  fast: { label: "Fast", pauses: 0.4, motion: 0.6 },
};

const MOTION = new Set(["roll", "hop", "capture", "home", "slide"]);   // "slide" is a chess piece

// How long a frame of playback lasts at the chosen speed.
export function frameTime(frame, speed) {
  const { pauses, motion } = SPEEDS[speed] ?? SPEEDS.normal;
  return Math.round(frame.ms * (MOTION.has(frame.stage) ? motion : pauses));
}

// How each companion comes across at the table:
//   ready     before rolling           think   weighing up more than one token
//   pick      the chosen token lit up  react   between a moment and what they say about it
//   cheer     how big their captures and arrivals home look, around 1
//   thinking  shown after their name while they think
const COMPANION_PACE = {
  aarav: { ready: [400, 560], think: [500, 850], pick: 160, react: 120, cheer: 1.25, thinking: "is choosing a token…" },
  meera: { ready: [550, 850], think: [600, 1300], pick: 220, react: 260, cheer: 1.2, thinking: "is following a hunch…" },
  arjun: { ready: [400, 620], think: [550, 950], pick: 180, react: 320, cheer: 0.95, thinking: "is lining up a move…" },
  ananya: { ready: [500, 720], think: [900, 1450], pick: 260, react: 420, cheer: 0.9, thinking: "is planning the next move…" },
  papa: { ready: [620, 900], think: [1100, 1700], pick: 300, react: 600, cheer: 0.8, thinking: "is considering the options…" },
  maa: { ready: [560, 850], think: [850, 1400], pick: 260, react: 380, cheer: 1, thinking: "is choosing carefully…" },
  kabir: { ready: [520, 760], think: [850, 1300], pick: 240, react: 500, cheer: 0.8, thinking: "is taking a moment…" },
  aditya: { ready: [420, 640], think: [520, 950], pick: 180, react: 220, cheer: 1.15, thinking: "is picking a token…" },
  // The widest range: she may play at once or make the table wait.
  kiara: { ready: [400, 880], think: [420, 1700], pick: 200, react: 160, cheer: 1.3, thinking: "is deciding…" },
};
const EVEN = { ready: [500, 750], think: [700, 1200], pick: 220, react: 300, cheer: 1, thinking: "is deciding…" };

export function companionPace(key) {
  return COMPANION_PACE[key] ?? EVEN;
}

// A duration in the range, different from step to step so turns don't feel mechanical. It comes from
// the step's number, so there is no randomness of any kind in the browser's part of the game.
export function vary([low, high], seq) {
  return Math.round(low + (high - low) * ((seq * 0.618) % 1));
}
