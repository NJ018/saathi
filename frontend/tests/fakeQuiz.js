// Quiz Battle for the fake /games server. Questions come from a fixed script, companions answer
// as `picks` says (by default the first companion is right and the others choose the next
// letter), and a question closes as soon as the user answers. A question opened with a deadline of
// 0 has run out of time: the next POST /companion-move closes it without the user's answer.

export const QUIZ = { key: 'quiz-battle', name: 'Quiz Battle', player_counts: [2, 3, 4], default_level: 'standard',
  first_player: ['human', 'companion', 'random'], colours: [],
  levels: [{ key: 'standard', label: 'Standard', description: 'The same questions and time for everyone.' }] };

const TONES = ['lilac', 'peach', 'sage', 'honey'];
const NAMES = { mixed: 'Surprise Me', movie: 'Movie Trivia', 'movie-clue': 'Guess the Movie', 'object-guess': 'Guess the Object',
  nostalgia: 'Back to Childhood', 'brain-teasers': 'Brain Teasers' };
const SPREAD = ['movie', 'movie-clue', 'object-guess', 'nostalgia', 'brain-teasers'];

function question(category, number) {
  return { category, text: `${NAMES[category]} question ${number}?`, answer: 'b', seconds: 30,
    options: ['a', 'b', 'c', 'd'].map(id => ({ id, text: `Choice ${id.toUpperCase()} for ${number}` })) };
}

function score() {
  return { points: 0, right: 0, wrong: 0, missed: 0, streak: 0, best: 0, answered: 0, time_ms: 0 };
}

export function newQuiz({ category = 'mixed', length = 10, companions }) {
  const questions = Array.from({ length }, (_, index) =>
    question(category === 'mixed' ? SPREAD[index % SPREAD.length] : category, index + 1));
  const seats = companions.length + 1;
  return { category, length, questions: questions.map(item => ({ ...item, answers: Array(seats).fill(null), deadline: null })),
    index: -1, phase: 'ready', scores: Array.from({ length: seats }, score) };
}

export const tonesFor = count => TONES.slice(0, count);

function publicQuestion(item) {
  return { category: item.category, category_name: NAMES[item.category], text: item.text, options: item.options, seconds: item.seconds };
}

function revealed(item) {
  return { answer: item.answer, answers: item.answers.map((given, seat) => ({ seat, option: given?.option ?? null,
    correct: given?.option === item.answer, points: given?.option === item.answer ? 100 : 0, ms: given?.ms ?? null })) };
}

function standings(quiz) {
  return quiz.scores.map((tally, seat) => ({ seat, rank: 1 + quiz.scores.filter(other => other.points > tally.points).length,
    points: tally.points, right: tally.right, wrong: tally.wrong, missed: tally.missed, streak: tally.streak, best: tally.best,
    average_ms: tally.answered ? Math.floor(tally.time_ms / tally.answered) : null }));
}

export function quizView(quiz, live) {
  const item = quiz.questions[quiz.index];
  const out = { schema: 1, category: quiz.category, category_name: NAMES[quiz.category], length: quiz.length, phase: quiz.phase,
    number: quiz.index + 1, question: item ? publicQuestion(item) : null, seats: standings(quiz), locked: null, my_answer: null,
    deadline_in_ms: null, refresh_in_ms: null, reveal: null, review: null };
  if (!item) return out;
  out.my_answer = item.answers[0]?.option ?? null;
  if (quiz.phase === 'question') {
    if (live) {
      out.locked = item.answers.map(Boolean);
      out.deadline_in_ms = item.deadline;
      out.refresh_in_ms = item.deadline;
    }
    return out;
  }
  out.reveal = revealed(item);
  if (quiz.phase === 'over') {
    out.review = quiz.questions.slice(0, quiz.index + 1).map((asked, index) => ({ number: index + 1, ...publicQuestion(asked), ...revealed(asked) }));
  }
  return out;
}

export function quizPreview(quiz) {
  return { category: quiz.category, category_name: NAMES[quiz.category], length: quiz.length, number: quiz.index + 1,
    phase: quiz.phase, points: quiz.scores.map(tally => tally.points) };
}

export function openNext(quiz, deadline) {
  quiz.index += 1;
  quiz.phase = 'question';
  quiz.questions[quiz.index].deadline = deadline;
}

export function answer(quiz, option) {
  quiz.questions[quiz.index].answers[0] = { option, ms: 4000 };
}

// Companions answer, everyone is marked and the question closes. Returns the facts.
export function close(quiz, picks) {
  const item = quiz.questions[quiz.index];
  item.answers.forEach((given, seat) => {
    if (seat === 0) return;
    const option = picks ? picks[seat - 1] : seat === 1 ? item.answer : 'c';
    item.answers[seat] = option ? { option, ms: 2000 + seat * 1000 } : null;
  });
  item.answers.forEach((given, seat) => {
    const tally = quiz.scores[seat];
    if (!given) {
      tally.missed += 1;
      tally.streak = 0;
      return;
    }
    tally.answered += 1;
    tally.time_ms += given.ms;
    if (given.option === item.answer) {
      Object.assign(tally, { points: tally.points + 100, right: tally.right + 1, streak: tally.streak + 1 });
      tally.best = Math.max(tally.best, tally.streak);
    } else {
      Object.assign(tally, { wrong: tally.wrong + 1, streak: 0 });
    }
  });
  quiz.phase = quiz.index + 1 === quiz.length ? 'over' : 'reveal';
}

export function quizResult(quiz) {
  const top = Math.max(...quiz.scores.map(tally => tally.points));
  const leaders = quiz.scores.flatMap((tally, seat) => tally.points === top ? [seat] : []);
  return leaders.length === 1 && leaders[0] === 0 ? 'win' : leaders.includes(0) ? 'draw' : 'loss';
}
