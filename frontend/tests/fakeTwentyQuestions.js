// 20 Questions for the fake /games server, shaped like the server's view. A companion host's mystery is
// "Tiger" (category animals). A guesser's turn plays the next of `moves`: a question's text, { guess }, or
// null to fail; by default "<Name> question <n>?". A companion host answers the user's questions at once
// with the next of `answers` ("no" by default), as the server does when the facts settle it; a line is
// the next of `lines`, or "<Name> line <n>". Guessing opens for companions after `threshold` clues.

export const MYSTERY = { key: '20-questions', name: '20 Questions', player_counts: [2, 3, 4], default_level: 'standard',
  first_player: ['human', 'companion', 'random'], colours: [],
  levels: [{ key: 'standard', label: 'Standard', description: 'Everyone shares the same twenty attempts.' }] };

const MAX = 20;
const TRIES = 3;
const BANK = { answer: 'Tiger', category: 'animals' };
const ANSWER_WORDS = { yes: 'Yes', no: 'No', sometimes: 'Sometimes', unknown: 'Not sure' };
const capital = key => key[0].toUpperCase() + key.slice(1);

export function newGame(companions, setup = {}, now = 0, { threshold = 2 } = {}) {
  const mode = setup.mode ?? 'companions_guess';
  const hostKey = mode === 'companions_guess' ? 'user' : setup.host === 'random' ? companions[0] : setup.host ?? companions[0];
  const host = hostKey === 'user' ? 0 : companions.indexOf(hostKey) + 1;
  const order = [0, 1, 2, 3].slice(0, companions.length + 1).filter(seat => seat !== host);
  const game = { players: ['user', ...companions], mode, host, setup: { host: setup.host ?? hostKey, category: setup.category ?? 'any', from_bank: false },
    order, category: null, mystery: null, threshold, attempts: 0, clues: 0, next: 0, turn: null, log: [], events: [], seq: 0, result: null,
    solvedBy: null, ended: false, erased: false, started: now, endedAt: null, written: 0,
    counts: { questions: 0, guesses: 0, wrong: 0, skipped: 0, talk: 0, failed: 0 } };
  if (host === 0 && !setup.secret) game.turn = newTurn(1, 0, 'secret');
  else lock(game, host === 0 ? { answer: setup.secret, aliases: setup.aliases ?? [], category: setup.category } : BANK);
  return game;
}

function newTurn(number, seat, phase) {
  return { number, seat, phase, status: 'ready', tries: 0, question: null, guess: null, steps: [], talks: 0, used: 0 };
}

function record(game, speaker, type, text = '', extra = {}) {
  game.seq += 1;
  game.events.push({ seq: game.seq, turn: game.turn?.number ?? 0, speaker, type, text, ...extra });
}

function lock(game, { answer, aliases = [], category }) {
  game.mystery = { answer, aliases };
  game.category = category && category !== 'any' ? category : null;
  game.turn = newTurn((game.turn?.number ?? 0) + 1, game.order[0], 'acting');
  if (game.host === 0) record(game, 0, 'locked', '', { category: game.category });
  else record(game, game.host, 'opening', `${capital(game.players[game.host])} has something in mind. Ask away!`, { category: game.category });
}

const names = game => [game.mystery.answer, ...game.mystery.aliases].map(name => name.toLowerCase());

function nextTurn(game, steps = []) {
  if (game.attempts >= MAX) return finish(game, 'unsolved');
  game.next += 1;
  game.turn = { ...newTurn(game.turn.number + 1, game.order[game.next % game.order.length], 'acting'), steps };
  return null;
}

function finish(game, result) {
  game.result = result;
  const answer = game.mystery?.answer ?? '';
  Object.assign(game.turn, { phase: 'over', status: 'ready', question: null, guess: null, steps: [], used: 0 });
  record(game, game.host, 'reveal', game.host !== 0 && result !== 'solved' ? `It was ${answer}!` : '', { answer, result, solved_by: game.solvedBy });
  if (result === 'ended') return;
  const team = game.order.filter(seat => seat !== 0 && seat !== game.solvedBy);
  if (team.length) game.turn.steps = [{ speaker: team[0], role: 'react', optional: true }];
}

function ask(game, seat, question, text) {
  record(game, seat, 'question', text, { question, n: game.attempts + 1 });
  Object.assign(game.turn, { question: { text: question, by: seat }, phase: 'answering', status: 'ready', tries: 0 });
}

