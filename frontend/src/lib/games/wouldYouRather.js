import { joinNames } from "./ludo.js";
import { vary } from "./ludoPace.js";
import { gameFailure } from "./tictactoe.js";

// Would You Rather: the server keeps the question, everyone's choices and every rule. The page shows them,
// sends the user's moves, and asks the server (POST /speak) for whatever the companions owe: every hidden
// choice at once while a question is open, then each planned line after the reveal, one at a time.

export const WOULD_YOU_RATHER = "would-you-rather";
export const LETTERS = ["A", "B"];
export const DEFAULT_CATEGORY = "mixed";
// `alone`: only for one companion and an adult player, so a table of more can't choose it.
export const CHOICE_CATEGORIES = [
  { key: "mixed", name: "Surprise Me" },
  { key: "funny_relatable", name: "Funny & relatable" },
  { key: "friendship_loyalty", name: "Friendship & loyalty" },
  { key: "family_parents", name: "Family & parents" },
  { key: "emotional_choices", name: "Emotional choices" },
  { key: "logical_dilemmas", name: "Logical dilemmas" },
  { key: "moral_ethics", name: "Moral & ethical" },
  { key: "career_money", name: "Career & money" },
  { key: "childhood_nostalgia", name: "Childhood & nostalgia" },
  { key: "travel_adventure", name: "Travel & adventure" },
  { key: "entertainment_gaming", name: "Entertainment & gaming" },
  { key: "lifestyle_everyday", name: "Lifestyle & everyday" },
  { key: "superpowers_fantasy", name: "Superpowers & fantasy" },
  { key: "love_romance", name: "Love & romance", alone: true },
  { key: "impossible_choices", name: "Impossible choices", alone: true },
];
// Failures whose own message says what to do next.
const EXPLAINED = new Set(["companion_unavailable", "turn_budget_spent", "game_chat_limit", "questions_exhausted", "no_questions",
  "not_at_table", "same_options", "usage_limit_reached"]);

export const categoryName = key => CHOICE_CATEGORIES.find(category => category.key === key)?.name ?? "";

export function nameOf(players, seat, { you = "You" } = {}) {
  return seat === 0 ? you : players[seat]?.name ?? "A companion";
}

// Whether the server owes the page something it can ask for now.
export function due(match) {
  const round = match.position.round;
  if (match.status !== "active" || !round) return false;
  if (round.phase === "voting") return round.voters.some(voter => voter.status === "thinking");
  return Boolean(round.steps.length) && !round.stuck;
}

const waitingFor = round => round.voters.filter(voter => voter.status === "thinking").map(voter => voter.seat);
const failedVoters = round => round.voters.filter(voter => voter.status === "failed").map(voter => voter.seat);

// What the companions are doing, for the thinking indicator.
export function thinking(match, players) {
  const round = match.position.round;
  if (!round) return "";
  if (round.phase === "voting") {
    const names = waitingFor(round).map(seat => nameOf(players, seat));
    return names.length ? `${joinNames(names)} ${names.length === 1 ? "is" : "are"} choosing…` : "";
  }
  const step = round.steps[0];
  if (!step) return "";
  return `${nameOf(players, step.speaker)} is ${step.role === "react" ? "reacting" : "replying"}…`;
}

// The headline above the question: where the round is and what the user can do.
export function roundStatus(match, players) {
  const { position } = match;
  const round = position.round;
  if (match.status === "completed") return { title: "Game over", detail: "" };
  if (match.status === "abandoned") return { title: "Ended early", detail: "" };
  if (match.status === "paused") return { title: "Paused", detail: "Resume to carry on where you left off." };
  if (!round) return { title: "Ready when you are", detail: "Show the first question, or ask one of your own." };
  if (round.phase === "voting") {
    const failed = failedVoters(round).map(seat => nameOf(players, seat));
    if (round.user_votes && round.my_choice == null) {
      return { title: "Your choice", detail: "Pick one. Nobody’s choice shows until everyone has chosen." };
    }
    if (failed.length && !waitingFor(round).length) {
      return { title: "Almost there", detail: `${joinNames(failed)} couldn’t choose. Try again, or go on without ${failed.length === 1 ? "them" : "them all"}.` };
    }
    const asked = round.mode === "ask" ? nameOf(players, round.to) : "";
    return { title: asked ? `${asked} is choosing` : "Waiting for everyone", detail: thinking(match, players) || "Choices show together." };
  }
  if (round.result === "skipped") return { title: "Skipped", detail: "No problem. Show the next question when you’re ready." };
  if (round.phase === "replies") {
    return round.stuck
      ? { title: "Revealed", detail: "That’s all the replies this round can have. Go on to the next question." }
      : { title: "Revealed", detail: thinking(match, players) };
  }
  return { title: "Revealed", detail: position.moves.includes("say") ? "Talk it over, or go on to the next question." : "Go on to the next question when you’re ready." };
}

