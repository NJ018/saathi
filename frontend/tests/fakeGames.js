// An in-memory stand-in for the /games API, shaped like the FastAPI responses.
// In Tic-Tac-Toe the companion always takes the lowest open square, and Ludo's dice come from
// `state.dice`, so tests can script whole games. Chess follows a script named by `state.chess`.
import { CHESS, chessView, humanAction, newGame, playNext } from './fakeChess.js';
import { legalTokens, LUDO, moveToken, newTable, rollDie } from './fakeLudo.js';

const LINES = [[0, 1, 2], [3, 4, 5], [6, 7, 8], [0, 3, 6], [1, 4, 7], [2, 5, 8], [0, 4, 8], [2, 4, 6]];
export const LEVELS = [
  { key: 'beginner', label: 'Beginner', description: 'Plays any open square.' },
  { key: 'easy', label: 'Easy', description: 'Takes a win when it sees one.' },
  { key: 'medium', label: 'Medium', description: 'Plays well, with the odd slip.' },
  { key: 'hard', label: 'Hard', description: 'Never loses.' },
];
const CATALOGUE = [{ key: 'tic-tac-toe', name: 'Tic-Tac-Toe', player_counts: [2], levels: LEVELS, default_level: 'medium',
  first_player: ['human', 'companion', 'random'] }, { ...LUDO, levels: LEVELS }, CHESS];

function json(body, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
}

function winnerOf(board) {
  const line = LINES.find(([a, b, c]) => board[a] && board[a] === board[b] && board[a] === board[c]);
  return line ? { mark: board[line[0]], line } : null;
}

