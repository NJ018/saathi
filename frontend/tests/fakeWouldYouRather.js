// Would You Rather for the fake /games server, shaped like the server's view. Bank questions are numbered
// ("Question 1: which would you pick?", options "First 1" and "Second 1") and brought up round the table.
// A companion chooses `picks[key]` (a letter, null to fail, or a list of those, one per try; A by default)
// and explains it as "<Name> picks <letter>."; a line after the reveal is the next of `lines` or
// "<Name> line <n>". One reaction follows a reveal (see `reveal`).

export const CHOICE = { key: 'would-you-rather', name: 'Would You Rather', player_counts: [2, 3, 4], default_level: 'standard',
  first_player: ['human', 'companion', 'random'], colours: [],
  levels: [{ key: 'standard', label: 'Standard', description: 'Everyone answers the same questions.' }] };

const LETTERS = ['A', 'B'];
const ATTEMPTS = 2;
const SHOWN = { waiting: 'thinking', locked: 'ready', failed: 'failed', abstained: 'ready', unavailable: 'unavailable' };
const capital = key => key[0].toUpperCase() + key.slice(1);

export function newGame(companions, category = 'mixed', now = 0) {
  return { players: ['user', ...companions], category, round: null, events: [], seq: 0, shown: 0, written: 0, ended: false,
    erased: false, started: now, endedAt: null, counts: { rounds: 0, answered: 0, skipped: 0, custom: 0, talk: 0, agreed: 0, split: 0 } };
}

function record(game, speaker, type, text = '', extra = {}) {
  game.seq += 1;
  game.events.push({ seq: game.seq, round: game.round?.number ?? 0, speaker, type, text, ...extra });
}

const votes = round => Object.entries(round.votes).map(([seat, vote]) => [Number(seat), vote]);
const userDone = round => !round.userVotes || round.my != null;

function close(game, result) {
  const { round } = game;
  if (round.result == null && result === 'skipped') game.counts.skipped += 1;
  round.result ??= result;
  round.steps = [];
  round.phase = 'open';
  if (!round.revealed) for (const [, vote] of votes(round)) Object.assign(vote, { option: null, text: '' });
}

function open(game, { mode, source, by, to, text, options, category, voters }) {
  game.counts.rounds += 1;
  game.round = { number: (game.round?.number ?? 0) + 1, mode, source, by, to, text, options, category,
    userVotes: mode === 'everyone', my: null, phase: 'voting', revealed: false, result: null, tally: null, steps: [], used: 0, talks: 0,
    votes: Object.fromEntries(voters.map(seat => [seat, { status: 'waiting', tries: 0, option: null, text: '' }])) };
  record(game, by, 'question', text, { options, mode, source, to: to == null ? ['everyone'] : [to], category });
}

function reveal(game) {
  const { round } = game;
  if (!userDone(round) || votes(round).some(([, vote]) => ['waiting', 'failed'].includes(vote.status))) return;
  const picks = votes(round).filter(([, vote]) => vote.status === 'locked').map(([seat, vote]) => [seat, vote.option]);
  if (LETTERS.includes(round.my)) picks.push([0, round.my]);
  const count = letter => picks.filter(([, option]) => option === letter).length;
  const share = picks.length ? Math.round(100 * count('A') / picks.length) : 0;
  Object.assign(round, { revealed: true, tally: { A: count('A'), B: count('B'), total: picks.length,
    percent: { A: share, B: picks.length ? 100 - share : 0 } } });
  if (round.userVotes) {
    record(game, 0, 'choice', '', LETTERS.includes(round.my) ? { option: round.my, picked: round.options[LETTERS.indexOf(round.my)] } : { option: null });
    if (LETTERS.includes(round.my)) game.counts.answered += 1;
  }
  for (const [seat, vote] of votes(round)) {
    record(game, seat, 'vote', vote.status === 'locked' ? vote.text : '', vote.status === 'locked'
      ? { option: vote.option, picked: round.options[LETTERS.indexOf(vote.option)] } : { option: null, unavailable: true });
  }
  if (picks.length >= 2) game.counts[count('A') && count('B') ? 'split' : 'agreed'] += 1;
  // Asked alone, another companion reacts to the answer; otherwise the last companion who chose, when there's
  // something to react to.
  const chose = picks.filter(([seat]) => seat).map(([seat]) => seat);
  const reactor = round.mode === 'ask' ? game.players.findIndex((_, seat) => seat && seat !== round.to)
    : picks.length >= 2 ? chose.at(-1) : -1;
  round.steps = chose.length && reactor > 0 ? [{ speaker: reactor, role: 'react', optional: true }] : [];
  round.phase = round.steps.length ? 'replies' : 'open';
  if (!round.steps.length) round.result = 'done';
}

