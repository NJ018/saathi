// 20 Questions for the fake /games server, shaped like the server's view: the user (seat 0) and one companion
// (seat 1) each have a secret from the same category and take turns, with twenty attempts each. The
// companion's secret is "Tiger", or "Elephant" when the user's is Tiger, which is also what Pick one for me
// gives the user. Surprise Me is Animals.
// The companion's turn plays the next of `moves`: a question's text, { guess }, or null to fail; by default
// "<Name> question <n>?". It answers the user's questions at once with the next of `answers` ("no" by
// default), as the server does when the facts settle it; { speak: "yes" } instead waits for a request (POST
// /speak) that answers "yes", and { speak: null } makes that request fail. A line is the next of `lines`, or
// "<Name> line <n>". The companion may guess after `threshold` answered questions of its own.
// legacyGame() is a match saved under the old one-host rules: shown, listed and ended, nothing else.

export const MYSTERY = { key: '20-questions', name: '20 Questions', player_counts: [2], default_level: 'standard',
  first_player: ['human'], colours: [],
  levels: [{ key: 'standard', label: 'Standard', description: 'You and your companion each have twenty attempts.' }] };

const MAX = 20;
const TRIES = 3;
const YOU = 0;
const COMPANION = 1;
const ANSWER_WORDS = { yes: 'Yes', no: 'No', sometimes: 'Sometimes', unknown: 'Not sure' };
const OLD_RULES = 'This game was saved under the old 20 Questions rules and can’t be continued. End it and start a new one.';
const capital = key => key[0].toUpperCase() + key.slice(1);
const other = seat => (seat === YOU ? COMPANION : YOU);

export function newGame(companions, setup = {}, now = 0, { threshold = 2 } = {}) {
  const category = setup.category && setup.category !== 'surprise' ? setup.category : 'animals';
  const game = { players: ['user', ...companions], setup: { category: setup.category ?? 'surprise' }, category, mysteries: [null, null],
    threshold, attempts: [0, 0], clues: [0, 0], turn: null, log: [], events: [], seq: 0, result: null, winner: null, ended: false,
    erased: false, started: now, endedAt: null, written: 0, deferred: undefined,
    counts: { questions: 0, guesses: 0, wrong: 0, skipped: 0, talk: 0, failed: 0 } };
  if (setup.secret) lock(game, { answer: setup.secret, aliases: setup.aliases ?? [], source: 'custom' });
  else game.turn = newTurn(1, YOU, 'secret');
  return game;
}

export function legacyGame(companions, now = 0) {
  return { legacy: true, players: ['user', ...companions], attempts: 3, result: null, ended: false, erased: false, started: now, endedAt: null };
}

function newTurn(number, seat, phase) {
  return { number, seat, phase, status: 'ready', tries: 0, question: null, guess: null, steps: [], talks: 0, used: 0 };
}

function record(game, speaker, type, text = '', extra = {}) {
  game.seq += 1;
  game.events.push({ seq: game.seq, turn: game.turn?.number ?? 0, speaker, type, text, ...extra });
}

const left = (game, seat) => MAX - game.attempts[seat];
const named = (game, seat) => game.players[seat] === 'user' ? 'You' : capital(game.players[seat]);
const names = (game, seat) => [game.mysteries[seat].answer, ...game.mysteries[seat].aliases].map(name => name.toLowerCase());

function lock(game, mine) {
  game.mysteries[YOU] = mine;
  game.mysteries[COMPANION] = { answer: mine.answer.toLowerCase() === 'tiger' ? 'Elephant' : 'Tiger', aliases: [], source: 'bank' };
  game.turn = newTurn((game.turn?.number ?? 0) + 1, YOU, 'acting');
  record(game, YOU, 'locked', '', { category: game.category });
  record(game, COMPANION, 'opening', `${named(game, COMPANION)} has a secret too. You go first!`, { category: game.category });
}

function next(game) {
  const seat = game.turn.seat;
  if (left(game, YOU) <= 0 && left(game, COMPANION) <= 0) return finish(game, 'draw');
  game.turn = newTurn(game.turn.number + 1, left(game, other(seat)) > 0 ? other(seat) : seat, 'acting');
  return null;
}

