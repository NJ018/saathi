// A small Ludo for the fake /games API. Events and positions are shaped like the FastAPI responses.
// Companions always move the first token they can, and dice come from a queue, so tests can script matches.
import { HOME, isSafe, trackSquare, YARD } from '../src/lib/games/ludoBoard.js';

const COLOURS = ['red', 'green', 'blue', 'yellow'];

export const LUDO = { key: 'ludo', name: 'Ludo', player_counts: [2, 3, 4], default_level: 'medium',
  first_player: ['human', 'companion', 'random'], colours: COLOURS };

export function seatColours(colour, seats) {
  const step = seats === 2 ? 2 : 1;
  return Array.from({ length: seats }, (_, seat) => COLOURS[(COLOURS.indexOf(colour) + seat * step) % 4]);
}

export function newTable({ opponents, difficulty, colour = 'red', first = 'human' }) {
  const seats = opponents.length + 1;
  return { rules: 1, colours: seatColours(colour, seats), levels: [null, ...opponents.map(item => item.difficulty ?? difficulty)],
    tokens: Array.from({ length: seats }, () => Array(4).fill(YARD)), turn: first === 'companion' ? 1 : 0, phase: 'roll',
    dice: null, sixes: 0, ranking: [], stats: Array.from({ length: seats }, () => ({ rolls: 0, sixes: 0, captures: 0, lost: 0 })) };
}

function landing(from, die) {
  if (from === YARD) return die === 6 ? 0 : null;
  return from !== HOME && from + die <= HOME ? from + die : null;
}

function reason(table, seat, token, die) {
  const row = table.tokens[seat];
  const to = landing(row[token], die);
  if (to == null) return row[token] === YARD ? 'needs_six' : 'needs_exact';
  return !isSafe(table.colours[seat], to) && row.some((step, index) => index !== token && step === to) ? 'own_token' : null;
}

export function legalTokens(table) {
  return table.phase === 'move' ? [0, 1, 2, 3].filter(token => !reason(table, table.turn, token, table.dice)) : [];
}

function pass(table) {
  const seats = table.tokens.length;
  do table.turn = (table.turn + 1) % seats; while (table.ranking.includes(table.turn));
  Object.assign(table, { phase: 'roll', dice: null, sixes: 0 });
}

export function rollDie(table, die) {
  const seat = table.turn;
  const event = { type: 'roll', value: die };
  table.stats[seat].rolls += 1;
  if (die === 6) table.stats[seat].sixes += 1;
  table.sixes = die === 6 ? table.sixes + 1 : 0;
  const reasons = [0, 1, 2, 3].filter(token => table.tokens[seat][token] !== HOME).map(token => reason(table, seat, token, die));
  if (table.sixes === 3) {
    event.result = 'third_six';
    pass(table);
  } else if (reasons.includes(null)) {
    event.result = 'choose';
    const choices = new Set([0, 1, 2, 3].filter(token => !reason(table, seat, token, die)).map(token => table.tokens[seat][token])).size;
    if (choices > 1) event.choices = choices;
    Object.assign(table, { phase: 'move', dice: die });
  } else {
    Object.assign(event, { result: 'no_move', reasons: [...new Set(reasons)].sort() });
    if (die === 6) event.again = true;
    else pass(table);
  }
  event.next = table.turn;
  return { seat, event };
}

export function moveToken(table, token) {
  const { turn: seat, dice } = table;
  const from = table.tokens[seat][token];
  const to = landing(from, dice);
  const square = isSafe(table.colours[seat], to) ? null : trackSquare(table.colours[seat], to);
  const captured = table.tokens.flatMap((row, other) => other === seat || square == null ? [] : row.flatMap((step, index) =>
    trackSquare(table.colours[other], step) === square ? [{ seat: other, token: index }] : []));
  const event = { type: 'move', token, value: dice, from, to };
  table.tokens[seat][token] = to;
  for (const victim of captured) {
    table.tokens[victim.seat][victim.token] = YARD;
    table.stats[seat].captures += 1;
    table.stats[victim.seat].lost += 1;
  }
  if (captured.length) event.captured = captured;
  if (to === HOME) event.home = true;
  if (table.tokens[seat].every(step => step === HOME)) {
    table.ranking.push(seat);
    event.place = table.ranking.length;
    const left = table.tokens.map((_, index) => index).filter(index => !table.ranking.includes(index));
    if (left.length === 1) {
      table.ranking.push(left[0]);
      Object.assign(table, { turn: null, phase: 'over', dice: null, sixes: 0 });
    } else pass(table);
  } else if (dice === 6 || captured.length || to === HOME) {
    event.again = true;
    Object.assign(table, { phase: 'roll', dice: null });
  } else pass(table);
  event.next = table.turn;
  return { seat, event };
}
