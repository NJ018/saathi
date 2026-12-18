import { joinNames } from "./ludo.js";
import { gameFailure } from "./tictactoe.js";
import { CHOICE_PACE, LETTERS, due, lineDelay, nameOf, paced } from "./wouldYouRather.js";

// Love Talk: the server keeps the scenario, both choices and every rule. The page shows them, sends the user's
// moves, and asks the server (POST /speak) for what the partner owes: its hidden choice while a scenario is open,
// then each line after the reveal. It works like Would You Rather for two, so it shares that game's helpers and
// pacing: the partner's words go up 2–5 seconds after the line before them (`CHOICE_PACE`), presentation only.

export const LOVE_TALK = "love-talk";
export { CHOICE_PACE, LETTERS, due, lineDelay, paced };
const art = `${import.meta.env?.BASE_URL ?? "/"}images/games/love-talk/`;

// `key` names the artwork; `mode` is the server's name for it (app.games.love_talk.bank.MODES).
export const MODES = [
  { key: "bare-minimum", mode: "bare_minimum", name: "Bare Minimum or Special Treatment",
    description: "Is a romantic gesture a basic expectation, or something extra special?" },
  { key: "flags", mode: "red_flag_green_flag", name: "Red Flag or Green Flag",
    description: "Weigh up relationship habits, big and small." },
  { key: "cute-cringe", mode: "cute_or_cringe", name: "Cute or Cringe",
    description: "React to the funny, the cheesy and the sweet." },
  { key: "romantic-overrated", mode: "romantic_or_overrated", name: "Romantic or Overrated",
    description: "Share what you really think of the classic gestures." },
  { key: "sweet-too-much", mode: "sweet_or_too_much", name: "Sweet or Too Much",
    description: "Find the line between affectionate and a bit much." },
  { key: "love-language", mode: "love_language", name: "Love Language",
    description: "Compare the ways you like to give and receive affection." },
].map(mode => ({ ...mode, image: `${art}${mode.key}.webp` }));   // a 1200×428 WebP of the root PNG for each mode

export const modeByKey = new Map(MODES.map(mode => [mode.key, mode]));
export const modeOf = name => MODES.find(mode => mode.mode === name) ?? null;

// The Partner companion the app already chose for this account, if the user is eligible for one.
export const partnerOf = companions => companions.find(companion => companion.category?.key === "partner") ?? null;

// Failures whose own message says what to do next.
const EXPLAINED = new Set(["companion_unavailable", "turn_budget_spent", "game_chat_limit", "scenarios_exhausted", "not_a_partner",
  "forbidden", "usage_limit_reached"]);

export function talkFailure(error) {
  if (EXPLAINED.has(error?.code)) return error.message;
  return gameFailure(error);
}

// The partner's choice on this round once it is revealed, and the line that explains it.
export function partnerVote(match) {
  const round = match.position.round;
  if (!round?.revealed) return null;
  return match.position.events.find(event => event.type === "vote" && event.round === round.number && event.speaker !== 0) ?? null;
}

// The headline above the scenario. `shown` says whether the partner's answer is on screen yet: the page holds it
// back for a moment after the reveal, and says the partner is still thinking until then.
export function roundStatus(match, partner, shown = true) {
  const round = match.position.round;
  if (match.status === "completed") return { title: "Thanks for playing", detail: "" };
  if (match.status === "abandoned") return { title: "Ended early", detail: "" };
  if (match.status === "paused") return { title: "Paused", detail: "Resume to carry on where you left off." };
  if (!round) return { title: "Ready when you are", detail: "Show the first scenario when you’re ready." };
  if (round.result === "skipped") return { title: "Skipped", detail: "No problem. Show the next scenario when you’re ready." };
  if (round.phase === "voting") {
    const voter = round.voters[0];
    if (voter?.status === "failed") {
      return { title: `${partner} couldn’t answer`, detail: voter.can_retry ? "Try again, or skip this one." : "Skip this one to carry on." };
    }
    if (round.my_choice == null) {
      return { title: "Your turn to choose", detail: `${partner} is choosing too. Neither answer shows until you’ve both chosen.` };
    }
    return { title: `${partner} is thinking…`, detail: "Both answers show together." };
  }
  if (!shown) return { title: `${partner} is thinking…`, detail: "Both answers show together." };
  const mine = round.my_choice;
  const { option: theirs, status } = round.choices.find(choice => choice.seat !== 0) ?? {};
  const after = match.position.moves.includes("say") ? " Talk it over, then move on when you’re ready." : " Move on when you’re ready.";
  if (status === "safety") return { title: "Your answer is in", detail: `${partner} replied in the conversation instead of choosing.${after}` };
  // The fixed modes' labels read as words ("You said Cute"); Love Language's options are whole sentences, which
  // the card already shows, so they go by letter.
  const words = round.question.options.every(option => option.length <= 40 && !/[.!?]$/.test(option));
  const said = letter => words ? `said ${round.question.options[LETTERS.indexOf(letter)]}` : `chose ${letter}`;
  if (!theirs) return { title: "Both answers are in", detail: `You ${said(mine)}.${after}` };
  return { title: "Both answers are in", detail: (mine === theirs ? `You both ${said(mine)}.`
    : `You ${said(mine)}, and ${partner} ${said(theirs)}.`) + after };
}

// A line of the conversation as the page shows it.
export function line(event, players) {
  const base = { id: event.seq, round: event.round, speaker: event.speaker, name: nameOf(players, event.speaker), you: event.speaker === 0 };
  if (event.type === "question") return { ...base, question: true, text: event.text, options: event.options ?? [] };
  if (event.type === "choice" || event.type === "vote") {
    // The user's line is their answer; the partner's is why it chose, with its answer under it.
    const tag = !event.option ? "" : base.you ? "Your answer" : `Chose ${event.option}`;
    const text = event.text || (event.option ? `${event.option}: ${event.picked}` : "");
    return { ...base, choice: true, option: event.option ?? null, picked: event.picked ?? "", text, tag, crisis: Boolean(event.crisis) };
  }
  return { ...base, text: event.text, tag: "", crisis: Boolean(event.crisis) };
}

// What became of the scenarios shown, as plain counts: never how often you agreed.
export function countsText(counts) {
  if (!counts.rounds) return "no scenarios yet";
  const parts = [[counts.answered, "answered"], [counts.skipped, "skipped"]].filter(([count]) => count)
    .map(([count, word]) => `${count} ${word}`);
  return `${counts.rounds} ${counts.rounds === 1 ? "scenario" : "scenarios"}${parts.length ? `, ${joinNames(parts)}` : ""}`;
}

// A history row: where the game got to, and what was played.
export function loveTalkSummary(item) {
  const { round, counts, mode } = item.position;
  const status = item.status === "completed" ? "Finished" : item.status === "abandoned" ? "Ended early"
    : item.status === "paused" ? `Paused on scenario ${round}` : round ? `Scenario ${round}` : "Not started";
  return { status, played: [modeOf(mode)?.name, countsText(counts)].filter(Boolean).join(", ") };
}