function finish(game, result) {
  game.result = result;
  const [mine, theirs] = game.mysteries.map(mystery => mystery?.answer ?? '');
  Object.assign(game.turn, { phase: 'over', status: 'ready', question: null, guess: null, steps: [], used: 0 });
  record(game, COMPANION, 'reveal', result !== 'win' && theirs ? `My secret word was ${theirs}!` : '',
    { answers: [mine, theirs], result, winner: game.winner });
  if (result !== 'ended') game.turn.steps = [{ speaker: COMPANION, role: 'react', optional: true }];
}

function ask(game, seat, question, text) {
  record(game, seat, 'question', text, { question, n: game.attempts[seat] + 1 });
  Object.assign(game.turn, { question: { text: question, by: seat }, phase: 'answering', status: 'ready', tries: 0 });
}

function answer(game, given, text) {
  const asker = game.turn.question.by;
  game.attempts[asker] += 1;
  game.clues[asker] += 1;
  game.counts.questions += 1;
  const n = game.attempts[asker];
  game.log.push({ n, seat: asker, kind: 'question', text: game.turn.question.text, answer: given });
  record(game, other(asker), 'answer', text, { answer: given, n, by: asker });
  game.turn.question = null;
  return next(game);
}

function guess(game, seat, text, said) {
  game.turn.guess = { text, by: seat };
  record(game, seat, 'guess', said, { guess: text, n: game.attempts[seat] + 1 });
  const holder = other(seat);
  const lower = text.toLowerCase();
  if (names(game, holder).includes(lower)) return judged(game, true);
  if (holder === YOU && game.mysteries[YOU].source === 'custom' && names(game, holder).some(name => lower.includes(name))) {
    Object.assign(game.turn, { phase: 'judging', status: 'ready' });
    return null;
  }
  return judged(game, false);
}

function judged(game, correct) {
  const { guess: made } = game.turn;
  const seat = made.by;
  game.attempts[seat] += 1;
  game.counts.guesses += 1;
  const n = game.attempts[seat];
  game.log.push({ n, seat, kind: 'guess', text: made.text, correct });
  record(game, other(seat), 'verdict', other(seat) === YOU ? '' : correct ? 'Yes, that’s it!' : 'Nope, not that.',
    { correct, n, guess: made.text, by: seat });
  game.turn.guess = null;
  if (correct) {
    game.winner = seat;
    return finish(game, seat === YOU ? 'win' : 'loss');
  }
  game.counts.wrong += 1;
  return next(game);
}

export function owed(game) {
  const { turn } = game;
  if (game.legacy || game.ended || !turn) return null;
  if (turn.steps.length) return { kind: 'line', seat: turn.steps[0].speaker, role: turn.steps[0].role };
  if (turn.status !== 'ready') return null;
  if (turn.phase === 'acting' && turn.seat === COMPANION) return { kind: 'action', seat: COMPANION };
  if (turn.phase === 'answering' && turn.seat === YOU) return { kind: 'answer', seat: COMPANION };
  return null;
}

export function moves(game) {
  if (game.legacy) return game.ended ? [] : ['end'];
  const { turn } = game;
  if (game.ended) return [];
  if (!turn || turn.phase === 'over') return ['end'];
  if (turn.phase === 'secret') return ['secret'];
  return [
    ...(turn.phase === 'acting' && turn.seat === YOU ? ['question', 'guess'] : []),
    ...(turn.phase === 'answering' && turn.seat === COMPANION ? ['host_answer'] : []),
    ...(turn.phase === 'judging' ? ['judge'] : []),
    ...(turn.status === 'failed' ? [...(turn.tries < TRIES ? ['retry'] : []), 'skip'] : []),
    ...(turn.talks < 3 ? ['say'] : [])];
}

const wrong = game => [YOU, COMPANION].map(seat => game.log.filter(entry => entry.seat === seat && entry.kind === 'guess' && !entry.correct).length);

