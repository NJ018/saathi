import { joinNames } from "./ludo.js";
import { vary } from "./ludoPace.js";
import { gameFailure } from "./tictactoe.js";

// 20 Questions: the server keeps the mystery, the attempt counter, whose turn it is and every rule. The page
// shows the public match, sends the user's moves, and asks the server (POST /speak) for whatever a companion
// owes next (`position.owed`): a guesser's question or final guess, a companion host's answer, or a line.
// One request at a time, each made only after the one before it is in.

export const TWENTY_QUESTIONS = "20-questions";
export const MAX_ATTEMPTS = 20;
export const QUESTION_CHARS = 200;
export const GUESS_CHARS = 60;
export const SECRET_CHARS = 60;
export const SECRET_ALIASES = 8;
export const MODES = [
  { key: "companions_guess", name: "They guess", description: "You think of something; your companions ask until they get it." },
  { key: "guess_companion", name: "You guess", description: "A companion thinks of something and you ask, with any others on your team." },
  { key: "group", name: "Group mystery", description: "Anyone at the table hosts, and everyone else guesses together." },
];
export const DEFAULT_MODE = "companions_guess";
export const SURPRISE = "random";
export const ANY = "any";
export const MYSTERY_CATEGORIES = [
  { key: ANY, name: "Any category" },
  { key: "animals", name: "Animals" },
  { key: "everyday_objects", name: "Everyday objects" },
  { key: "food_drinks", name: "Food & drinks" },
  { key: "fruits_vegetables", name: "Fruits & vegetables" },
  { key: "famous_personalities", name: "Famous personalities" },
  { key: "movie_characters", name: "Movie characters" },
  { key: "cartoon_characters", name: "Cartoon characters" },
  { key: "movies", name: "Movies" },
  { key: "places", name: "Places" },
  { key: "technology", name: "Technology" },
  { key: "sports", name: "Sports" },
  { key: "vehicles", name: "Vehicles" },
  { key: "childhood_nostalgia", name: "Childhood nostalgia" },
  { key: "musical_instruments", name: "Musical instruments" },
  { key: "fantasy_characters", name: "Fantasy characters" },
];
export const ANSWERS = [
  { key: "yes", name: "Yes" }, { key: "no", name: "No" }, { key: "sometimes", name: "Sometimes" }, { key: "unknown", name: "Not sure" },
];
// Failures whose own message says what to do next.
const EXPLAINED = new Set(["companion_unavailable", "turn_budget_spent", "game_chat_limit", "no_mysteries", "invalid_secret",
  "invalid_question", "invalid_guess", "invalid_setup", "not_at_table", "usage_limit_reached"]);

export const categoryName = key => MYSTERY_CATEGORIES.find(category => category.key === key && key !== ANY)?.name ?? "";
export const modeName = key => MODES.find(mode => mode.key === key)?.name ?? "";
export const answerName = key => ANSWERS.find(answer => answer.key === key)?.name ?? "";

export function nameOf(players, seat, { you = "You" } = {}) {
  return seat === 0 ? you : players[seat]?.name ?? "A companion";
}

// Whether the server owes the page something it can ask for now.
export const due = match => match.status === "active" && Boolean(match.position.owed);

// What a companion is doing, for the thinking indicator.
export function thinking(match, players) {
  const owed = match.position.owed;
  if (!owed) return "";
  const name = nameOf(players, owed.seat);
  if (owed.kind === "action") return `${name} is thinking of a question…`;
  if (owed.kind === "answer") return `${name} is thinking about the answer…`;
  return `${name} is ${owed.role === "react" ? "reacting" : "replying"}…`;
}

// The headline above the mystery card: where the game is and what the user can do.
export function turnStatus(match, players) {
  const { position } = match;
  const turn = position.turn;
  if (match.status === "paused") return { title: "Paused", detail: "Resume to carry on where you left off." };
  if (position.result) return resultTitle(position.result, players);
  if (match.status !== "active" || !turn) return { title: "Game over", detail: "" };
  const name = nameOf(players, turn.seat);
  const host = nameOf(players, position.host);
  if (turn.phase === "secret") {
    return { title: "Choose your secret", detail: "Think of a thing, a person or a place. Only you and the game will know it." };
  }
  if (turn.phase === "judging" && turn.guess) {
    return { title: "Is that it?", detail: `${nameOf(players, turn.guess.by)} guessed “${turn.guess.text}”. Only you can say if that’s your secret.` };
  }
  if (turn.status === "failed") {
    const who = turn.phase === "answering" ? host : name;
    const what = turn.phase === "answering" ? "answer that" : "take their turn";
    return { title: "Hold on", detail: `${who} couldn’t ${what} just now. ${turn.can_retry ? "Try again, or skip this turn." : "Skip this turn to go on."} No attempt was used.` };
  }
  if (turn.phase === "answering") {
    if (position.host === 0) return { title: "Your answer", detail: "Answer Yes, No, Sometimes or Not sure." };
    return { title: `${host} is answering`, detail: thinking(match, players) || "One moment…" };
  }
  if (turn.seat === 0) return { title: "Your turn", detail: "Ask a yes-or-no question, or make your final guess." };
  return { title: `${name}’s turn`, detail: thinking(match, players) || "" };
}

