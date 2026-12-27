// An in-memory stand-in for the /games API, shaped like the FastAPI responses.
// In Tic-Tac-Toe the companion always takes the lowest open square, and Ludo's dice come from
// `state.dice`, so tests can script whole games. Chess follows a script named by `state.chess`, and
// Quiz Battle's companions answer as `state.quizPicks` says (see fakeQuiz.js). In Truth or Dare,
// turns, picks and companion lines come from `state.truthTurns`, `truthPick` and `truthLines` (fakeTruth.js).
// In Would You Rather, companions choose as `state.choicePicks` says and speak `state.choiceLines` (fakeWouldYouRather.js).
// In 20 Questions, the companion's turns come from `state.clueMoves`, its answers from `state.clueAnswers` and its
// lines from `state.clueLines` (fakeTwentyQuestions.js). In Love Talk, the partner chooses as `state.lovePicks`
// says and speaks `state.loveLines` (fakeLoveTalk.js).
import { CHESS, chessView, humanAction, newGame, playNext } from './fakeChess.js';
import * as love from './fakeLoveTalk.js';
import { legalTokens, LUDO, moveToken, newTable, rollDie } from './fakeLudo.js';
import * as quiz from './fakeQuiz.js';
import * as truth from './fakeTruth.js';
import * as mystery from './fakeTwentyQuestions.js';
import * as choice from './fakeWouldYouRather.js';