function resultView(game) {
  if (!game.result) return null;
  const guesses = game.log.filter(entry => entry.kind === 'guess').map(entry => ({ seat: entry.seat, text: entry.text, correct: entry.correct }));
  return { outcome: game.result, winner: game.winner, answers: game.mysteries.map(mystery => mystery?.answer || null),
    attempts: [...game.attempts], clues: [...game.clues], wrong: wrong(game), remaining: [left(game, YOU), left(game, COMPANION)],
    winning_guess: guesses.find(item => item.correct)?.text || null, guesses };
}

function legacyView(game, now) {
  return { schema: 1, legacy: true, phase: game.ended ? 'ended' : 'legacy', players: game.players, category: null, secret: null, turn: null,
    owed: null, events: [], log: [], earlier: false, moves: moves(game),
    result: game.result && { outcome: game.result, solved_by: null, answer: null, attempts: game.attempts, max_attempts: MAX },
    attempts: game.attempts, max_attempts: MAX, erased: game.erased, started_at: game.started, ended_at: game.endedAt,
    duration_s: Math.max(0, Math.floor(((game.endedAt ?? now) - game.started) / 1000)) };
}

export function view(game, now) {
  if (game.legacy) return legacyView(game, now);
  const { turn } = game;
  const due = owed(game);
  const ended = game.endedAt ?? (game.ended ? null : now);
  const mine = game.mysteries[YOU];
  return {
    schema: 2, phase: game.ended ? 'ended' : turn?.phase ?? 'ready', players: game.players, setup: { ...game.setup }, category: game.category,
    secret: mine?.answer && !game.erased ? { answer: mine.answer, aliases: [...mine.aliases], also: [], category: game.category, source: mine.source } : null,
    max_attempts: MAX, attempts: [...game.attempts], remaining: [left(game, YOU), left(game, COMPANION)], clues: [...game.clues], wrong: wrong(game),
    turn: turn && { number: turn.number, seat: turn.seat, phase: turn.phase,
      status: turn.status === 'failed' ? 'failed' : due && due.kind !== 'line' ? 'thinking' : 'waiting',
      can_retry: turn.status === 'failed' && turn.tries < TRIES, question: turn.question && { ...turn.question },
      guess: turn.guess && { ...turn.guess }, steps: turn.steps.map(({ speaker, role, optional }) => ({ speaker, role, optional })), serious: false },
    owed: due, log: structuredClone(game.log), events: structuredClone(game.events), earlier: false, counts: { ...game.counts },
    moves: moves(game), result: resultView(game), erased: game.erased, started_at: game.started, ended_at: game.endedAt,
    duration_s: ended == null ? null : Math.max(0, Math.floor((ended - game.started) / 1000)),
  };
}

export const preview = game => game.legacy
  ? { schema: 1, legacy: true, phase: game.ended ? 'ended' : 'legacy', players: game.players, attempts: game.attempts, max_attempts: MAX,
    result: game.result, answer: null }
  : { schema: 2, phase: game.ended ? 'ended' : game.turn?.phase ?? 'ready', players: game.players, category: game.category,
    attempts: [...game.attempts], max_attempts: MAX, result: game.result, winner: game.winner,
    answer: game.result ? game.mysteries[COMPANION]?.answer ?? null : null };

// How a finished match is recorded, from the user's side.
export const outcome = game => (['win', 'loss', 'draw'].includes(game.result) ? game.result : null);