export function resultTitle(result, players) {
  if (result.outcome === "solved") {
    const solver = result.solved_by === 0 ? "You" : nameOf(players, result.solved_by);
    return { title: "Solved!", detail: `${solver} got it on attempt ${result.attempts}.` };
  }
  if (result.outcome === "unsolved") return { title: "Not solved this time", detail: "All twenty attempts were used." };
  return { title: "Game ended", detail: "" };
}

// A line of the conversation as the page shows it.
export function line(event, players) {
  const base = { id: event.seq, turn: event.turn, speaker: event.speaker, name: nameOf(players, event.speaker), you: event.speaker === 0,
    text: event.text ?? "", tag: "", prompt: "", crisis: Boolean(event.crisis) };
  switch (event.type) {
    case "locked":
      return { ...base, text: event.category ? `I’ve locked my secret. Category: ${categoryName(event.category)}.` : "I’ve locked my secret." };
    case "opening":
      return { ...base, tag: "Host" };
    case "question":
      return { ...base, tag: `Question ${event.n}`, prompt: event.question };
    case "answer":
      return { ...base, tag: answerName(event.answer), text: event.text || answerName(event.answer) };
    case "guess":
      return { ...base, tag: "Final guess", prompt: event.guess };
    case "verdict":
      return { ...base, tag: event.correct ? "Right" : "Not it",
        text: event.text || (event.correct ? `Yes! It’s ${event.guess}.` : `No, it isn’t ${event.guess}.`) };
    case "reveal":
      return { ...base, tag: "Reveal", text: event.text || (event.answer ? `The answer was ${event.answer}.` : "") };
    case "skipped":
      return { ...base, text: "Passed this turn." };
    case "missed":
      return { ...base, text: "Couldn’t reply just now." };
    case "message": {
      const to = event.to?.[0] === "everyone" ? "everyone" : event.to?.length ? nameOf(players, event.to[0], { you: "you" }) : "";
      return { ...base, tag: to ? `To ${to}` : "" };
    }
    default:
      return base;
  }
}

// How companions' words are paced in the conversation, in milliseconds. Presentation only: the server
// answers at once, and the page only holds its lines back. Each companion line goes up a while after the
// line before it, somewhere in `gap`.
export const CLUE_PACE = { gap: [2000, 5000] };

// Whether a line waits its turn: a companion's own words do. The user's lines, and a companion's with
// nothing written, show at once.
export const paced = event => event.speaker !== 0 && event.type !== "missed" && Boolean(event.text || event.question || event.guess);

// How long after the line before it this one goes up. It comes from the line's number, so lines differ
// without any randomness in the browser.
export const lineDelay = seq => vary(CLUE_PACE.gap, seq);

// The newest events, kept in order and without repeats. The page keeps what it has already been shown,
// since ending a game erases the conversation on the server.
export function mergeEvents(kept, incoming) {
  const bySeq = new Map(kept.map(event => [event.seq, event]));
  for (const event of incoming) bySeq.set(event.seq, event);
  return [...bySeq.values()].sort((a, b) => a.seq - b.seq);
}

export function attemptsText(position) {
  return `${position.attempts} of ${position.max_attempts} attempts used`;
}

// A clue in the list beside the card.
export function clueText(entry, players) {
  const who = nameOf(players, entry.seat);
  if (entry.kind === "question") return { who, text: entry.text, answer: answerName(entry.answer) };
  return { who, text: `Final guess: ${entry.text}`, answer: entry.correct ? "Right" : "Not it" };
}

// The roles at the table, for each seat's note.
export function seatNote(position, seat) {
  if (seat === position.host) return "Host";
  if (position.result) return position.result.solved_by === seat ? "Solved it" : "Guesser";
  const turn = position.turn;
  if (turn && turn.phase !== "secret" && turn.seat === seat) return seat === 0 ? "Your turn" : "On turn";
  return "Guesser";
}

export function resultFacts(result, position) {
  return [
    ["Attempts used", `${result.attempts} of ${position.max_attempts}`],
    ["Clue questions", String(result.clues)],
    ["Wrong guesses", String(result.wrong)],
    ["Attempts left", String(result.remaining)],
  ];
}

export function talkFailure(error) {
  if (EXPLAINED.has(error?.code)) return error.message;
  return gameFailure(error);
}

// A history row: where the game got to, and what came of it.
export function mysterySummary(item) {
  const { phase, attempts, max_attempts: most, result } = item.position;
  const status = item.status === "abandoned" ? "Ended early"
    : item.status === "completed" ? (result === "solved" ? "Solved" : result === "unsolved" ? "Not solved" : "Ended early")
      : phase === "secret" ? "Choosing a secret"
        : item.status === "paused" ? `Paused at attempt ${attempts + 1}` : `Attempt ${attempts + 1} of ${most}`;
  return { status, played: `${attempts} of ${most} attempts used` };
}

// Who hosts, in words, for the setup and the header.
export function hostLine(position, players) {
  const guessers = position.order.map(seat => nameOf(players, seat, { you: "you" }));
  const host = position.host === 0 ? "You host" : `${nameOf(players, position.host)} hosts`;
  return `${host}; ${joinNames(guessers)} ${guessers.length === 1 && guessers[0] !== "you" ? "guesses" : "guess"}.`;
}
