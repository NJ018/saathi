import { vary } from "./ludoPace.js";
import { gameFailure } from "./tictactoe.js";

// 20 Questions: the user and one companion each lock a secret word from the same category and take turns
// asking yes-or-no questions about the other's, each with twenty attempts. The server keeps both secrets,
// both counters, whose turn it is and every rule. The page shows the public match, sends the user's moves,
// and asks the server (POST /speak) for whatever the companion owes next (`position.owed`): its question or
// guess, an answer about its own secret, or a line. One request at a time, each made only after the one
// before it is in.

export const TWENTY_QUESTIONS = "20-questions";
export const MAX_ATTEMPTS = 20;
export const QUESTION_CHARS = 200;
export const GUESS_CHARS = 60;
export const SECRET_CHARS = 60;
export const SECRET_ALIASES = 8;
export const YOU = 0;
export const COMPANION = 1;
export const SURPRISE = "surprise";
// Each category's example is a word the game itself knows, so the hint is always a fair secret.
export const MYSTERY_CATEGORIES = [
  { key: SURPRISE, name: "Surprise Me" },
  { key: "animals", name: "Animals", example: "Elephant" },
  { key: "everyday_objects", name: "Everyday objects", example: "Umbrella" },
  { key: "food_drinks", name: "Food & drinks", example: "Samosa" },
  { key: "fruits_vegetables", name: "Fruits & vegetables", example: "Mango" },
  { key: "famous_personalities", name: "Famous personalities", example: "Sachin Tendulkar" },
  { key: "movie_characters", name: "Movie characters", example: "Gabbar Singh" },
  { key: "cartoon_characters", name: "Cartoon characters", example: "Doraemon" },
  { key: "movies", name: "Movies", example: "Sholay" },
  { key: "places", name: "Places", example: "Taj Mahal" },
  { key: "technology", name: "Technology", example: "Smartphone" },
  { key: "sports", name: "Sports", example: "Kabaddi" },
  { key: "vehicles", name: "Vehicles", example: "Auto rickshaw" },
  { key: "childhood_nostalgia", name: "Childhood nostalgia", example: "Kite" },
  { key: "musical_instruments", name: "Musical instruments", example: "Tabla" },
  { key: "fantasy_characters", name: "Fantasy characters", example: "Dragon" },
];
export const ANSWERS = [
  { key: "yes", name: "Yes" }, { key: "no", name: "No" }, { key: "sometimes", name: "Sometimes" }, { key: "unknown", name: "Not sure" },
];
// Failures whose own message says what to do next.
const EXPLAINED = new Set(["companion_unavailable", "turn_budget_spent", "game_chat_limit", "no_mysteries", "invalid_secret",
  "invalid_question", "invalid_guess", "invalid_setup", "invalid_players", "not_at_table", "usage_limit_reached", "old_rules"]);

const category = key => MYSTERY_CATEGORIES.find(option => option.key === key && key !== SURPRISE);
export const categoryName = key => category(key)?.name ?? "";
export const answerName = key => ANSWERS.find(answer => answer.key === key)?.name ?? "";
export const other = seat => (seat === YOU ? COMPANION : YOU);

// The placeholder for the secret word, from the match's category.
export function secretPlaceholder(key) {
  const found = category(key);
  return found ? `For example, ${found.example}` : "Your secret word";
}

export function nameOf(players, seat, { you = "You" } = {}) {
  return seat === YOU ? you : players[seat]?.name ?? "Your companion";
}

// Whose secret something is about, from the user's side: "your secret" or "Arjun’s secret".
export function secretOf(players, holder) {
  return holder === YOU ? "your secret" : `${nameOf(players, holder)}’s secret`;
}

// Saved before 20 Questions became a game for two, so only shown and ended.
export const isLegacy = position => Boolean(position?.legacy);

// Whether the server owes the page something it can ask for now.
export const due = match => match.status === "active" && Boolean(match.position.owed);

// What the companion is doing, for the thinking indicator.
export function thinking(match, players) {
  const owed = match.position.owed;
  if (!owed) return "";
  const name = nameOf(players, owed.seat);
  if (owed.kind === "action") return `${name} is thinking of a question…`;
  if (owed.kind === "answer") return `${name} is thinking about the answer…`;
  return `${name} is ${owed.role === "react" ? "reacting" : "replying"}…`;
}

