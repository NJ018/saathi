import { lastSeq } from "./ludo.js";
import { YARD } from "./ludoBoard.js";
import { companionPace, LONG_WAIT, PACE, vary } from "./ludoPace.js";

// The steps `next` has that `previous` didn't, or none if some are missing in between.
export function freshSteps(previous, next) {
  if (previous.id !== next.id) return [];
  const seen = lastSeq(previous);
  const steps = next.moves.filter(step => step.seq > seen);
  return steps[0]?.seq === seen + 1 ? steps : [];
}

function withToken(tokens, seat, token, progress) {
  return tokens.map((row, index) => index === seat ? row.map((value, at) => at === token ? progress : value) : row);
}

// What to show, frame by frame, for steps the server has already committed, starting from `position`.
//
// A companion's turn goes ready, roll, read, think (with a choice to make), pick, hop, capture or
// home, after. The user rolled and picked already, so theirs is only roll, read, hop and the outcome.
// `still` leaves out everything that moves, for people who ask for less motion.
//
// In a frame, `seq` is the last step whose outcome is on screen, `face` is the die of the player in
// `seat` once it has landed, and `ms` is the time at Normal speed.
export function playback(position, steps, players = [], still = false) {
  const frames = [];
  let { tokens, dice: face } = position;
  steps.forEach(({ seq, seat, action }, index) => {
    const yours = seat === 0;
    const { ready, think, pick, cheer } = companionPace(players[seat]?.key);
    const show = (stage, ms, more) => frames.push({ stage, ms: Math.round(ms), seq, seat, tokens, face, ...more });
    const pause = (stage, range, more) => show(stage, vary(range, seq) * (index < LONG_WAIT.steps ? 1 : LONG_WAIT.pauses), more);

    if (action.type === "roll") {
      face = null;
      const again = steps[index - 1]?.seat === seat;
      if (!yours) pause("ready", again ? PACE.again : ready, { seq: seq - 1, again });
      if (!still) show("roll", yours ? PACE.yourRoll : vary(PACE.roll, seq), { seq: seq - 1, sound: "roll" });
      face = action.value;
      if (action.result !== "choose") {
        if (yours) show("pass", PACE.yourPass);
        else pause("pass", PACE.pass);
      } else if (yours) {
        if (!still) show("read", PACE.yourRead);
      } else {
        pause("read", PACE.read);
        if (action.choices > 1) pause("think", think);
      }
      return;
    }

    face = action.value;
    const { token } = action;
    const moving = { seat, token };
    if (!yours) show("pick", pick, { seq: seq - 1, picked: moving });
    if (!still) {
      for (let progress = action.from + 1; progress <= action.to; progress += 1) {
        tokens = withToken(tokens, seat, token, progress);
        show("hop", action.from === YARD ? PACE.out : PACE.hop, { seq: seq - 1, moving });
      }
    }
    tokens = withToken(tokens, seat, token, action.to);
    const landed = { seat, progress: action.to };
    for (const victim of action.captured ?? []) tokens = withToken(tokens, victim.seat, victim.token, YARD);
    if (action.captured && !still) show("capture", PACE.capture * cheer, { landed, cheer, captured: action.captured, sound: "capture" });
    if (action.home && !still) show("home", PACE.home * cheer, { landed, cheer, moving, sound: "home" });
    const quiet = still || !(action.captured || action.home);
    if (!yours) pause("after", PACE.after, { landed, sound: quiet ? "move" : undefined });
    else if (quiet && !still) show("after", PACE.yourMove, { landed, sound: "move" });
  });
  return frames;
}

// Where every token is after the steps.
function endOf(tokens, steps) {
  for (const { seat, action } of steps) {
    if (action.type !== "move") continue;
    tokens = withToken(tokens, seat, action.token, action.to);
    for (const victim of action.captured ?? []) tokens = withToken(tokens, victim.seat, victim.token, YARD);
  }
  return tokens;
}

// The frames that take the screen from one version of a match to a later one. None if the steps in
// between are missing or don't add up to the server's board: the screen then just shows that board.
export function catchUp(previous, next, players, still) {
  const steps = freshSteps(previous, next);
  try {
    const start = previous.position;
    const agrees = JSON.stringify(endOf(start.tokens, steps)) === JSON.stringify(next.position.tokens);
    return agrees ? playback(start, steps, players, still) : [];
  } catch {
    return [];   // a step this version doesn't understand
  }
}

// Each player's latest roll among these steps, by seat.
export function lastRolls(steps) {
  const rolls = {};
  for (const { seat, action } of steps) if (action.type === "roll") rolls[seat] = action.value;
  return rolls;
}