const LINES = [[0, 1, 2], [3, 4, 5], [6, 7, 8], [0, 3, 6], [1, 4, 7], [2, 5, 8], [0, 4, 8], [2, 4, 6]];
export const LEVELS = [
  { key: 'beginner', label: 'Beginner', description: 'Plays any open square.' },
  { key: 'easy', label: 'Easy', description: 'Takes a win when it sees one.' },
  { key: 'medium', label: 'Medium', description: 'Plays well, with the odd slip.' },
  { key: 'hard', label: 'Hard', description: 'Never loses.' },
];
const CATALOGUE = [{ key: 'tic-tac-toe', name: 'Tic-Tac-Toe', player_counts: [2], levels: LEVELS, default_level: 'medium',
  first_player: ['human', 'companion', 'random'] }, { ...LUDO, levels: LEVELS }, CHESS, quiz.QUIZ, truth.TRUTH, choice.CHOICE, mystery.MYSTERY, love.LOVE];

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
    quizPicks: [],    // per question, each companion's option (null for none); by default see fakeQuiz.js
    quizDeadline: 30000, // the time a new question gets; 0 means it has already run out
    truthTurns: [],   // whose Truth or Dare turns come next, by seat, before going round the table
    truthPick: 'truth', // what a companion picks on its turn
    truthLines: [],   // the next companion lines, in order
    choicePicks: {},  // Would You Rather: each companion's choice by key (a letter, null to fail, or a list)
    choiceLines: [],  // the next companion lines after a reveal, in order
    clueMoves: [],    // 20 Questions: the companion's next turns (a question, { guess }, or null to fail)
    clueAnswers: [],  // its next answers to the user ("yes", "no", "sometimes", "unknown", or { speak } to answer through /speak)
    clueLines: [],    // the next companion lines, in order
    clueThreshold: 2, // answered questions before companions may guess
    lovePicks: [],    // Love Talk: the partner's next choices (a letter, or null to fail); A once they run out
    loveLines: [],    // the partner's next lines after a reveal, in order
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

  function quizMatchView(match, finished) {
    const { quiz: table } = match;
    const live = match.status === 'active';
    const mine = live && table.phase !== 'over' && !(table.phase === 'question' && table.questions[table.index].answers[0]);
    const result = table.phase === 'over' ? quiz.quizResult(table) : null;
    return { position: quiz.quizView(table, live), turn: finished || table.phase === 'over' ? null : mine ? 'human' : 'companion',
      legal_moves: !mine ? [] : table.phase === 'question' ? table.questions[table.index].options.map(option => ({ type: 'answer', option: option.id }))
        : [{ type: 'next' }],
      winner: result === 'win' ? 'human' : result === 'loss' ? 'companion' : null, winning_cells: null };
  }

  function truthMatchView(match, finished) {
    const position = truth.view(match.truth, clock);
    const live = match.status === 'active';
    return { position, turn: finished ? null : position.turn?.steps.length ? 'companion' : 'human',
      legal_moves: live ? position.moves : [], winner: null, winning_cells: null };
  }

  function choiceMatchView(match, finished) {
    const position = choice.view(match.choice, clock);
    const live = match.status === 'active';
    return { position, turn: finished ? null : 'human', legal_moves: live ? position.moves : [], winner: null, winning_cells: null };
  }

  function loveMatchView(match, finished) {
    const position = love.view(match.love, clock);
    const live = match.status === 'active';
    return { position, turn: finished ? null : 'human', legal_moves: live ? position.moves : [], winner: null, winning_cells: null };
  }

  function mysteryMatchView(match, finished) {
    const position = mystery.view(match.mystery, clock);
    const live = match.status === 'active';
    return { position, turn: finished ? null : 'human', legal_moves: live ? position.moves : [], winner: null, winning_cells: null };
  }

  const views = { chess: chessView, ludo: ludoView, 'tic-tac-toe': ticTacToeView, 'quiz-battle': quizMatchView,
    'truth-or-dare': truthMatchView, 'would-you-rather': choiceMatchView, '20-questions': mysteryMatchView,
    'love-talk': loveMatchView };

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
      outcome: out.outcome, position: match.game === 'quiz-battle' ? quiz.quizPreview(match.quiz)
        : match.game === 'truth-or-dare' ? truth.preview(match.truth)
          : match.game === 'would-you-rather' ? choice.preview(match.choice)
            : match.game === '20-questions' ? mystery.preview(match.mystery)
              : match.game === 'love-talk' ? love.preview(match.love) : out.position,
      created_at: out.created_at, updated_at: out.updated_at,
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

  function createQuiz({ opponents, quiz: setup, previous }) {
    const started = now();
    const companions = opponents.map(opponent => opponent.companion);
    const tones = quiz.tonesFor(companions.length + 1);
    const match = {
      id: nextId(), game: 'quiz-battle', companion: companions[0], difficulty: 'standard', status: 'active', version: 1,
      quiz: quiz.newQuiz({ ...setup, companions }), moves: [], chatTurns: 0,
      participants: tones.map((marker, seat) => ({ seat, kind: actorOf(seat), companion: companions[seat - 1] ?? null, marker })),
      outcome: null, previous, created: started, updated: started, actions: new Map(),
    };
    react(match, previous ? 'rematch' : 'match_started');
    state.matches.set(match.id, match);
    return match;
  }

  function createTruth({ opponents, previous }) {
    const started = now();
    const companions = opponents.map(opponent => opponent.companion);
    const match = {
      id: nextId(), game: 'truth-or-dare', companion: companions[0], difficulty: 'standard', status: 'active', version: 1,
      truth: truth.newGame(companions, clock), moves: [], chatTurns: 0,
      participants: [null, ...companions].map((companion, seat) => ({ seat, kind: actorOf(seat), companion, marker: '' })),
      outcome: null, previous, created: started, updated: started, actions: new Map(),
    };
    state.matches.set(match.id, match);
    return match;
  }

  function createChoice({ opponents, would_you_rather: setup, previous }) {
    const started = now();
    const companions = opponents.map(opponent => opponent.companion);
    const match = {
      id: nextId(), game: 'would-you-rather', companion: companions[0], difficulty: 'standard', status: 'active', version: 1,
      choice: choice.newGame(companions, setup?.category ?? 'mixed', clock), moves: [], chatTurns: 0,
      participants: [null, ...companions].map((companion, seat) => ({ seat, kind: actorOf(seat), companion, marker: '' })),
      outcome: null, previous, created: started, updated: started, actions: new Map(),
    };
    state.matches.set(match.id, match);
    return match;
  }

  function createLove({ companion, love_talk: setup, previous }) {
    const started = now();
    const match = {
      id: nextId(), game: 'love-talk', companion, difficulty: 'standard', status: 'active', version: 1,
      love: love.newGame(companion, setup.mode, clock), moves: [], chatTurns: 0,
      participants: [null, companion].map((key, seat) => ({ seat, kind: actorOf(seat), companion: key, marker: '' })),
      outcome: null, previous, created: started, updated: started, actions: new Map(),
    };
    state.matches.set(match.id, match);
    return match;
  }

  // One companion, as the server takes it; `legacy` makes a match saved under the old one-host rules.
  function createMystery({ companion, opponents, twenty_questions: setup, previous, legacy = false }) {
    const started = now();
    const companions = companion ? [companion] : opponents.map(opponent => opponent.companion);
    const match = {
      id: nextId(), game: '20-questions', companion: companions[0], difficulty: 'standard', status: 'active', version: 1,
      mystery: legacy ? mystery.legacyGame(companions, clock) : mystery.newGame(companions, setup ?? {}, clock, { threshold: state.clueThreshold }),
      moves: [], chatTurns: 0,
      participants: [null, ...companions].map((companion, seat) => ({ seat, kind: actorOf(seat), companion, marker: '' })),
      outcome: null, previous, created: started, updated: started, actions: new Map(),
    };
    state.matches.set(match.id, match);
    return match;
  }

  // Companions lock in and the question closes, as the server does once everyone has answered.
  function closeQuestion(match) {
    const table = match.quiz;
    quiz.close(table, state.quizPicks.shift());
    for (const [seat, given] of table.questions[table.index].answers.entries()) {
      if (seat) match.moves.push({ seq: match.moves.length + 1, actor: 'companion', seat, action: { type: 'answer', option: given?.option ?? null }, created_at: now() });
    }
    bump(match);
    if (table.phase !== 'over') return;
    match.outcome = quiz.quizResult(table);
    Object.assign(match, { status: 'completed', completedAt: now() });
    react(match, { win: 'human_won', draw: 'draw', loss: 'companion_won' }[match.outcome]);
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
      if (body.game !== 'quiz-battle' && body.quiz) return json({ detail: 'Only Quiz Battle takes quiz settings.', code: 'invalid_setup' }, 422);
      if (body.game !== 'would-you-rather' && body.would_you_rather) {
        return json({ detail: 'Only Would You Rather takes these settings.', code: 'invalid_setup' }, 422);
      }
      if (body.game !== '20-questions' && body.twenty_questions) {
        return json({ detail: 'These settings are only for 20 Questions.', code: 'invalid_setup' }, 422);
      }
      if (body.game !== 'love-talk' && body.love_talk) return json({ detail: 'These settings are only for Love Talk.', code: 'invalid_setup' }, 422);
      if (body.game === 'love-talk') {
        if (!body.companion || !love.PARTNERS.includes(body.companion)) {
          return json({ detail: 'Love Talk is for you and your partner.', code: 'not_a_partner' }, 422);
        }
        if (!love.MODES.includes(body.love_talk?.mode)) return json({ detail: 'Choose one of the six Love Talk modes.', code: 'invalid_setup' }, 422);
      }
      if (body.game === '20-questions' && (body.opponents?.length ?? 1) !== 1) {
        return json({ detail: '20 Questions is played by you and one companion.', code: 'invalid_players' }, 422);
      }
      const match = body.game === 'ludo' ? createLudo(body) : body.game === 'chess' ? createChess(body)
        : body.game === 'quiz-battle' ? createQuiz(body) : body.game === 'truth-or-dare' ? createTruth(body)
          : body.game === 'would-you-rather' ? createChoice(body) : body.game === '20-questions' ? createMystery(body)
            : body.game === 'love-talk' ? createLove(body) : create(body);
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
      if (match.game === 'truth-or-dare') {
        const refused = truth.play(match.truth, body.action, { now: clock, turns: state.truthTurns, pick: state.truthPick });
        if (refused) return conflict(match, refused.code, refused.detail);
        const { text, ...action } = body.action;
        match.moves.push({ seq: match.moves.length + 1, actor: 'human', seat: 0,
          action: { ...action, ...(text && { chars: text.length }) }, created_at: now() });
        bump(match);
        if (match.truth.ended) Object.assign(match, { status: 'completed', outcome: null, completedAt: now() });
        match.actions.set(body.action_id, true);
        return json(view(match));
      }
      if (match.game === 'would-you-rather') {
        const refused = choice.play(match.choice, body.action, { now: clock });
        if (refused?.status) return json({ detail: refused.detail, code: refused.code }, refused.status);
        if (refused) return conflict(match, refused.code, refused.detail);
        const { text, question, option_a: a, option_b: b, option, ...action } = body.action;
        const chars = [text, question, a, b].filter(Boolean).join('').length;
        match.moves.push({ seq: match.moves.length + 1, actor: 'human', seat: 0, action: { ...action, ...(chars && { chars }) }, created_at: now() });
        bump(match);
        if (match.choice.ended) Object.assign(match, { status: 'completed', outcome: null, completedAt: now() });
        match.actions.set(body.action_id, true);
        return json(view(match));
      }
      if (match.game === 'love-talk') {
        const refused = love.play(match.love, body.action, { now: clock });
        if (refused) return conflict(match, refused.code, refused.detail);
        const { text, option, ...action } = body.action;
        match.moves.push({ seq: match.moves.length + 1, actor: 'human', seat: 0, action: { ...action, ...(text && { chars: text.length }) }, created_at: now() });
        bump(match);
        if (match.love.ended) Object.assign(match, { status: 'completed', outcome: null, completedAt: now() });
        match.actions.set(body.action_id, true);
        return json(view(match));
      }
      if (match.game === '20-questions') {
        const refused = mystery.play(match.mystery, body.action, { now: clock, answers: state.clueAnswers });
        if (refused) return conflict(match, refused.code, refused.detail);
        const { text, aliases, ...action } = body.action;
        match.moves.push({ seq: match.moves.length + 1, actor: 'human', seat: 0, action: { ...action, ...(text && { chars: text.length }) }, created_at: now() });
        bump(match);
        if (match.mystery.ended) Object.assign(match, { status: 'completed', outcome: mystery.outcome(match.mystery), completedAt: now() });
        match.actions.set(body.action_id, true);
        return json(view(match));
      }
      if (match.game === 'quiz-battle') {
        const table = match.quiz;
        if (body.action.type === 'next') {
          if (table.phase === 'question') return conflict(match, 'question_open', 'Answer this question first.');
          quiz.openNext(table, state.quizDeadline);
          match.moves.push({ seq: match.moves.length + 1, actor: 'human', seat: 0, action: { type: 'next' }, created_at: now() });
          bump(match);
        } else {
          const item = table.questions[table.index];
          if (table.phase !== 'question' || item.deadline === 0) return conflict(match, 'question_closed', 'Time ran out for that question.');
          if (item.answers[0]) return conflict(match, 'already_answered', 'You already answered this question.');
          quiz.answer(table, body.action.option);
          match.moves.push({ seq: match.moves.length + 1, actor: 'human', seat: 0, action: body.action, created_at: now() });
          closeQuestion(match);
        }
        match.actions.set(body.action_id, true);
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
    if (action === 'speak') {
      if (!['truth-or-dare', 'would-you-rather', '20-questions', 'love-talk'].includes(match.game)) {
        return json({ detail: 'Only Truth or Dare companions speak this way.', code: 'not_a_talking_game' }, 422);
      }
      if (body.version < match.version) return json({ ...view(match), replayed: true });
      if (match.status === 'paused') return conflict(match, 'match_paused', 'This match is paused.');
      if (match.status !== 'active') return conflict(match, 'match_finished', 'This match has already ended.');
      if (body.version !== match.version) return conflict(match, 'version_conflict');
      const refused = match.game === 'love-talk' ? love.speak(match.love, state.lovePicks, state.loveLines)
        : match.game === 'would-you-rather' ? choice.speak(match.choice, state.choicePicks, state.choiceLines)
        : match.game === '20-questions' ? mystery.speak(match.mystery, { moves: state.clueMoves, answers: state.clueAnswers, lines: state.clueLines })
          : truth.speak(match.truth, state.truthLines);
      if (refused) return conflict(match, refused.code, refused.detail);
      bump(match);
      return json(view(match));
    }
    if (action === 'companion-move') {
      if (body.version < match.version) return json({ ...view(match), replayed: true });
      if (match.status === 'paused') return conflict(match, 'match_paused', 'This match is paused.');
      if (match.game === 'quiz-battle') {
        const table = match.quiz;
        // Nothing is due until a question runs out of time.
        if (table.phase !== 'question' || table.questions[table.index].deadline !== 0) return json({ ...view(match), replayed: true });
        closeQuestion(match);
        return json(view(match));
      }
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
      if (action === 'pause' && match.game === 'quiz-battle' && match.quiz.phase === 'question') {
        return conflict(match, 'question_open', 'Finish this question before pausing.');
      }
      match.status = target;
      bump(match);
      if (action === 'abandon' && match.game === 'truth-or-dare') truth.erase(match.truth);
      else if (action === 'abandon' && match.game === 'would-you-rather') choice.erase(match.choice);
      else if (action === 'abandon' && match.game === '20-questions') mystery.erase(match.mystery);
      else if (action === 'abandon' && match.game === 'love-talk') love.erase(match.love);
      else if (action === 'abandon') react(match, 'abandoned');
      return json(view(match));
    }
    if (action === 'pgn') return json({ filename: 'joyside-ai-chess-2026-12-01.pgn', pgn: '[Event "Casual game"]\n\n1. e4 e5 *' });
    if (action === 'restart') {
      const existing = [...state.matches.values()].find(item => item.request === body.request_id);
      if (existing) return json({ ...view(existing), replayed: true }, 201);
      if (match.status === 'active' || match.status === 'paused') {
        match.status = 'abandoned';
        if (match.game === 'truth-or-dare') truth.erase(match.truth);
        if (match.game === 'would-you-rather') choice.erase(match.choice);
        if (match.game === '20-questions') mystery.erase(match.mystery);
        if (match.game === 'love-talk') love.erase(match.love);
        bump(match);
      }
      if (match.game === 'love-talk') {
        const next = createLove({ companion: match.companion, love_talk: { mode: match.love.mode }, previous: match.id });
        next.request = body.request_id;
        return json(view(next), 201);
      }
      if (match.game === '20-questions') {
        const next = createMystery({ companion: match.companion, twenty_questions: { category: match.mystery.setup?.category ?? 'surprise' },
          previous: match.id });
        next.request = body.request_id;
        return json(view(next), 201);
      }
      if (match.game === 'would-you-rather') {
        const next = createChoice({ opponents: match.participants.slice(1).map(({ companion }) => ({ companion })),
          would_you_rather: { category: match.choice.category }, previous: match.id });
        next.request = body.request_id;
        return json(view(next), 201);
      }
      if (match.game === 'truth-or-dare') {
        const next = createTruth({ opponents: match.participants.slice(1).map(({ companion }) => ({ companion })), previous: match.id });
        next.request = body.request_id;
        return json(view(next), 201);
      }
      if (match.game === 'ludo') {
        const next = createLudo({ opponents: match.participants.slice(1).map(({ companion, seat }) => ({ companion, difficulty: match.table.levels[seat] })),
          difficulty: match.difficulty, colour: match.participants[0].marker, first: 'companion', previous: match.id });
        next.request = body.request_id;
        return json(view(next), 201);
      }
      if (match.game === 'quiz-battle') {
        const next = createQuiz({ opponents: match.participants.slice(1).map(({ companion }) => ({ companion })),
          quiz: { category: match.quiz.category, length: match.quiz.length }, previous: match.id });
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
      if (['truth-or-dare', 'would-you-rather', '20-questions', 'love-talk'].includes(match.game)) return json({ detail: 'Talk in the game itself.', code: 'talk_in_game' }, 409);
      if (!state.chatEnabled) return json({ detail: 'Chat during games is turned off.', code: 'game_chat_disabled' }, 403);
      if (match.chatTurns >= state.chatLimit) return json({ detail: 'Start a new match to keep chatting.', code: 'game_chat_limit' }, 429);
      if (match.game === 'quiz-battle' && match.status === 'active' && match.quiz.phase === 'question') {
        return json({ detail: 'Table talk opens again once this question closes.', code: 'question_open' }, 409);
      }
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

  return { state, handle, create, createChess, createLudo, createQuiz, createTruth, createChoice, createMystery, createLove, place, view };
}
