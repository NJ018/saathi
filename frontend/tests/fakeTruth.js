// Truth or Dare for the fake /games server, shaped like the server's view. Whose turn comes from
// `turns` (seats, the user is 0; then round the table), a companion picks `pick` (truth by default),
// bank prompts are numbered, and each companion line is the next of `lines` or "<Name> line <n>".
// A challenge that names another companion brings them in to react, as on the server.

export const TRUTH = { key: 'truth-or-dare', name: 'Truth or Dare', player_counts: [2, 3, 4], default_level: 'standard',
  first_player: ['human', 'companion', 'random'], colours: [],
  levels: [{ key: 'standard', label: 'Standard', description: 'Everyone plays the same game.' }] };

const capital = key => key[0].toUpperCase() + key.slice(1);

export function newGame(companions, now = 0) {
  return { players: ['user', ...companions], turn: null, events: [], seq: 0, prompts: 0, written: 0, ended: false, erased: false,
    started: now, endedAt: null, last: null, counts: { turns: 0, truths: 0, dares: 0, skipped: 0, talk: 0 } };
}

function record(game, speaker, type, text = '', extra = {}) {
  game.seq += 1;
  game.events.push({ seq: game.seq, turn: game.turn?.number ?? 0, speaker, type, text, ...extra });
}

function close(game, result) {
  const { turn } = game;
  if (turn.result == null) {
    game.counts.turns += 1;
    if (result === 'skipped') game.counts.skipped += 1;
    else game.counts[turn.kind === 'dare' ? 'dares' : 'truths'] += 1;
  }
  turn.result ??= result;
  turn.steps = [];
  turn.phase = 'open';
}

export function moves(game) {
  if (game.ended) return [];
  const { turn } = game;
  if (!turn) return ['spin', 'end'];
  const open = { choose: ['choose', 'skip'], challenge: ['challenge', 'delegate', 'skip'], respond: ['respond', 'skip'],
    replies: ['skip'], open: ['spin'] }[turn.phase].filter(move => move !== 'delegate' || game.players.length > 2);
  if (turn.phase === 'open' && turn.result === 'done' && turn.talks < 3) open.push('say');
  return [...open, 'end'];
}

export function view(game, now) {
  const { turn } = game;
  const ended = game.endedAt ?? now;
  return {
    phase: game.ended ? 'ended' : turn?.phase ?? 'ready', players: game.players,
    turn: turn && { number: turn.number, active: turn.active, asker: turn.asker, kind: turn.kind, source: turn.source,
      involved: turn.involved, result: turn.result, serious: false, phase: turn.phase,
      steps: turn.steps.map(({ speaker, role, optional }) => ({ speaker, role, optional })), stuck: turn.used >= 3 && turn.steps.length > 0 },
    events: structuredClone(game.events), earlier: false, counts: { ...game.counts }, moves: moves(game), erased: game.erased,
    started_at: game.started, ended_at: game.endedAt, duration_s: Math.max(0, Math.floor((ended - game.started) / 1000)),
  };
}

export const preview = game => ({ phase: game.ended ? 'ended' : game.turn?.phase ?? 'ready', players: game.players,
  turn: game.turn?.number ?? 0, counts: { ...game.counts } });

function named(game, text, not) {
  return game.players.findIndex((key, seat) => seat && !not.includes(seat) && text.includes(capital(key)));
}

