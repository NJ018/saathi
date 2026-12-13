import { joinNames } from "./ludo.js";
import { gameFailure } from "./tictactoe.js";

// Truth or Dare: the server keeps the turn, the conversation and every rule. The page shows them,
// sends the user's moves, and asks for each companion line the server has planned (POST /speak),
// one at a time.

export const TRUTH_OR_DARE = "truth-or-dare";
const KINDS = { truth: "Truth", dare: "Dare" };
// Failures whose own message says what to do next.
const EXPLAINED = new Set(["companion_unavailable", "turn_budget_spent", "game_chat_limit", "prompts_exhausted", "not_at_table",
  "usage_limit_reached"]);

export const kindName = kind => KINDS[kind] ?? "";

export function article(kind) {
  return kind === "truth" ? "a truth" : kind === "dare" ? "a dare" : "a challenge";
}

// Whether a companion line is waiting to be written, and can still be.
export function lineDue(match) {
  const turn = match.position.turn;
  return match.status === "active" && Boolean(turn?.steps.length) && !turn.stuck;
}

export function nameOf(players, seat, { you = "You" } = {}) {
  return seat === 0 ? you : players[seat]?.name ?? "A companion";
}

// What the next speaker is doing, for their thinking indicator.
export function thinking(match, players) {
  const turn = match.position.turn;
  const step = turn?.steps[0];
  if (!step) return "";
  const name = nameOf(players, step.speaker);
  if (step.role === "ask") return `${name} is writing ${article(turn.kind)} for ${nameOf(players, turn.active, { you: "you" })}…`;
  if (step.role === "perform") return turn.kind === "dare" ? `${name} is taking the dare…` : `${name} is answering…`;
  return `${name} is replying…`;
}

export function countsText(counts) {
  const parts = [[counts.truths, "truth", "truths"], [counts.dares, "dare", "dares"], [counts.skipped, "skipped", "skipped"]]
    .filter(([count]) => count).map(([count, one, many]) => `${count} ${count === 1 ? one : many}`);
  return parts.length ? joinNames(parts) : "no turns played";
}

export function durationText(seconds) {
  if (seconds == null) return "";
  if (seconds < 60) return "under a minute";
  const minutes = Math.round(seconds / 60);
  return minutes === 1 ? "about a minute" : `about ${minutes} minutes`;
}

// The headline under the conversation: whose turn it is and what they can do.
export function turnStatus(match, players) {
  const { position } = match;
  const turn = position.turn;
  if (match.status === "completed") return { title: "Game over", detail: "" };
  if (match.status === "abandoned") return { title: "Ended early", detail: "" };
  if (match.status === "paused") return { title: "Paused", detail: "Resume to carry on where you left off." };
  if (!turn) return { title: "Ready when you are", detail: "Start the first turn. Everyone gets one before anyone goes again." };
  const active = nameOf(players, turn.active);
  const asker = turn.asker == null ? "" : nameOf(players, turn.asker);
  const whose = turn.active === 0 ? "Your turn" : `${active}’s turn`;
  switch (turn.phase) {
    case "choose": return { title: whose, detail: "Truth or dare? You can skip without a reason." };
    case "challenge": return { title: whose, detail: `${active} picked ${kindName(turn.kind)}. Write one, or let someone else ask.` };
    case "respond": return { title: whose, detail: `${asker} asked you ${article(turn.kind)}. Answer, or skip it.` };
    case "replies":
      return turn.stuck
        ? { title: whose, detail: "That’s all the replies this turn can have. Skip ahead to carry on." }
        : { title: whose, detail: thinking(match, players) };
    default:
      return turn.result === "skipped"
        ? { title: "Skipped", detail: "No problem. Start the next turn when you’re ready." }
        : { title: "Turn done", detail: position.moves.includes("say") ? "Keep talking, or start the next turn." : "Start the next turn when you’re ready." };
  }
}

// A line of the conversation as the page shows it, or null for one it shows another way.
export function line(event, players, turnKinds = {}) {
  if (event.type === "turn") {
    return { id: event.seq, divider: true, text: `Turn ${event.turn} · ${event.speaker === 0 ? "Your turn" : `${nameOf(players, event.speaker)}’s turn`}` };
  }
  const to = event.to?.length ? (event.to[0] === "everyone" ? "everyone" : nameOf(players, event.to[0], { you: "you" })) : "";
  let tag = "";
  if (event.type === "pick") tag = `Picked ${kindName(event.kind)}`;
  if (event.type === "challenge") tag = `${kindName(event.kind ?? turnKinds[event.turn])} for ${to}`;
  if (event.type === "skip") tag = "Skipped";
  if (event.type === "message" && to) tag = `To ${to}`;
  return { id: event.seq, speaker: event.speaker, name: nameOf(players, event.speaker), you: event.speaker === 0,
    intro: event.intro ?? "", text: event.text, tag, challenge: event.type === "challenge", crisis: Boolean(event.crisis) };
}

export function talkFailure(error) {
  if (EXPLAINED.has(error?.code)) return error.message;
  return gameFailure(error);
}

// A history row: where the game got to, and what was played.
export function truthSummary(item) {
  const { turn, counts } = item.position;
  const status = item.status === "completed" ? "Finished" : item.status === "abandoned" ? "Ended early"
    : item.status === "paused" ? `Paused on turn ${turn}` : turn ? `Turn ${turn}` : "Not started";
  return { status, played: countsText(counts) };
}
