import { joinNames, ordinal } from "./ludo.js";

// Display helpers for Quiz Battle. The server picks the questions, keeps the time, marks every
// answer and decides the result; these functions only describe what it returned. The browser
// never learns an answer before the question closes.

export const QUIZ_CATEGORIES = [
  { key: "mixed", name: "Surprise Me", description: "A bit of everything, shared out evenly" },
  { key: "movie", name: "Movie Trivia", description: "Films, stars and famous scenes" },
  { key: "movie-clue", name: "Guess the Movie", description: "Name the film from a few clues" },
  { key: "object-guess", name: "Guess the Object", description: "Everyday things, described sideways" },
  { key: "nostalgia", name: "Back to Childhood", description: "Games, snacks and shows from growing up" },
  { key: "brain-teasers", name: "Brain Teasers", description: "Riddles that need a second look" },
];

export const QUIZ_LENGTHS = [
  { value: 5, name: "Quick", detail: "5 questions" },
  { value: 10, name: "Classic", detail: "10 questions" },
  { value: 20, name: "Extended", detail: "20 questions" },
];

export const DEFAULT_QUIZ = { category: "mixed", length: 10 };

export function letter(id) {
  return id.toUpperCase();
}

export function optionText(question, id) {
  return question?.options.find(option => option.id === id)?.text ?? "";
}

// Whole seconds left before `deadlineAt` (epoch ms on this device's clock), never below zero.
export function secondsLeft(deadlineAt, now) {
  return Math.max(0, Math.ceil((deadlineAt - now) / 1000));
}

export function averageTime(ms) {
  return ms == null ? "–" : `${(ms / 1000).toFixed(1)} s`;
}

export function pointsText(points) {
  return `${points} ${points === 1 ? "point" : "points"}`;
}

function name(player) {
  return player.seat === 0 ? "You" : player.name;
}

// Who hasn't locked in yet, while a question is open. Only whether they have, never what.
export function stillThinking(position, players) {
  return (position.locked ?? []).flatMap((done, seat) => done || !players[seat] ? [] : [players[seat]]);
}

export function quizStatus(match, players) {
  const { position } = match;
  if (match.status === "paused") return { title: "Paused", detail: "Resume when you’re ready for the next question." };
  if (position.phase === "ready") return { title: "Ready when you are", detail: `${position.length} questions · ${position.category_name}` };
  if (position.phase === "question") {
    const waiting = stillThinking(position, players).filter(player => player.seat !== 0);
    if (position.my_answer) {
      return { title: "Locked in", detail: waiting.length ? `Waiting for ${joinNames(waiting.map(player => player.name))}` : "Everyone has answered" };
    }
    return { title: "Choose an answer", detail: `Question ${position.number} of ${position.length}` };
  }
  const mine = position.reveal?.answers[0];
  const title = mine?.correct ? "Right answer!" : mine?.option ? "Not this time" : "Time ran out";
  return { title, detail: `Question ${position.number} of ${position.length}` };
}

// What the reveal says, in a sentence: the answer, then each player's choice.
export function revealText(position, players) {
  const { reveal, question } = position;
  if (!reveal) return "";
  const answer = `The answer was ${letter(reveal.answer)}: ${optionText(question, reveal.answer)}.`;
  const choices = reveal.answers.map(({ seat, option, correct }) => {
    const who = name(players[seat]);
    if (!option) return `${who} didn’t answer.`;
    return correct ? `${who} got it right.` : `${who} chose ${letter(option)}.`;
  });
  return [answer, ...choices].join(" ");
}

// Seats sharing first place, from the server's standings.
export function winners(position) {
  return position.seats.filter(seat => seat.rank === 1).map(seat => seat.seat);
}

export function resultTitle(match, players) {
  if (match.status === "abandoned") return "Quiz ended early";
  const top = winners(match.position);
  if (top.length === 1) return top[0] === 0 ? "You won!" : `${players[top[0]].name} won`;
  const others = top.filter(seat => seat !== 0).map(seat => players[seat].name);
  return top.includes(0) ? `You tied with ${joinNames(others)}` : `${joinNames(others)} tied for first`;
}

// The line a saved or finished quiz gets in the lists. `nameOf` turns a companion key into a name.
export function quizSummary(item, nameOf) {
  const { position } = item;
  const progress = position.number ? `question ${position.number} of ${position.length}` : "not started";
  if (item.status === "paused") return `Paused · ${progress}`;
  if (item.status === "active") return `In progress · ${progress}`;
  if (item.status === "abandoned") return "Ended early";
  const [mine, ...theirs] = position.points;
  const points = pointsText(mine);
  if (item.outcome === "win") return `You won · ${points}`;
  if (item.outcome === "draw") return `Shared first place · ${points}`;
  if (theirs.length === 1) return `${nameOf(item.companions[0])} won · ${points}`;
  return `You came ${ordinal(1 + theirs.filter(value => value > mine).length)} · ${points}`;
}