// The user's move, or a { code, detail } refusal.
export function play(game, action, options) {
  if (!moves(game).includes(action.type)) return { code: 'not_now', detail: 'That isn’t possible right now.' };
  const { turn } = game;
  if (action.type === 'end') {
    if (turn && turn.result == null) {
      if (turn.answered) close(game, 'done');
      else Object.assign(turn, { steps: [], phase: 'open' });
    }
    Object.assign(game, { ended: true, endedAt: options.now, events: [], erased: true });
    return null;
  }
  if (action.type === 'spin') {
    if (turn && turn.result == null) close(game, 'done');
    const order = game.players.map((_, seat) => seat);
    const active = options.turns.shift() ?? order[((game.last ?? -1) + 1) % order.length];
    game.last = active;
    game.turn = { number: (turn?.number ?? 0) + 1, active, asker: null, kind: null, source: null, involved: [], result: null,
      phase: active ? 'challenge' : 'choose', steps: [], used: 0, talks: 0, answered: false };
    record(game, active, 'turn');
    if (active) {
      game.turn.kind = options.pick;
      record(game, active, 'pick', `${capital(game.players[active])} picks ${capital(options.pick)}.`, { kind: options.pick });
    }
    return null;
  }
  if (action.type === 'choose') {
    game.prompts += 1;
    const asker = 1 + ((game.prompts - 1) % (game.players.length - 1));
    Object.assign(turn, { asker, kind: action.kind, source: 'bank', phase: 'respond' });
    record(game, asker, 'challenge', `Prompt ${game.prompts}: tell us something${action.kind === 'truth' ? '?' : '.'}`,
      { kind: action.kind, to: [0], source: 'bank', prompt: `${game.players[asker]}_${action.kind}_${game.prompts}`, intro: 'Here’s one for you.' });
    return null;
  }
  if (action.type === 'challenge') {
    const other = named(game, action.text, [turn.active]);
    const involved = other > 0 ? [other] : [];
    Object.assign(turn, { asker: 0, source: 'user', involved, phase: 'replies',
      steps: [{ speaker: turn.active, role: 'perform', optional: false },
        ...involved.map(seat => ({ speaker: seat, role: 'react', optional: false }))] });
    record(game, 0, 'challenge', action.text, { kind: turn.kind, to: [turn.active, ...involved], source: 'user' });
    return null;
  }
  if (action.type === 'delegate') {
    const asker = game.players.indexOf(action.companion);
    if (asker < 1 || asker === turn.active) return { code: 'not_at_table', detail: 'Choose another companion at this table.' };
    Object.assign(turn, { asker, source: 'companion', phase: 'replies', steps: [{ speaker: asker, role: 'ask', optional: false }] });
    return null;
  }
  if (action.type === 'respond') {
    record(game, 0, 'answer', action.text, { to: [turn.asker] });
    Object.assign(turn, { answered: true, phase: 'replies', steps: [{ speaker: turn.asker, role: 'follow_up', optional: false }] });
    return null;
  }
  if (action.type === 'say') {
    const to = action.to === 'everyone' ? 1 : game.players.indexOf(action.to);
    turn.talks += 1;
    game.counts.talk += 1;
    record(game, 0, 'message', action.text, { to: action.to === 'everyone' ? ['everyone'] : [to] });
    Object.assign(turn, { used: 0, phase: 'replies', steps: [{ speaker: Math.max(1, to), role: 'reply', optional: false }] });
    return null;
  }
  // Skip
  if (!turn.answered && turn.result == null) {
    const speaker = turn.active || turn.asker || 1;
    record(game, speaker, 'skip', `${capital(game.players[speaker])}: no problem, next!`);
  }
  close(game, turn.answered ? 'done' : 'skipped');
  return null;
}

const TYPE = { ask: 'challenge', perform: 'answer', follow_up: 'reaction', react: 'reaction', comeback: 'reaction', reply: 'reply' };

// The next planned line, said. Returns a refusal when nothing is planned.
export function speak(game, lines) {
  const { turn } = game;
  const step = turn?.steps[0];
  if (!step || game.ended) return { code: 'nothing_pending', detail: 'Nobody needs to speak right now.' };
  if (turn.used >= 3) return { code: 'turn_budget_spent', detail: 'That’s all the replies for this turn.' };
  turn.used += 1;
  game.written += 1;
  const text = lines.shift() ?? `${capital(game.players[step.speaker])} line ${game.written}`;
  turn.steps.shift();
  record(game, step.speaker, TYPE[step.role], text, { role: step.role, to: [turn.active],
    ...(step.role === 'ask' && { kind: turn.kind, source: 'companion' }) });
  if (step.role === 'perform') turn.answered = true;
  if (step.role === 'ask') turn.steps = [{ speaker: turn.active, role: 'perform', optional: false }, { speaker: step.speaker, role: 'react', optional: false }];
  if (!turn.steps.length) close(game, 'done');
  return null;
}

export function erase(game) {
  Object.assign(game, { events: [], erased: true });
  if (game.turn) game.turn.steps = [];
}