export function moves(game) {
  if (game.ended) return [];
  const { round } = game;
  if (!round) return ['next', 'ask', 'end'];
  if (round.phase === 'voting') {
    const all = votes(round).map(([, vote]) => vote);
    return [...(round.userVotes && round.my == null ? ['vote', 'pass'] : []),
      ...(all.some(vote => vote.status === 'failed' && vote.tries < ATTEMPTS) ? ['retry'] : []),
      ...(userDone(round) && all.some(vote => vote.status === 'failed') && all.every(vote => vote.status !== 'waiting') ? ['reveal'] : []),
      'skip', 'next', 'ask', 'end'];
  }
  return ['next', 'ask', ...(round.phase === 'replies' ? ['skip'] : []),
    ...(round.phase === 'open' && round.revealed && round.talks < 3 ? ['say'] : []), 'end'];
}

function publicRound(round) {
  const shown = {
    number: round.number, mode: round.mode, source: round.source, by: round.by, to: round.to,
    question: { text: round.text, category: round.category, options: [...round.options] }, user_votes: round.userVotes,
    my_choice: round.my, phase: round.phase, revealed: round.revealed, result: round.result, serious: false,
    voters: votes(round).map(([seat, vote]) => ({ seat, status: SHOWN[vote.status], can_retry: vote.status === 'failed' && vote.tries < ATTEMPTS })),
    steps: round.steps.map(({ speaker, role, optional }) => ({ speaker, role, optional })), stuck: round.used >= 2 && round.steps.length > 0,
    tally: null, choices: [],
  };
  if (round.revealed) {
    shown.tally = structuredClone(round.tally);
    shown.choices = [...(round.userVotes ? [{ seat: 0, option: LETTERS.includes(round.my) ? round.my : null }] : []),
      ...votes(round).map(([seat, vote]) => ({ seat, option: vote.option, status: vote.status === 'locked' ? 'chose' : 'unavailable' }))];
  }
  return shown;
}

export function view(game, now) {
  const ended = game.endedAt ?? now;
  return { phase: game.ended ? 'ended' : game.round?.phase ?? 'ready', players: game.players, category: game.category,
    round: game.round && publicRound(game.round), events: structuredClone(game.events), earlier: false, counts: { ...game.counts },
    moves: moves(game), erased: game.erased, started_at: game.started, ended_at: game.endedAt,
    duration_s: Math.max(0, Math.floor((ended - game.started) / 1000)) };
}

export const preview = game => ({ phase: game.ended ? 'ended' : game.round?.phase ?? 'ready', players: game.players,
  category: game.category, round: game.round?.number ?? 0, counts: { ...game.counts } });

