import { HOME, isSafe, LAST_ON_TRACK, trackSquare, YARD } from "./ludoBoard.js";

// Display helpers for Ludo. The server rolls every die and decides every move and result;
// these functions only describe what it returned.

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

// Whose turn it is and what they can do.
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
  return { title: again ? "Roll again" : "Your turn", detail: again ? "You earned another roll. Tap your die." : "Tap your die to roll." };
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