function answer(game, given, text) {
  const { question } = game.turn;
  game.attempts += 1;
  game.clues += 1;
  game.counts.questions += 1;
  game.log.push({ n: game.attempts, seat: question.by, kind: 'question', text: question.text, answer: given });
  record(game, game.host, 'answer', text, { answer: given, n: game.attempts, by: question.by });
  game.turn.question = null;
  nextTurn(game);
}

function guess(game, seat, text, said) {
  game.turn.guess = { text, by: seat };
  record(game, seat, 'guess', said, { guess: text, n: game.attempts + 1 });
  const lower = text.toLowerCase();
  if (names(game).includes(lower)) return judged(game, true);
  if (game.host === 0 && names(game).some(name => lower.includes(name))) {
    Object.assign(game.turn, { phase: 'judging', status: 'ready' });
    return null;
  }
  return judged(game, false);
}

function judged(game, correct) {
  const { guess: made } = game.turn;
  game.attempts += 1;
  game.counts.guesses += 1;
  game.log.push({ n: game.attempts, seat: made.by, kind: 'guess', text: made.text, correct });
  record(game, game.host, 'verdict', game.host === 0 ? '' : correct ? 'Yes, that’s it!' : 'Nope, not that.',
    { correct, n: game.attempts, guess: made.text, by: made.by });
  game.turn.guess = null;
  if (correct) {
    game.solvedBy = made.by;
    return finish(game, 'solved');
  }
  game.counts.wrong += 1;
  return nextTurn(game);
}

export function owed(game) {
  const { turn } = game;
  if (game.ended || !turn) return null;
  if (turn.steps.length) return { kind: 'line', seat: turn.steps[0].speaker, role: turn.steps[0].role };
  if (turn.status !== 'ready') return null;
  if (turn.phase === 'acting' && turn.seat !== 0) return { kind: 'action', seat: turn.seat };
  if (turn.phase === 'answering' && game.host !== 0) return { kind: 'answer', seat: game.host };
  return null;
}

export function moves(game) {
  const { turn } = game;
  if (game.ended) return [];
  if (!turn || turn.phase === 'over') return ['end'];
  if (turn.phase === 'secret') return ['secret', 'end'];
  const mine = turn.seat === 0;
  return [
    ...(turn.phase === 'acting' && mine ? ['question', 'guess'] : []),
    ...(turn.phase === 'answering' && game.host === 0 ? ['host_answer'] : []),
    ...(turn.phase === 'judging' ? ['judge'] : []),
    ...(turn.status === 'failed' && turn.tries < TRIES ? ['retry'] : []),
    ...(turn.phase === 'answering' || (turn.phase === 'acting' && (!mine || game.order.length > 1)) ? ['skip'] : []),
    ...(turn.talks < 3 ? ['say'] : []),
    'end'];
}

function resultView(game) {
  if (!game.result) return null;
  return { outcome: game.result, answer: game.mystery?.answer || null, solved_by: game.solvedBy, attempts: game.attempts, clues: game.clues,
    wrong: game.counts.wrong, remaining: MAX - game.attempts,
    guesses: game.log.filter(entry => entry.kind === 'guess').map(entry => ({ seat: entry.seat, text: entry.text, correct: entry.correct })) };
}

export function view(game, now) {
  const { turn } = game;
  const due = owed(game);
  const ended = game.endedAt ?? now;
  return {
    phase: game.ended ? 'ended' : turn?.phase ?? 'ready', players: game.players, mode: game.mode, host: game.host, setup: { ...game.setup },
    order: [...game.order], category: game.category,
    secret: game.host === 0 && game.mystery?.answer && !game.erased
      ? { answer: game.mystery.answer, aliases: [...game.mystery.aliases], also: [], category: game.category, source: 'custom' } : null,
    max_attempts: MAX, attempts: game.attempts, remaining: MAX - game.attempts, clues: game.clues,
    turn: turn && { number: turn.number, seat: turn.seat, phase: turn.phase,
      status: turn.status === 'failed' ? 'failed' : due && due.kind !== 'line' ? 'thinking' : 'waiting',
      can_retry: turn.status === 'failed' && turn.tries < TRIES, question: turn.question && { ...turn.question },
      guess: turn.guess && { ...turn.guess }, steps: turn.steps.map(({ speaker, role, optional }) => ({ speaker, role, optional })), serious: false },
    owed: due, log: structuredClone(game.log), events: structuredClone(game.events), earlier: false, counts: { ...game.counts },
    moves: moves(game), result: resultView(game), erased: game.erased, started_at: game.started, ended_at: game.endedAt,
    duration_s: Math.max(0, Math.floor((ended - game.started) / 1000)),
  };
}