// A line of the conversation as the page shows it.
export function line(event, players) {
  const base = { id: event.seq, round: event.round, speaker: event.speaker, name: nameOf(players, event.speaker), you: event.speaker === 0 };
  if (event.type === "question") {
    const to = event.mode === "ask" && event.to?.[0] !== "everyone" ? nameOf(players, event.to[0]) : "";
    return { ...base, question: true, text: event.text, options: event.options ?? [],
      tag: event.source === "custom" ? (to ? `Asked ${to}` : "Asked everyone") : categoryName(event.category) || "Question" };
  }
  if (event.type === "choice" || event.type === "vote") {
    const tag = event.option ? `Chose ${event.option}` : event.crisis ? "" : event.unavailable ? "Couldn’t choose" : "Passed";
    const text = event.text || (event.option ? `${event.option}: ${event.picked}` : event.unavailable ? "Couldn’t answer this one." : "Passed on this one.");
    return { ...base, choice: true, option: event.option ?? null, picked: event.picked ?? "", text, tag, crisis: Boolean(event.crisis) };
  }
  const to = event.to?.length && event.type === "message"
    ? (event.to[0] === "everyone" ? "everyone" : nameOf(players, event.to[0], { you: "you" })) : "";
  return { ...base, text: event.text, tag: to ? `To ${to}` : "", crisis: Boolean(event.crisis) };
}

// How companions' words are paced in the conversation, in milliseconds. Presentation only: the server
// already has every line (the choices are asked for all at once), and the page only holds them back.
// Each companion line goes up a while after the line before it, somewhere in `gap`.
export const CHOICE_PACE = { gap: [2000, 5000] };

// Whether a line waits its turn: a companion's own words do. Questions, the user's lines and a
// companion who couldn't choose (no words) show at once.
export const paced = event => event.speaker !== 0 && event.type !== "question" && Boolean(event.text);

// How long after the line before it this one goes up. Like Ludo's pauses it comes from the line's
// number, so lines differ from one another without any randomness in the browser.
export const lineDelay = seq => vary(CHOICE_PACE.gap, seq);

// Who chose what this round, once it's revealed: [{ letter, text, count, percent, seats }].
export function results(round) {
  if (!round?.revealed || !round.tally) return [];
  return LETTERS.map((letter, index) => ({
    letter, text: round.question.options[index], count: round.tally[letter], percent: round.tally.percent[letter],
    seats: round.choices.filter(choice => choice.option === letter).map(choice => choice.seat),
  }));
}

// What became of the questions shown: answered (the user chose) and skipped.
export function playedText(counts) {
  const parts = [[counts.answered, "answered"], [counts.skipped, "skipped"]].filter(([count]) => count)
    .map(([count, word]) => `${count} ${word}`);
  return parts.length ? joinNames(parts) : "none answered";
}

export function countsText(counts) {
  if (!counts.rounds) return "no questions played";
  return `${counts.rounds} ${counts.rounds === 1 ? "question" : "questions"}, ${playedText(counts)}`;
}

// How the choices fell, as plain game statistics.
export function agreementText(counts) {
  const { agreed, split } = counts;
  const parts = [agreed && `everyone chose the same side ${agreed === 1 ? "once" : `${agreed} times`}`,
    split && `the table split ${split === 1 ? "once" : `${split} times`}`].filter(Boolean);
  if (!parts.length) return "";
  const text = joinNames(parts);
  return `${text[0].toUpperCase()}${text.slice(1)}.`;
}

export function talkFailure(error) {
  if (EXPLAINED.has(error?.code)) return error.message;
  return gameFailure(error);
}

// A history row: where the game got to, and what was played.
export function choiceSummary(item) {
  const { round, counts } = item.position;
  const status = item.status === "completed" ? "Finished" : item.status === "abandoned" ? "Ended early"
    : item.status === "paused" ? `Paused on question ${round}` : round ? `Question ${round}` : "Not started";
  return { status, played: countsText(counts) };
}