// The user's move, or a { code, detail } refusal.
export function play(game, action, { now, answers }) {
  if (game.legacy) {
    if (action.type !== 'end' || game.ended) return { code: 'old_rules', detail: OLD_RULES };
    Object.assign(game, { result: game.result ?? 'ended', ended: true, erased: true, endedAt: now });
    return null;
  }
  if (!moves(game).includes(action.type)) return { code: 'not_now', detail: 'That isn’t possible right now.' };
  const { turn } = game;
  if (action.type === 'end') {
    erase(game);
    game.endedAt = now;
    return null;
  }
  if (action.type === 'secret') {
    lock(game, action.from_bank ? { answer: 'Elephant', aliases: [], source: 'bank' }
      : { answer: action.text, aliases: action.aliases ?? [], source: 'custom' });
    return null;
  }
  if (action.type === 'question') {
    if (/^is it an? \w+\?$/i.test(action.text) && names(game, COMPANION).some(name => action.text.toLowerCase().includes(name))) {
      return { code: 'invalid_question', detail: 'That sounds like a final guess. Use Make a guess to guess it.' };
    }
    ask(game, YOU, action.text, '');
    const given = answers.shift() ?? 'no';
    if (typeof given === 'object') game.deferred = given.speak;
    else answer(game, given, `${named(game, COMPANION)} says ${ANSWER_WORDS[given]}.`);
    return null;
  }
  if (action.type === 'guess') return guess(game, YOU, action.text, '');
  if (action.type === 'host_answer') return answer(game, action.answer, '');
  if (action.type === 'judge') return judged(game, action.correct);
  if (action.type === 'retry') {
    turn.status = 'ready';
    return null;
  }
  if (action.type === 'say') {
    turn.talks += 1;
    game.counts.talk += 1;
    record(game, YOU, 'message', action.text, { to: [COMPANION] });
    Object.assign(turn, { used: 0, steps: [{ speaker: COMPANION, role: 'reply', optional: true }] });
    return null;
  }
  game.counts.skipped += 1;   // skip
  record(game, COMPANION, 'skipped', '', { phase: turn.phase });
  if (turn.phase === 'answering') {
    Object.assign(turn, { question: null, phase: 'acting', status: 'ready', tries: 0 });
    return null;
  }
  game.turn = newTurn(turn.number + 1, left(game, YOU) > 0 ? YOU : COMPANION, 'acting');
  return null;
}

// Whatever the companion owes next: a line, its turn, or an answer about its own secret.
export function speak(game, script) {
  const due = owed(game);
  if (!due) return { code: 'nothing_pending', detail: 'Nobody needs to speak right now.' };
  const { turn } = game;
  const name = named(game, COMPANION);
  if (due.kind === 'line') {
    if (turn.used >= 2) return { code: 'turn_budget_spent', detail: 'That’s all the replies for now.' };
    turn.used += 1;
    game.written += 1;
    const [step] = turn.steps.splice(0, 1);
    record(game, step.speaker, step.role === 'react' ? 'reaction' : 'reply', script.lines.shift() ?? `${name} line ${game.written}`,
      { role: step.role, to: [YOU] });
    return null;
  }
  turn.tries += 1;
  if (due.kind === 'answer') {
    const given = game.deferred;
    if (given == null) {
      turn.status = 'failed';
      game.counts.failed += 1;
      return null;
    }
    game.deferred = undefined;
    answer(game, given, `${name} says ${ANSWER_WORDS[given]}.`);
    return null;
  }
  const move = script.moves.length ? script.moves.shift() : `${name} question ${game.attempts[COMPANION] + 1}?`;
  if (move === null) {
    turn.status = 'failed';
    game.counts.failed += 1;
    return null;
  }
  if (typeof move === 'object' && game.clues[COMPANION] < game.threshold) return { code: 'invalid_action', detail: 'Guesses aren’t open yet.' };
  if (typeof move === 'object') return guess(game, COMPANION, move.guess, `${name} guesses ${move.guess}!`);
  ask(game, COMPANION, move, `${name} asks: ${move}`);
  return null;
}

// Ending, abandoning or replacing a match: no result yet means it ended early. Everything written goes,
// and the user's own secret with it; the game's own word for the companion stays.
export function erase(game) {
  if (game.legacy) {
    Object.assign(game, { result: game.result ?? 'ended', ended: true, erased: true });
    return;
  }
  if (!game.result) {
    game.result = 'ended';
    if (game.turn) Object.assign(game.turn, { phase: 'over', status: 'ready' });
  }
  Object.assign(game, { ended: true, events: [], erased: true });
  for (const entry of game.log) entry.text = '';
  if (game.turn) Object.assign(game.turn, { question: null, guess: null, steps: [] });
  for (const mystery of game.mysteries) {
    if (!mystery) continue;
    mystery.aliases = [];
    if (mystery.source === 'custom') mystery.answer = '';
  }
}