export const preview = game => ({ phase: game.ended ? 'ended' : game.turn?.phase ?? 'ready', players: game.players, mode: game.mode,
  host: game.host, attempts: game.attempts, max_attempts: MAX, result: game.result,
  answer: game.result && game.host !== 0 ? game.mystery.answer : null, solved_by: game.solvedBy });

// The user's move, or a { code, detail } refusal.
export function play(game, action, { now, answers }) {
  if (!moves(game).includes(action.type)) return { code: 'not_now', detail: 'That isn’t possible right now.' };
  const { turn } = game;
  if (action.type === 'end') {
    if (!game.result && game.mystery) finish(game, 'ended');
    else game.result ??= 'ended';
    erase(game);
    Object.assign(game, { ended: true, endedAt: now });
    return null;
  }
  if (action.type === 'secret') {
    if (action.from_bank) lock(game, { ...BANK, category: action.category === 'any' ? BANK.category : action.category });
    else lock(game, { answer: action.text, aliases: action.aliases ?? [], category: action.category });
    return null;
  }
  if (action.type === 'question') {
    if (/^is it an? \w+\?$/i.test(action.text) && action.text.toLowerCase().includes(BANK.answer.toLowerCase())) {
      return { code: 'invalid_question', detail: 'That sounds like a final guess. Use Make final guess to guess it.' };
    }
    ask(game, 0, action.text, '');
    const given = answers.shift() ?? 'no';
    answer(game, given, `${capital(game.players[game.host])} says ${ANSWER_WORDS[given]}.`);
    return null;
  }
  if (action.type === 'guess') return guess(game, 0, action.text, '');
  if (action.type === 'host_answer') return answer(game, action.answer, '');
  if (action.type === 'judge') return judged(game, action.correct);
  if (action.type === 'retry') {
    turn.status = 'ready';
    return null;
  }
  if (action.type === 'say') {
    const to = action.to === 'everyone' || !action.to ? game.order.find(seat => seat) ?? 1 : game.players.indexOf(action.to);
    turn.talks += 1;
    game.counts.talk += 1;
    record(game, 0, 'message', action.text, { to: action.to === 'everyone' ? ['everyone'] : [to] });
    Object.assign(turn, { used: 0, steps: [{ speaker: to, role: 'reply', optional: true }] });
    return null;
  }
  game.counts.skipped += 1;   // skip
  record(game, turn.seat, 'skipped', '', { phase: turn.phase });
  turn.question = null;
  game.next += 1;
  game.turn = newTurn(turn.number + 1, game.order[game.next % game.order.length], 'acting');
  return null;
}

// Whatever a companion owes next: a line, a guesser's turn or a host's answer.
export function speak(game, script) {
  const due = owed(game);
  if (!due) return { code: 'nothing_pending', detail: 'Nobody needs to speak right now.' };
  const { turn } = game;
  const name = capital(game.players[due.seat]);
  if (due.kind === 'line') {
    if (turn.used >= 2) return { code: 'turn_budget_spent', detail: 'That’s all the replies for now.' };
    turn.used += 1;
    game.written += 1;
    const [step] = turn.steps.splice(0, 1);
    record(game, step.speaker, step.role === 'react' ? 'reaction' : 'reply', script.lines.shift() ?? `${name} line ${game.written}`,
      { role: step.role, to: [0] });
    return null;
  }
  turn.tries += 1;
  if (due.kind === 'answer') {
    const given = script.answers.shift() ?? 'no';
    if (given === null) {
      Object.assign(turn, { status: 'failed' });
      game.counts.failed += 1;
      return null;
    }
    answer(game, given, `${name} says ${ANSWER_WORDS[given]}.`);
    return null;
  }
  const move = script.moves.length ? script.moves.shift() : `${name} question ${game.attempts + 1}?`;
  if (move === null) {
    turn.status = 'failed';
    game.counts.failed += 1;
    return null;
  }
  if (typeof move === 'object' && game.clues < game.threshold) return { code: 'invalid_action', detail: 'Guesses aren’t open yet.' };
  if (typeof move === 'object') return guess(game, due.seat, move.guess, `${name} guesses ${move.guess}!`);
  ask(game, due.seat, move, `${name} asks: ${move}`);
  if (game.host !== 0) {
    const given = script.answers.shift() ?? 'no';
    answer(game, given, `${capital(game.players[game.host])} says ${ANSWER_WORDS[given]}.`);
  }
  return null;
}

export function erase(game) {
  Object.assign(game, { events: [], erased: true });
  for (const entry of game.log) entry.text = '';
  if (game.turn) Object.assign(game.turn, { question: null, guess: null, steps: [] });
  if (game.mystery && game.host === 0) game.mystery = { answer: '', aliases: [] };
}