export function createGameServer() {
  let clock = Date.parse('2026-12-01T10:00:00Z');
  const state = {
    matches: new Map(),
    calls: [],
    failures: [],     // queued { path?, status, body } or 'network' answers, used once each
    chatReplies: [],  // a line from whoever was asked, or { to, replies: [{ companion, text }] }
    chatEnabled: true,
    chatLimit: 50,
    dice: [],         // Ludo rolls for every seat in turn, then 1s
    companionSteps: 24,
    ludoReactions: [], // { event, speaker, seq } shown after each following Ludo request
    chess: 'mate',    // which of chessGames.json a new match plays
    drawAgreed: false,
    chessReactions: [], // { event, seq } shown after each following Chess request
    hold: null,       // { path, promise } delays a matching request
  };
  let created = 0;
  const nextId = () => `match-${created += 1}`;
  const now = () => new Date(clock += 1000).toISOString();

  function markOf(match, kind) {
    return match.participants.find(seat => seat.kind === kind).marker;
  }

  const actorOf = seat => seat === 0 ? 'human' : 'companion';

  function ticTacToeView(match, finished) {
    const won = winnerOf(match.board);
    const full = match.board.every(Boolean);
    const toMove = match.board.filter(Boolean).length % 2 === 0 ? 'X' : 'O';
    const turn = finished || won || full ? null : toMove === markOf(match, 'human') ? 'human' : 'companion';
    return { position: { board: [...match.board] }, turn,
      legal_moves: match.status === 'active' && turn === 'human' ? match.board.flatMap((mark, cell) => mark ? [] : [cell]) : [],
      winner: won ? (won.mark === markOf(match, 'human') ? 'human' : 'companion') : null, winning_cells: won ? won.line : null };
  }

  function ludoView(match, finished) {
    const { table } = match;
    const turn = finished || table.turn == null ? null : actorOf(table.turn);
    const tokens = legalTokens(table);
    const mine = match.status === 'active' && turn === 'human';
    return { position: structuredClone({ ...table, legal_tokens: tokens }), turn,
      legal_moves: !mine ? [] : table.phase === 'roll' ? [{ type: 'roll' }] : tokens.map(token => ({ type: 'move', token })),
      winner: table.phase === 'over' ? actorOf(table.ranking[0]) : null, winning_cells: null };
  }

  const views = { chess: chessView, ludo: ludoView, 'tic-tac-toe': ticTacToeView };

  function view(match) {
    const finished = match.status === 'completed' || match.status === 'abandoned';
    return {
      id: match.id, game: match.game, companion: match.companion, companion_style: 'balanced',
      difficulty: match.difficulty, status: match.status, version: match.version, participants: match.participants,
      ...views[match.game](match, finished),
      outcome: match.outcome, moves: match.moves.slice(-40), reaction: match.reaction,
      chat: { enabled: state.chatEnabled, remaining: Math.max(0, state.chatLimit - match.chatTurns) },
      previous_match_id: match.previous ?? null, created_at: match.created, updated_at: match.updated,
      completed_at: match.completedAt ?? null, replayed: false,
    };
  }

  function summary(match) {
    const out = view(match);
    return { id: out.id, game: out.game, companion: out.companion,
      companions: out.participants.slice(1).map(seat => seat.companion), difficulty: out.difficulty, status: out.status,
      outcome: out.outcome, position: out.position, created_at: out.created_at, updated_at: out.updated_at,
      completed_at: out.completed_at };
  }

  function react(match, event, companion = match.companion, seq = null) {
    match.reaction = { event, text: `${companion}: ${event}`, language: 'english', version: match.version, companion, seq };
  }

  function place(match, cell, actor) {
    match.board[cell] = markOf(match, actor);
    match.moves.push({ seq: match.moves.length + 1, actor, seat: actor === 'human' ? 0 : 1, action: { cell }, created_at: now() });
  }

  function settle(match) {
    const won = winnerOf(match.board);
    if (won || match.board.every(Boolean)) {
      match.status = 'completed';
      match.outcome = !won ? 'draw' : won.mark === markOf(match, 'human') ? 'win' : 'loss';
      match.completedAt = now();
      return true;
    }
    return false;
  }

  function create({ companion, difficulty, first, previous }) {
    const id = nextId();
    const companionFirst = first === 'companion';
    const started = now();
    const match = {
      id, game: 'tic-tac-toe', companion, difficulty, status: 'active', version: 1, board: Array(9).fill(null), moves: [], chatTurns: 0,
      participants: [
        { seat: 0, kind: 'human', companion: null, marker: companionFirst ? 'O' : 'X' },
        { seat: 1, kind: 'companion', companion, marker: companionFirst ? 'X' : 'O' },
      ],
      outcome: null, previous, created: started, updated: started, actions: new Map(),
    };
    react(match, previous ? 'rematch' : 'match_started');
    state.matches.set(id, match);
    return match;
  }

  function createLudo({ opponents, difficulty, colour, first, previous }) {
    const id = nextId();
    const table = newTable({ opponents, difficulty, colour, first });
    const started = now();
    const levels = new Set(table.levels.slice(1));
    const match = {
      id, game: 'ludo', companion: opponents[0].companion, difficulty: levels.size === 1 ? table.levels[1] : 'mixed',
      status: 'active', version: 1, table, moves: [], chatTurns: 0,
      participants: table.colours.map((marker, seat) => ({ seat, kind: actorOf(seat), companion: opponents[seat - 1]?.companion ?? null, marker })),
      outcome: null, previous, created: started, updated: started, actions: new Map(),
    };
    react(match, previous ? 'rematch' : 'match_started');
    state.matches.set(id, match);
    return match;
  }

  function createChess({ companion, difficulty, first, previous, script = state.chess, ply = 0 }) {
    const started = now();
    const human = first === 'companion' ? 'black' : 'white';
    const match = {
      id: nextId(), game: 'chess', companion, difficulty, status: 'active', version: 1, board: newGame(script, human, ply), moves: [], chatTurns: 0,
      participants: [{ seat: 0, kind: 'human', companion: null, marker: human },
        { seat: 1, kind: 'companion', companion, marker: human === 'white' ? 'black' : 'white' }],
      outcome: null, previous, created: started, updated: started, actions: new Map(),
    };
    react(match, previous ? 'rematch' : 'match_started');
    state.matches.set(match.id, match);
    return match;
  }

  function chessStep(match, seat, { action, outcome }) {
    match.moves.push({ seq: match.moves.length + 1, actor: actorOf(seat), seat, action, created_at: now() });
    bump(match);
    if (outcome) Object.assign(match, { status: 'completed', outcome, completedAt: now() });
    const { event, seq } = outcome ? { event: `chess_${outcome}` } : state.chessReactions.shift() ?? {};
    if (event) react(match, event, match.companion, seq);
  }

  // Apply one Ludo step to the saved match, as the server does.
  function step(match, { seat, event }) {
    match.moves.push({ seq: match.moves.length + 1, actor: actorOf(seat), seat, action: event, created_at: now() });
    if (match.table.phase !== 'over') return;
    match.status = 'completed';
    match.outcome = match.table.ranking[0] === 0 ? 'win' : 'loss';
    match.completedAt = now();
  }

  const nextDie = () => state.dice.shift() ?? 1;

  function ludoCompanions(match) {
    for (let count = 0; count < state.companionSteps && match.table.turn; count += 1) {
      step(match, match.table.phase === 'roll' ? rollDie(match.table, nextDie()) : moveToken(match.table, legalTokens(match.table)[0]));
    }
  }

  function ludoReaction(match) {
    const { event, speaker, seq } = match.table.phase === 'over'
      ? { event: match.outcome === 'win' ? 'human_won' : 'companion_won' }
      : state.ludoReactions.shift() ?? {};
    if (event) react(match, event, speaker, seq);
  }

  function conflict(match, code, detail = 'This board changed since you last saw it. Here is the latest.') {
    return json({ detail, code, match: view(match) }, 409);
  }

  function companionTurn(match) {
    const cell = match.board.findIndex(mark => !mark);
    place(match, cell, 'companion');
  }

  function bump(match) {
    match.version += 1;
    match.updated = now();
  }

  async function handle(url, options = {}) {
    const { pathname, searchParams } = new URL(url);
    if (!pathname.startsWith('/games')) return null;
    const method = options.method ?? 'GET';
    const body = options.body ? JSON.parse(options.body) : null;
    const path = pathname.replace(/^\/games/, '') || '/';
    state.calls.push({ method, path, body, account: options.headers?.get?.('X-Saathi-Account') ?? null });
    if (state.hold && path.endsWith(state.hold.path)) await state.hold.promise;
    const index = state.failures.findIndex(failure => failure === 'network' || !failure.path || path.endsWith(failure.path));
    if (index >= 0) {
      const [failure] = state.failures.splice(index, 1);
      if (failure === 'network' || failure.network) throw new TypeError('Failed to fetch');
      return json(failure.body ?? { detail: 'Temporarily unavailable' }, failure.status ?? 503);
    }

    if (path === '/' && method === 'GET') return json(CATALOGUE);
    if (path === '/stats') {
      const game = searchParams.get('game') ?? 'tic-tac-toe';
      const matches = [...state.matches.values()].filter(match => match.game === game);
      const done = matches.filter(match => match.status === 'completed');
      const count = outcome => done.filter(match => match.outcome === outcome).length;
      const tally = new Map();
      for (const match of done) tally.set(match.companion, (tally.get(match.companion) ?? 0) + 1);
      const favourite = [...tally].sort((a, b) => b[1] - a[1])[0]?.[0] ?? null;
      return json({ game, completed: done.length, wins: count('win'), losses: count('loss'), draws: count('draw'),
        win_rate: done.length ? count('win') / done.length : null,
        abandoned: matches.filter(match => match.status === 'abandoned').length,
        in_progress: matches.filter(match => ['active', 'paused'].includes(match.status)).length,
        by_companion: [], by_difficulty: [], favourite_companion: favourite });
    }
    if (path === '/matches' && method === 'GET') {
      const saved = searchParams.get('view') === 'saved';
      const limit = Number(searchParams.get('limit') ?? 20);
      const listed = [...state.matches.values()]
        .filter(match => saved === ['active', 'paused'].includes(match.status))
        .sort((a, b) => b.updated.localeCompare(a.updated))
        .filter(match => !searchParams.has('cursor') || match.updated < searchParams.get('cursor'));
      return json({ items: listed.slice(0, limit).map(summary), next_cursor: listed.length > limit ? listed[limit - 1].updated : null });
    }
    if (path === '/matches' && method === 'POST') {
      const existing = [...state.matches.values()].find(match => match.request === body.request_id);
      if (existing) return json({ ...view(existing), replayed: true }, 201);
      const match = body.game === 'ludo' ? createLudo(body) : body.game === 'chess' ? createChess(body) : create(body);
      match.request = body.request_id;
      // As on the server, a companion who starts moves through POST /companion-move.
      return json(view(match), 201);
    }

    const [, , id, action] = path.split('/');
    const match = state.matches.get(id);
    if (!match) return json({ detail: 'Match not found.', code: 'not_found' }, 404);
    if (!action && method === 'GET') return json(view(match));
    if (!action && method === 'DELETE') {
      state.matches.delete(id);
      return json({ ok: true });
    }

    if (action === 'moves') {
      const earlier = match.actions.get(body.action_id);
      if (earlier) return json({ ...view(match), replayed: true });
      if (match.status === 'paused') return conflict(match, 'match_paused', 'This match is paused.');
      if (match.status !== 'active') return conflict(match, 'match_finished', 'This match has already ended.');
      if (body.version !== match.version) return conflict(match, 'version_conflict');
      if (match.game === 'ludo') {
        const { table } = match;
        if (table.turn !== 0) return conflict(match, 'not_your_turn', 'It isn’t your turn.');
        if (table.phase === 'roll' && body.action.type !== 'roll') return conflict(match, 'roll_first', 'Roll the dice first.');
        if (table.phase === 'move' && body.action.type !== 'move') return conflict(match, 'move_first', 'Choose a token to move first.');
        if (table.phase === 'move' && !legalTokens(table).includes(body.action.token)) return conflict(match, 'illegal_token', 'That token can’t move.');
        step(match, table.phase === 'roll' ? rollDie(table, nextDie()) : moveToken(table, body.action.token));
        bump(match);
        match.actions.set(body.action_id, true);
        ludoReaction(match);
        return json(view(match));
      }
      if (match.game === 'chess') {
        if (body.action.type !== 'resign' && view(match).turn !== 'human') return conflict(match, 'not_your_turn', 'It isn’t your turn.');
        const done = humanAction(match.board, body.action, state.drawAgreed);
        if (!done) return conflict(match, 'illegal_move', 'That move isn’t legal here.');
        chessStep(match, 0, done);
        match.actions.set(body.action_id, true);
        return json(view(match));
      }
      if (match.board[body.action.cell]) return conflict(match, 'cell_taken', 'That square is taken.');
      place(match, body.action.cell, 'human');
      const human = match.moves.filter(move => move.actor === 'human').length === 1 ? 'human_first_move' : null;
      if (!settle(match)) {
        companionTurn(match);
        settle(match);
      }
      bump(match);
      match.actions.set(body.action_id, true);
      const event = match.outcome === 'win' ? 'human_won' : match.outcome === 'loss' ? 'companion_won'
        : match.outcome === 'draw' ? 'draw' : human;
      if (event) react(match, event);
      return json(view(match));
    }
    if (action === 'companion-move') {
      if (body.version < match.version) return json({ ...view(match), replayed: true });
      if (match.status === 'paused') return conflict(match, 'match_paused', 'This match is paused.');
      if (view(match).turn !== 'companion') return conflict(match, 'not_companion_turn', 'It isn’t the companion’s turn.');
      if (match.game === 'ludo') {
        ludoCompanions(match);
        bump(match);
        ludoReaction(match);
        return json(view(match));
      }
      if (match.game === 'chess') {
        chessStep(match, 1, playNext(match.board));
        return json(view(match));
      }
      companionTurn(match);
      bump(match);
      react(match, 'companion_first_move');
      return json(view(match));
    }
    if (['pause', 'resume', 'abandon'].includes(action)) {
      const target = { pause: 'paused', resume: 'active', abandon: 'abandoned' }[action];
      if (match.status === target) return json({ ...view(match), replayed: true });
      if (match.status === 'completed' || match.status === 'abandoned') return conflict(match, 'match_finished', 'This match has already ended.');
      if (action === 'resume' && match.status !== 'paused') return conflict(match, 'match_finished', 'This match has already ended.');
      match.status = target;
      bump(match);
      if (action === 'abandon') react(match, 'abandoned');
      return json(view(match));
    }
    if (action === 'pgn') return json({ filename: 'saathi-chess-2026-12-01.pgn', pgn: '[Event "Casual game"]\n\n1. e4 e5 *' });
    if (action === 'restart') {
      const existing = [...state.matches.values()].find(item => item.request === body.request_id);
      if (existing) return json({ ...view(existing), replayed: true }, 201);
      if (match.status === 'active' || match.status === 'paused') {
        match.status = 'abandoned';
        bump(match);
      }
      if (match.game === 'ludo') {
        const next = createLudo({ opponents: match.participants.slice(1).map(({ companion, seat }) => ({ companion, difficulty: match.table.levels[seat] })),
          difficulty: match.difficulty, colour: match.participants[0].marker, first: 'companion', previous: match.id });
        next.request = body.request_id;
        return json(view(next), 201);
      }
      if (match.game === 'chess') {
        const next = createChess({ companion: match.companion, difficulty: match.difficulty,
          first: match.participants[0].marker === 'white' ? 'companion' : 'human', previous: match.id });
        next.request = body.request_id;
        return json(view(next), 201);
      }
      const companionWasFirst = match.participants[1].marker === 'X';
      const next = create({ companion: match.companion, difficulty: body.difficulty ?? match.difficulty,
        first: companionWasFirst ? 'human' : 'companion', previous: match.id });
      next.request = body.request_id;
      return json(view(next), 201);
    }
    if (action === 'chat') {
      if (!state.chatEnabled) return json({ detail: 'Chat during games is turned off.', code: 'game_chat_disabled' }, 403);
      if (match.chatTurns >= state.chatLimit) return json({ detail: 'Start a new match to keep chatting.', code: 'game_chat_limit' }, 429);
      match.chatTurns += 1;
      const said = state.chatReplies.shift() ?? 'Good luck with your next move!';
      const asked = body.companion ?? match.companion;
      const { to, replies } = said.replies ? said : { replies: [{ companion: asked, text: said }] };
      return json({ reply: replies[0].text, crisis: Boolean(replies[0].crisis), ai_notice: null,
        remaining: Math.max(0, state.chatLimit - match.chatTurns), to: to ?? (body.everyone ? 'everyone' : asked),
        replies: replies.map(reply => ({ crisis: false, ...reply })), replayed: false });
    }
    return json({ detail: 'Not found' }, 404);
  }

  return { state, handle, create, createChess, createLudo, place, view };
}