// The headline above the actions: where the game is and what the user can do.
export function turnStatus(match, players) {
  const { position } = match;
  const turn = position.turn;
  const name = nameOf(players, COMPANION);
  if (isLegacy(position)) return { title: "Saved under the old rules", detail: "" };
  if (match.status === "paused") return { title: "Paused", detail: "Resume to carry on where you left off." };
  if (position.result) return resultTitle(position.result, players);
  if (match.status !== "active" || !turn) return { title: "Game over", detail: "" };
  if (turn.phase === "secret") {
    return { title: "Choose your secret word", detail: `Once it’s locked, ${name} gets a secret from the same category. Neither of you can change yours.` };
  }
  if (turn.phase === "judging" && turn.guess) {
    return { title: "Is that it?", detail: `${name} guessed “${turn.guess.text}”. Only you can say if that’s your secret word.` };
  }
  if (turn.status === "failed") {
    const detail = turn.phase === "answering"
      ? `${name} couldn’t answer that just now. ${turn.can_retry ? "Try again, or ask something else." : "Ask something else."}`
      : `${name} couldn’t take their turn just now. ${turn.can_retry ? "Try again, or skip it and take yours." : "Skip it and take yours."}`;
    return { title: "Hold on", detail: `${detail} No attempt was used.` };
  }
  if (turn.phase === "answering") {
    if (turn.seat === COMPANION) return { title: "Your answer", detail: "Answer Yes, No, Sometimes or Not sure about your secret word." };
    return { title: `${name} is answering`, detail: thinking(match, players) || "One moment…" };
  }
  const alone = position.remaining?.[other(turn.seat)] === 0;
  if (turn.seat === YOU) {
    return { title: "Your turn", detail: `Ask a yes-or-no question about ${name}’s secret, or make a guess.${alone ? ` ${name} has no attempts left, so you play on.` : ""}` };
  }
  return { title: `${name}’s turn`, detail: thinking(match, players) || (alone ? "You have no attempts left, so you answer until the end." : "") };
}

export function resultTitle(result, players) {
  const name = nameOf(players, COMPANION);
  const on = seat => result.attempts?.[seat];
  if (result.outcome === "win") return { title: "You win!", detail: `You guessed ${name}’s secret on attempt ${on(YOU)}.` };
  if (result.outcome === "loss") return { title: `${name} wins`, detail: `${name} guessed your secret on attempt ${on(COMPANION)}.` };
  if (result.outcome === "draw") return { title: "It’s a draw", detail: "Neither secret was guessed in twenty attempts each." };
  return { title: "Game ended", detail: "" };
}

// A line of the conversation as the page shows it. A question or guess says whose secret it's about, so
// clues about the two secrets never mix.
export function line(event, players) {
  const base = { id: event.seq, turn: event.turn, speaker: event.speaker, name: nameOf(players, event.speaker), you: event.speaker === YOU,
    text: event.text ?? "", tag: "", prompt: "", about: "", crisis: Boolean(event.crisis) };
  switch (event.type) {
    case "locked":
      return { ...base, text: "I’ve locked my secret word." };
    case "opening":
      return base;
    case "question":
      return { ...base, tag: `Question ${event.n}`, prompt: event.question, about: secretOf(players, other(event.speaker)) };
    case "answer":
      return { ...base, tag: answerName(event.answer), text: event.text || answerName(event.answer), about: secretOf(players, event.speaker) };
    case "guess":
      return { ...base, tag: "Guess", prompt: event.guess, about: secretOf(players, other(event.speaker)) };
    case "verdict":
      return { ...base, tag: event.correct ? "Right" : "Not it",
        text: event.text || (event.correct ? `Yes! It’s ${event.guess}.` : `No, it isn’t ${event.guess}.`) };
    case "reveal": {
      const theirs = event.answers?.[COMPANION];
      return { ...base, tag: "Reveal", text: event.text || (theirs ? `My secret word was ${theirs}.` : "") };
    }
    case "skipped":
      return { ...base, text: event.phase === "answering" ? "Couldn’t answer that one. Ask something else." : "Passed this turn." };
    case "missed":
      return { ...base, text: "Couldn’t reply just now." };
    case "message":
      return { ...base, tag: event.speaker === YOU ? `To ${nameOf(players, COMPANION)}` : "" };
    default:
      return base;
  }
}

// How the companion's words are paced in the conversation, in milliseconds. Presentation only: the server
// answers at once, and the page only holds its lines back. Each companion line goes up a while after the
// line before it, somewhere in `gap`.
export const CLUE_PACE = { gap: [2000, 5000] };

