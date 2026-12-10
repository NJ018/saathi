import { HOME, isSafe, LAST_ON_TRACK, trackSquare, YARD } from "./ludoBoard.js";

// Display helpers for Ludo. The server rolls every die and decides every move and result;
// these functions only describe or replay what it returned.

// How long each part of a step stays on screen, in milliseconds.
export const PACE = { roll: 460, read: 420, pass: 650, yourPass: 1500, hop: 120, out: 320, settle: 240, capture: 560 };

export function ordinal(place) {
  return `${place}${["st", "nd", "rd"][place - 1] ?? "th"}`;
}

export function joinNames(names) {
  return names.length < 2 ? names.join("") : `${names.slice(0, -1).join(", ")} and ${names.at(-1)}`;
}

// Everyone at the table in seat order. Seat 0 is always the user.
export function tablePlayers(match, companions, profileName) {
  return match.participants.map(({ seat, companion, marker }) => {
    const character = companions.find(item => item.key === companion);
    return companion
      ? { key: companion, seat, colour: marker, name: character?.name ?? "Your companion", image: character?.image }
      : { key: "you", seat, colour: marker, name: profileName };
  });
}

export function lastSeq(match) {
  return match.moves.at(-1)?.seq ?? 0;
}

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

// What to show, frame by frame, while catching up from `position` with steps the server has already
// committed. `seq` is the last step a viewer has seen the outcome of by then. The board settles on the server's
// own position afterwards, so a frame can never change the game.
export function playback(position, steps) {
  const frames = [];
  let { tokens, dice: face } = position;
  for (const { seq, seat, action } of steps) {
    const show = (ms, more) => frames.push({ ms, seq, seat, tokens, face, ...more });
    if (action.type === "roll") {
      show(PACE.roll, { rolling: true, seq: seq - 1, sound: "roll" });
      face = action.value;
      show(action.result === "choose" ? PACE.read : seat === 0 ? PACE.yourPass : PACE.pass);
      continue;
    }
    face = action.value;
    for (let progress = action.from + 1; progress <= action.to; progress += 1) {
      tokens = withToken(tokens, seat, action.token, progress);
      show(action.from === YARD ? PACE.out : PACE.hop, { seq: seq - 1, moving: { seat, token: action.token } });
    }
    for (const victim of action.captured ?? []) tokens = withToken(tokens, victim.seat, victim.token, YARD);
    show(action.captured ? PACE.capture : PACE.settle, { landed: { seat, progress: action.to },
      sound: action.captured ? "capture" : action.home ? "home" : "move" });
  }
  return frames;
}

const REASONS = {
  needs_six: "a six brings a token out",
  needs_exact: "getting home takes the exact number",
  own_token: "your own token is in the way",
};

function who(player) {
  return player.seat === 0 ? "You" : player.name;
}

export function stepText({ seat, action }, players) {
  const name = who(players[seat]);
  if (action.type === "roll") {
    if (action.result === "third_six") return `${name} rolled a third six in a row and lost the turn`;
    if (action.result !== "no_move") return `${name} rolled a ${action.value}`;
    const why = seat === 0 ? joinNames((action.reasons ?? []).map(reason => REASONS[reason]).filter(Boolean)) : "";
    return `${name} rolled a ${action.value} and couldn’t move${why ? ` (${why})` : ""}`;
  }
  const parts = [action.from === YARD ? "brought a token out" : action.home ? "got a token home" : `moved ${action.value}`];
  if (action.captured?.length) {
    const owners = [...new Set(action.captured.map(item => item.seat))];
    parts.push(`captured ${joinNames(owners.map(owner => owner === 0 ? "your token" : `${players[owner].name}’s token`))}`);
  }
  if (action.place) parts.push(`finished ${ordinal(action.place)}`);
  else if (action.again) parts.push(seat === 0 ? "roll again" : "rolls again");
  return `${name} ${joinNames(parts)}`;
}

// The line above the dice: whose turn it is and what they can do.
export function tableStatus(match, players) {
  const { position } = match;
  const last = match.moves.at(-1);
  if (match.status === "paused") return { title: "Paused", detail: "Resume when you’re ready. The table is saved." };
  if (match.status === "abandoned") return { title: "This match ended early", detail: "" };
  if (match.status === "completed") return { title: resultTitle(match, players), detail: "" };
  if (match.turn === "companion") {
    const place = position.ranking.indexOf(0) + 1;
    return { title: `${players[position.turn].name}’s turn`,
      detail: place ? `You finished ${ordinal(place)}. Watch the rest, or skip to the result.` : "" };
  }
  if (position.phase === "move") return { title: `You rolled a ${position.dice}`, detail: "Choose a token to move." };
  const again = last?.seat === 0 && last.action.again;
  return { title: again ? "Roll again" : "Your turn", detail: again ? "You earned another roll." : "Roll the dice." };
}

export function resultTitle(match, players) {
  const { ranking } = match.position;
  if (match.outcome === "win") return "You won!";
  return ranking.length > 2 ? `You came ${ordinal(ranking.indexOf(0) + 1)}` : `${players[ranking[0]].name} won`;
}

// A hint for a token the server says can move. Only a description: the server works out what really happens.
export function moveHint(position, token) {
  const [colour] = position.colours;
  const from = position.tokens[0][token];
  const to = from === YARD ? 0 : from + position.dice;
  if (from === YARD) return "comes out of the yard";
  if (to === HOME) return "gets home";
  const square = isSafe(colour, to) ? null : trackSquare(colour, to);
  const hit = position.tokens.some((row, seat) => seat > 0 && row.some(step => square != null && trackSquare(position.colours[seat], step) === square));
  if (hit) return "captures a token";
  if (to > LAST_ON_TRACK) return from > LAST_ON_TRACK ? `lands ${HOME - to} from home` : "enters the home lane";
  return isSafe(colour, to) ? "reaches a safe square" : `lands ${HOME - to} from home`;
}

// Tokens on the same spot are the same choice, so list one of each.
export function distinctChoices(position) {
  const [row] = position.tokens;
  return position.legal_tokens.filter((token, index, all) => all.findIndex(other => row[other] === row[token]) === index);
}

export function landing(position, token) {
  const from = position.tokens[0][token];
  return from === YARD ? 0 : from + position.dice;
}

export function homeCount(row) {
  return row.filter(progress => progress === HOME).length;
}

// For screen readers, who can't see the board.
export function whereabouts(row) {
  const yard = row.filter(progress => progress === YARD).length;
  const home = homeCount(row);
  const lane = row.filter(progress => progress > LAST_ON_TRACK).length - home;
  return [[yard, "in the yard"], [row.length - yard - lane - home, "on the track"], [lane, "in the home lane"], [home, "home"]]
    .filter(([count]) => count).map(([count, place]) => `${count} ${place}`).join(", ");
}

export function ludoSummary(item, nameOf) {
  if (item.status === "paused") return "Paused";
  if (item.status === "active") return "In progress";
  if (item.status === "abandoned") return "Ended early";
  if (item.outcome === "win") return "You won";
  const { ranking } = item.position;
  return ranking.length > 2 ? `You came ${ordinal(ranking.indexOf(0) + 1)}` : `${nameOf(item.companions[ranking[0] - 1])} won`;
}
