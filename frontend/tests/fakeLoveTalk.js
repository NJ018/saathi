// Love Talk for the fake /games server, shaped like the server's view (app.games.love_talk.rules). Scenarios are
// numbered ("Love Talk scenario 1."); the five fixed modes answer with their own two labels, and Love Language
// with the scenario's own pair ("Kind words 1", "Time together 1"). The partner chooses the next of `picks` (a
// letter, or null to fail; A once they run out) and explains it as "<Name> picks <letter>."; a line after the
// reveal is the next of `lines` or "<Name> line <n>". One optional reaction follows each reveal.

export const LOVE = { key: 'love-talk', name: 'Love Talk', player_counts: [2], default_level: 'standard',
  first_player: ['human', 'companion', 'random'], colours: [],
  levels: [{ key: 'standard', label: 'Standard', description: 'You and your partner answer the same scenarios.' }] };

export const PARTNERS = ['kiara', 'aditya'];
const LETTERS = ['A', 'B'];
const ATTEMPTS = 2;
const TALKS = 3;
const LABELS = { bare_minimum: ['Bare Minimum', 'Special Treatment'], cute_or_cringe: ['Cute', 'Cringe'],
  red_flag_green_flag: ['Red Flag', 'Green Flag'], romantic_or_overrated: ['Romantic', 'Overrated'],
  sweet_or_too_much: ['Sweet', 'Too Much'] };
export const MODES = [...Object.keys(LABELS), 'love_language'];
const SHOWN = { waiting: 'thinking', locked: 'ready', failed: 'failed', abstained: 'ready' };
const capital = key => key[0].toUpperCase() + key.slice(1);

export function newGame(partner, mode, now = 0) {
  return { players: ['user', partner], mode, round: null, events: [], seq: 0, shown: 0, written: 0, ended: false, erased: false,
    started: now, endedAt: null, counts: { rounds: 0, answered: 0, skipped: 0, talk: 0 } };
}

function record(game, speaker, type, text = '', extra = {}) {
  game.seq += 1;
  game.events.push({ seq: game.seq, round: game.round?.number ?? 0, speaker, type, text, ...extra });
}

function close(game, result) {
  const { round } = game;
  if (round.result == null && result === 'skipped') game.counts.skipped += 1;
  round.result ??= result;
  round.steps = [];
  round.phase = 'open';
  if (!round.revealed) Object.assign(round.vote, { option: null, text: '' });
}

function open(game) {
  game.shown += 1;
  const n = game.shown;
  const options = LABELS[game.mode] ?? [`Kind words ${n}`, `Time together ${n}`];
  game.counts.rounds += 1;
  game.round = { number: (game.round?.number ?? 0) + 1, text: `Love Talk scenario ${n}.`, options, my: null, phase: 'voting',
    revealed: false, result: null, steps: [], used: 0, talks: 0, vote: { status: 'waiting', tries: 0, option: null, text: '' } };
  record(game, 1, 'question', game.round.text, { options, category: 'everyday', to: [0] });
}

function reveal(game) {
  const { round } = game;
  if (round.my == null || ['waiting', 'failed'].includes(round.vote.status)) return;
  round.revealed = true;
  const picked = letter => round.options[LETTERS.indexOf(letter)];
  record(game, 0, 'choice', '', { option: round.my, picked: picked(round.my) });
  game.counts.answered += 1;
  record(game, 1, 'vote', round.vote.text, { option: round.vote.option, picked: picked(round.vote.option) });
  round.steps = [{ speaker: 1, role: 'react', optional: true }];
  round.phase = 'replies';
}

export function moves(game) {
  if (game.ended) return [];
  const { round } = game;
  if (!round) return ['next', 'end'];
  if (round.phase === 'voting') {
    return [...(round.my == null ? ['vote'] : []),
      ...(round.vote.status === 'failed' && round.vote.tries < ATTEMPTS ? ['retry'] : []), 'skip', 'end'];
  }
  return ['next', ...(round.phase === 'replies' ? ['skip'] : []),
    ...(round.phase === 'open' && round.revealed && round.talks < TALKS ? ['say'] : []), 'end'];
}