// Whether a line waits its turn: the companion's own words do. The user's lines, and a companion's with
// nothing written, show at once.
export const paced = event => event.speaker !== YOU && event.type !== "missed" && Boolean(event.text || event.question || event.guess);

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

// Ending also blanks the text of every question and guess. The page keeps the words it was shown, in the
// clue lists and the result's guesses, until the user leaves, as it keeps the conversation.
export function keepWritten(next, shown) {
  if (!next.erased || isLegacy(next) || !shown?.log?.length) return next;
  const said = new Map(shown.log.map(entry => [`${entry.seat}:${entry.n}`, entry.text]));
  const log = next.log.map(entry => entry.text ? entry : { ...entry, text: said.get(`${entry.seat}:${entry.n}`) ?? "" });
  if (!next.result) return { ...next, log };
  const made = log.filter(entry => entry.kind === "guess");
  const guesses = next.result.guesses.map((guess, i) => guess.text ? guess : { ...guess, text: made[i]?.text ?? "" });
  const winning = next.result.winning_guess ?? guesses.find(guess => guess.correct)?.text;
  return { ...next, log, result: { ...next.result, guesses, winning_guess: winning || null } };
}

// What the counters and clue lists may show while answers and verdicts are still waiting to go up: each
// player's attempts without those, and their clues before the first one held back.
export function shownSoFar(position, waiting) {
  const held = [YOU, COMPANION].map(seat => waiting.filter(event => (event.type === "answer" || event.type === "verdict") && event.by === seat));
  const used = held.map((events, seat) => Math.max(0, position.attempts[seat] - events.length));
  const first = held.map(events => Math.min(...events.map(event => event.n), Infinity));
  return { used, log: position.log.filter(entry => entry.n < first[entry.seat]) };
}

// The clues about one player's secret: the other player's questions and guesses, in order.
export function cluesAbout(log, holder, players) {
  return log.filter(entry => entry.seat === other(holder)).map(entry => entry.kind === "question"
    ? { n: entry.n, text: entry.text, answer: answerName(entry.answer), mark: entry.answer }
    : { n: entry.n, text: `Guess: ${entry.text}`, answer: entry.correct ? "Right" : "Not it", mark: entry.correct ? "right" : "wrong",
      who: nameOf(players, entry.seat) });
}

// The note on a player's card: whose turn it is, who won, or who has run out.
export function seatNote(position, seat, players) {
  const { result, turn } = position;
  if (result) {
    if (result.outcome === "draw") return "Draw";
    return result.winner === seat ? (seat === YOU ? "You won" : "Won") : "";
  }
  if (!turn || turn.phase === "secret") return seat === YOU && turn ? "Choosing a secret" : "";
  if (position.remaining?.[seat] === 0) return "No attempts left";
  if (turn.phase === "answering" && turn.seat !== seat) return seat === YOU ? "Your answer" : "Answering";
  if (turn.phase === "judging" && turn.seat !== seat) return "Judging the guess";
  if (turn.seat === seat) return seat === YOU ? "Your turn" : `${nameOf(players, seat)}’s turn`;
  return "";
}

// Each player's game, side by side, for the result.
export function resultFacts(result) {
  return [
    { label: "Attempts used", values: result.attempts.map(count => `${count} of ${MAX_ATTEMPTS}`) },
    { label: "Clue questions", values: result.clues.map(String) },
    { label: "Wrong guesses", values: result.wrong.map(String) },
  ];
}

export function talkFailure(error) {
  if (EXPLAINED.has(error?.code)) return error.message;
  return gameFailure(error);
}

// A history row: where the game got to, and what came of it. `nameOf` names a companion by key.
export function mysterySummary(item, nameOf = () => "Your companion") {
  const { phase, attempts, max_attempts: most, result } = item.position;
  if (isLegacy(item.position)) {
    const status = item.status === "completed" ? (result === "solved" ? "Solved" : result === "unsolved" ? "Not solved" : "Ended early")
      : item.status === "abandoned" ? "Ended early" : "Old rules: end it to play again";
    return { status, played: `${attempts} of ${most} attempts used` };
  }
  const name = nameOf(item.companions?.[0] ?? item.companion);
  const status = item.status === "abandoned" ? "Ended early"
    : item.status === "completed" ? (result === "win" ? "You won" : result === "loss" ? `${name} won` : result === "draw" ? "Draw" : "Ended early")
      : phase === "secret" ? "Choosing a secret"
        : item.status === "paused" ? "Paused" : "In progress";
  return { status, played: `Attempts: you ${attempts[YOU]}, ${name} ${attempts[COMPANION]} of ${most}` };
}