// The user's move, or a { code, detail } refusal.
export function play(game, action, { now }) {
  if (!moves(game).includes(action.type)) return { code: 'not_now', detail: 'That isn’t possible right now.' };
  const { round } = game;
  const seats = game.players.map((_, seat) => seat).slice(1);
  if (action.type === 'end') {
    if (round && round.result == null) close(game, round.phase === 'voting' ? 'skipped' : 'done');
    Object.assign(game, { ended: true, endedAt: now, events: [], erased: true });
    return null;
  }
  if (action.type === 'next' || action.type === 'ask') {
    if (action.type === 'ask') {
      if (action.option_a.trim().toLowerCase() === action.option_b.trim().toLowerCase()) return { code: 'same_options', detail: 'Give two different options.', status: 422 };
      if (action.to !== 'everyone' && !game.players.includes(action.to)) return { code: 'not_at_table', detail: 'That companion isn’t at this table.', status: 422 };
    }
    if (round && round.result == null) close(game, round.phase === 'voting' ? 'skipped' : 'done');
    if (action.type === 'next') {
      if (action.category) game.category = action.category;
      game.shown += 1;
      const n = game.shown;
      open(game, { mode: 'everyone', source: 'bank', by: 1 + ((n - 1) % seats.length), to: null, text: `Question ${n}: which would you pick?`,
        options: [`First ${n}`, `Second ${n}`], category: game.category === 'mixed' ? 'funny_relatable' : game.category, voters: seats });
    } else {
      const to = action.to === 'everyone' ? null : game.players.indexOf(action.to);
      game.counts.custom += 1;
      open(game, { mode: to == null ? 'everyone' : 'ask', source: 'custom', by: 0, to, text: action.question,
        options: [action.option_a, action.option_b], category: null, voters: to == null ? seats : [to] });
    }
    return null;
  }
  if (action.type === 'vote' || action.type === 'pass') {
    round.my = action.type === 'vote' ? action.option : 'pass';
    reveal(game);
    return null;
  }
  if (action.type === 'retry') {
    for (const [, vote] of votes(round)) if (vote.status === 'failed' && vote.tries < ATTEMPTS) vote.status = 'waiting';
    return null;
  }
  if (action.type === 'reveal') {
    for (const [, vote] of votes(round)) if (vote.status === 'failed') vote.status = 'unavailable';
    reveal(game);
    return null;
  }
  if (action.type === 'say') {
    const to = action.to === 'everyone' || !action.to ? 1 : game.players.indexOf(action.to);
    round.talks += 1;
    game.counts.talk += 1;
    record(game, 0, 'message', action.text, { to: action.to === 'everyone' ? ['everyone'] : [to] });
    Object.assign(round, { used: 0, phase: 'replies', steps: [{ speaker: Math.max(1, to), role: 'reply', optional: false }] });
    return null;
  }
  close(game, round.phase === 'voting' ? 'skipped' : 'done');   // skip
  return null;
}

// Whatever the companions owe: every hidden choice at once, else the next planned line.
export function speak(game, picks, lines) {
  const { round } = game;
  if (!round || game.ended) return { code: 'nothing_pending', detail: 'Nobody needs to speak right now.' };
  if (round.phase === 'voting') {
    const due = votes(round).filter(([, vote]) => vote.status === 'waiting');
    if (!due.length) return { code: 'nothing_pending', detail: 'Nobody needs to choose right now.' };
    for (const [seat, vote] of due) {
      const key = game.players[seat];
      const given = picks[key] === undefined ? 'A' : picks[key];
      const pick = Array.isArray(given) ? (given.length ? given.shift() : 'A') : given;
      vote.tries += 1;
      if (pick === null) vote.status = 'failed';
      else Object.assign(vote, { status: 'locked', option: pick, text: `${capital(key)} picks ${pick}.` });
    }
    reveal(game);
    return null;
  }
  const step = round.steps[0];
  if (!step) return { code: 'nothing_pending', detail: 'Nobody needs to speak right now.' };
  if (round.used >= 2) return { code: 'turn_budget_spent', detail: 'That’s all the replies for this round.' };
  round.used += 1;
  game.written += 1;
  const text = lines.shift() ?? `${capital(game.players[step.speaker])} line ${game.written}`;
  round.steps.shift();
  record(game, step.speaker, step.role === 'react' ? 'reaction' : 'reply', text, { role: step.role, to: [0] });
  if (!round.steps.length) Object.assign(round, { phase: 'open', result: round.result ?? 'done' });
  return null;
}

export function erase(game) {
  Object.assign(game, { events: [], erased: true });
  if (game.round) Object.assign(game.round, { text: '', options: ['', ''], my: null, steps: [] });
}