function publicRound(round) {
  const { vote } = round;
  return {
    number: round.number, source: 'bank', question: { text: round.text, category: 'everyday', options: [...round.options] },
    user_votes: true, my_choice: round.my, phase: round.phase, revealed: round.revealed, result: round.result, serious: false,
    voters: [{ seat: 1, status: SHOWN[vote.status], can_retry: vote.status === 'failed' && vote.tries < ATTEMPTS }],
    steps: round.steps.map(({ speaker, role, optional }) => ({ speaker, role, optional })), stuck: round.used >= 2 && round.steps.length > 0,
    choices: round.revealed ? [{ seat: 0, option: round.my }, { seat: 1, option: vote.option, status: 'chose' }] : [],
  };
}

export function view(game, now) {
  const ended = game.endedAt ?? now;
  return { phase: game.ended ? 'ended' : game.round?.phase ?? 'ready', players: game.players, mode: game.mode,
    round: game.round && publicRound(game.round), events: structuredClone(game.events), earlier: false, counts: { ...game.counts },
    moves: moves(game), erased: game.erased, started_at: game.started, ended_at: game.endedAt,
    duration_s: Math.max(0, Math.floor((ended - game.started) / 1000)) };
}

export const preview = game => ({ phase: game.ended ? 'ended' : game.round?.phase ?? 'ready', players: game.players,
  mode: game.mode, round: game.round?.number ?? 0, counts: { ...game.counts } });

// The user's move, or a { code, detail } refusal.
export function play(game, action, { now }) {
  if (!moves(game).includes(action.type)) {
    return { code: 'not_now', detail: action.type === 'next' ? 'Your partner is still choosing. Skip this one, or wait for the reveal.'
      : 'That isn’t possible right now.' };
  }
  const { round } = game;
  if (action.type === 'end') {
    if (round && round.result == null) close(game, round.phase === 'voting' ? 'skipped' : 'done');
    Object.assign(game, { ended: true, endedAt: now });
    erase(game);
    return null;
  }
  if (action.type === 'next') {
    if (round && round.result == null) close(game, 'done');
    open(game);
    return null;
  }
  if (action.type === 'vote') {
    round.my = action.option;
    reveal(game);
    return null;
  }
  if (action.type === 'retry') {
    round.vote.status = 'waiting';
    return null;
  }
  if (action.type === 'say') {
    round.talks += 1;
    game.counts.talk += 1;
    record(game, 0, 'message', action.text, { to: [1] });
    Object.assign(round, { used: 0, phase: 'replies', steps: [{ speaker: 1, role: 'reply', optional: false }] });
    return null;
  }
  close(game, round.phase === 'voting' ? 'skipped' : 'done');   // skip
  return null;
}

// What the partner owes: its hidden choice while a scenario is open, else the next planned line.
export function speak(game, picks, lines) {
  const { round } = game;
  if (!round || game.ended) return { code: 'nothing_pending', detail: 'Nobody needs to speak right now.' };
  if (round.phase === 'voting') {
    const { vote } = round;
    if (vote.status !== 'waiting') return { code: 'nothing_pending', detail: 'Nobody needs to choose right now.' };
    const pick = picks.length ? picks.shift() : 'A';
    vote.tries += 1;
    if (pick === null) vote.status = 'failed';
    else Object.assign(vote, { status: 'locked', option: pick, text: `${capital(game.players[1])} picks ${pick}.` });
    reveal(game);
    return null;
  }
  const step = round.steps[0];
  if (!step) return { code: 'nothing_pending', detail: 'Nobody needs to speak right now.' };
  if (round.used >= 2) return { code: 'turn_budget_spent', detail: 'That’s all the replies for this round.' };
  round.used += 1;
  game.written += 1;
  const text = lines.shift() ?? `${capital(game.players[1])} line ${game.written}`;
  round.steps.shift();
  record(game, 1, step.role === 'react' ? 'reaction' : 'reply', text, { role: step.role, to: [0] });
  if (!round.steps.length) Object.assign(round, { phase: 'open', result: round.result ?? 'done' });
  return null;
}

export function erase(game) {
  Object.assign(game, { events: [], erased: true });
  if (game.round) Object.assign(game.round, { text: '', options: ['', ''], my: null, steps: [],
    vote: { ...game.round.vote, option: null, text: '' } });
}
