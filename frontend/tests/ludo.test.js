import test from 'node:test';
import assert from 'node:assert/strict';
import { boardCells, boardSize, colours, HOME, isSafe, rotateCell, tokenCell, tokenLayout, trackSquare, YARD, yards, yardSlots } from '../src/lib/games/ludoBoard.js';
import { distinctChoices, freshSteps, joinNames, landing, ludoSummary, moveHint, ordinal, PACE, playback, resultTitle, stepText,
  tablePlayers, tableStatus, whereabouts } from '../src/lib/games/ludo.js';

const cast = [{ key: 'aarav', name: 'Aarav', image: 'friend.jpg' }, { key: 'maa', name: 'Maa', image: 'parent.jpg' }];
const yard = () => Array(4).fill(YARD);

function match(fields = {}, position = {}) {
  return { id: 'm1', status: 'active', turn: 'human', outcome: null, companion: 'aarav', moves: [],
    participants: [{ seat: 0, kind: 'human', companion: null, marker: 'red' }, { seat: 1, kind: 'companion', companion: 'aarav', marker: 'green' },
      { seat: 2, kind: 'companion', companion: 'maa', marker: 'blue' }],
    position: { colours: ['red', 'green', 'blue'], tokens: [yard(), yard(), yard()], turn: 0, phase: 'roll', dice: null, legal_tokens: [], ranking: [], ...position },
    ...fields };
}
const players = tablePlayers(match(), cast, 'Dev');
const step = (seq, seat, action) => ({ seq, seat, actor: seat ? 'companion' : 'human', action });

test('the traditional layout has 225 cells, four yards and rotationally aligned starts', () => {
  assert.equal(boardCells.length, 225);
  assert.equal(new Set(boardCells.map(cell => `${cell.row}:${cell.col}`)).size, boardSize ** 2);
  assert.deepEqual(yards.map(yard => yard.colour), colours);
  assert.ok(yards.every(yard => yardSlots(yard).length === 4));
  const starts = colours.map(colour => boardCells.find(cell => cell.colour === colour && cell.start != null));
  assert.deepEqual(starts.map(({ row, col }) => [row, col]), [[6, 1], [1, 8], [8, 13], [13, 6]]);
  assert.deepEqual(rotateCell(6, 1, 4), { row: 6, col: 1 });
  assert.equal(boardCells.filter(cell => cell.safe).length, 4);
});

test('tokens are drawn on the same squares the server plays them on', () => {
  // The same points are checked against the server's board in backend/tests/test_ludo_engine.py.
  const points = { red: [[6, 1], [7, 0], [7, 1], [7, 6]], green: [[1, 8], [0, 7], [1, 7], [6, 7]],
    blue: [[8, 13], [7, 14], [7, 13], [7, 8]], yellow: [[13, 6], [14, 7], [13, 7], [8, 7]] };
  for (const [colour, cells] of Object.entries(points)) {
    assert.deepEqual([0, 50, 51, 56].map(progress => { const { row, col } = tokenCell(colour, progress); return [row, col]; }), cells);
  }
  for (const colour of colours) {
    const path = Array.from({ length: HOME + 1 }, (_, progress) => tokenCell(colour, progress));
    assert.equal(new Set(path.map(cell => `${cell.row}:${cell.col}`)).size, HOME + 1);
    for (let index = 1; index < path.length; index += 1) {
      const [rows, cols] = [Math.abs(path[index].row - path[index - 1].row), Math.abs(path[index].col - path[index - 1].col)];
      assert.ok(Math.max(rows, cols) === 1, `${colour} steps to a touching square at ${index}`);
    }
  }
  assert.equal(trackSquare('green', 0), 13);
  assert.equal(trackSquare('yellow', 20), 7);
  assert.equal(trackSquare('red', YARD), null);
  assert.equal(trackSquare('red', 51), null);
  assert.deepEqual([0, 8, 13, 5].map(progress => isSafe('blue', progress)), [true, true, true, false]);
  const stars = boardCells.filter(cell => cell.safe || cell.start != null).map(cell => `${cell.row}:${cell.col}`).sort();
  const safe = Array.from({ length: 52 }, (_, progress) => progress).filter(progress => progress <= 50 && isSafe('red', progress))
    .map(progress => tokenCell('red', progress)).map(cell => `${cell.row}:${cell.col}`).sort();
  assert.deepEqual(safe, stars);
});

test('tokens sharing a square are spread out, and yard tokens keep their own places', () => {
  const layout = tokenLayout(['red', 'blue'], [[5, 5, YARD, YARD], [30, HOME, HOME, HOME]]);
  const at = (seat, token) => layout.find(entry => entry.seat === seat && entry.token === token);
  assert.equal(layout.length, 8);
  assert.notDeepEqual(at(0, 0).centre, at(0, 1).centre);
  assert.ok(at(0, 0).stacked && at(0, 1).stacked && !at(0, 2).stacked);
  assert.equal(new Set([1, 2, 3].map(token => JSON.stringify(at(1, token).centre))).size, 3);
  assert.equal(new Set(layout.map(entry => JSON.stringify(entry.centre))).size, 8);
  assert.deepEqual(at(0, 2).centre, yardSlots(yards[0])[2]);
});

test('playback shows committed steps one square at a time and ends where the server does', () => {
  const start = match({}, { tokens: [[3, YARD, YARD, YARD], yard(), [32, YARD, YARD, YARD]] }).position;
  const steps = [step(7, 0, { type: 'roll', value: 3, result: 'choose', next: 0 }),
    step(8, 0, { type: 'move', token: 0, value: 3, from: 3, to: 6, captured: [{ seat: 2, token: 0 }], again: true, bonus: ['capture'], next: 0 })];
  const frames = playback(start, steps);
  assert.equal(frames[0].rolling, true);
  assert.deepEqual([frames[0].face, frames[0].seq, frames[1].face, frames[1].seq], [null, 6, 3, 7], 'the die is not shown before it lands');
  assert.deepEqual(frames.slice(2).map(frame => frame.tokens[0][0]), [4, 5, 6, 6]);
  assert.deepEqual(frames.map(frame => frame.tokens[2][0]), [32, 32, 32, 32, 32, YARD], 'a capture shows after the landing');
  assert.deepEqual(frames.slice(2).map(frame => frame.seq), [7, 7, 7, 8]);
  assert.equal(frames.at(-1).sound, 'capture');
  assert.ok(frames.every(frame => frame.ms > 0 && frame.ms <= PACE.yourPass));
  assert.deepEqual(start.tokens[0], [3, YARD, YARD, YARD], 'the server’s position is not changed');
  assert.deepEqual(playback(start, []), []);
  const [, passed] = playback(start, [step(7, 1, { type: 'roll', value: 2, result: 'no_move', reasons: ['needs_six'], next: 2 })]);
  const [, mine] = playback(start, [step(7, 0, { type: 'roll', value: 2, result: 'no_move', reasons: ['needs_six'], next: 1 })]);
  assert.ok(mine.ms > passed.ms, 'the user gets longer to read why their turn passed');
});

test('only steps that follow on from what was shown are played back', () => {
  const before = match({ moves: [step(1, 0, {}), step(2, 1, {})] });
  const after = match({ moves: [step(1, 0, {}), step(2, 1, {}), step(3, 2, {}), step(4, 0, {})] });
  assert.deepEqual(freshSteps(before, after).map(item => item.seq), [3, 4]);
  assert.deepEqual(freshSteps(after, after), []);
  assert.deepEqual(freshSteps(before, match({ moves: [step(9, 0, {})] })), [], 'a gap');
  assert.deepEqual(freshSteps(before, { ...after, id: 'm2' }), [], 'another match');
});

test('steps are described from the record, with the reason only when the user can’t move', () => {
  assert.equal(stepText(step(1, 0, { type: 'roll', value: 4, result: 'no_move', reasons: ['needs_six'] }), players),
    'You rolled a 4 and couldn’t move (a six brings a token out)');
  assert.equal(stepText(step(1, 0, { type: 'roll', value: 4, result: 'no_move', reasons: ['needs_exact', 'own_token'] }), players),
    'You rolled a 4 and couldn’t move (getting home takes the exact number and your own token is in the way)');
  assert.equal(stepText(step(1, 1, { type: 'roll', value: 4, result: 'no_move', reasons: ['needs_six'] }), players), 'Aarav rolled a 4 and couldn’t move');
  assert.equal(stepText(step(1, 2, { type: 'roll', value: 6, result: 'third_six' }), players), 'Maa rolled a third six in a row and lost the turn');
  assert.equal(stepText(step(1, 1, { type: 'move', token: 0, value: 6, from: YARD, to: 0, again: true }), players), 'Aarav brought a token out and rolls again');
  assert.equal(stepText(step(1, 1, { type: 'move', token: 0, value: 3, from: 1, to: 4, captured: [{ seat: 0, token: 1 }], again: true }), players),
    'Aarav moved 3, captured your token and rolls again');
  assert.equal(stepText(step(1, 0, { type: 'move', token: 0, value: 3, from: 1, to: 4, captured: [{ seat: 1, token: 1 }, { seat: 2, token: 0 }] }), players),
    'You moved 3 and captured Aarav’s token and Maa’s token');
  assert.equal(stepText(step(1, 2, { type: 'move', token: 0, value: 3, from: 53, to: HOME, home: true, place: 1 }), players), 'Maa got a token home and finished 1st');
});

test('the status line follows the server’s status, turn and phase', () => {
  assert.deepEqual(tableStatus(match(), players), { title: 'Your turn', detail: 'Roll the dice.' });
  assert.equal(tableStatus(match({}, { phase: 'move', dice: 5 }), players).title, 'You rolled a 5');
  assert.equal(tableStatus(match({ moves: [step(1, 0, { type: 'move', again: true })] }), players).title, 'Roll again');
  assert.equal(tableStatus(match({ turn: 'companion' }, { turn: 2 }), players).title, 'Maa’s turn');
  assert.match(tableStatus(match({ turn: 'companion' }, { turn: 2, ranking: [1, 0] }), players).detail, /You finished 2nd/);
  assert.equal(tableStatus(match({ status: 'paused' }), players).title, 'Paused');
  assert.equal(tableStatus(match({ status: 'abandoned', turn: null }), players).title, 'This match ended early');
  assert.equal(resultTitle(match({ outcome: 'win' }, { ranking: [0, 2, 1] }), players), 'You won!');
  assert.equal(resultTitle(match({ outcome: 'loss' }, { ranking: [2, 1, 0] }), players), 'You came 3rd');
  assert.equal(resultTitle(match({ outcome: 'loss' }, { ranking: [1, 0] }), players), 'Aarav won');
});

test('move hints describe the server’s legal tokens and equal ones are listed once', () => {
  const position = match({}, { phase: 'move', dice: 6, tokens: [[YARD, YARD, 2, 50], yard(), [34, YARD, YARD, YARD]], legal_tokens: [0, 1, 2, 3] }).position;
  assert.deepEqual([0, 2, 3].map(token => moveHint(position, token)), ['comes out of the yard', 'reaches a safe square', 'gets home']);
  assert.deepEqual(distinctChoices(position), [0, 2, 3]);
  assert.deepEqual([0, 2].map(token => landing(position, token)), [0, 8]);
  assert.equal(moveHint({ ...position, dice: 5, tokens: [[3, 46, 52, YARD], yard(), [34, YARD, YARD, YARD]] }, 1), 'enters the home lane');
  // Blue's 34 and red's 8 share a starred square, where nothing is captured; blue's 35 and red's 9 don't.
  assert.equal(moveHint({ ...position, dice: 3, tokens: [[6, YARD, YARD, YARD], yard(), [35, YARD, YARD, YARD]] }, 0), 'captures a token');
  assert.equal(moveHint({ ...position, dice: 2, tokens: [[6, YARD, YARD, YARD], yard(), [34, YARD, YARD, YARD]] }, 0), 'reaches a safe square');
  assert.equal(moveHint({ ...position, dice: 2, tokens: [[9, YARD, YARD, YARD], yard(), yard()] }, 0), 'lands 45 from home');
});

test('places, names and summaries read naturally', () => {
  assert.deepEqual([1, 2, 3, 4].map(ordinal), ['1st', '2nd', '3rd', '4th']);
  assert.deepEqual([[], ['A'], ['A', 'B'], ['A', 'B', 'C']].map(joinNames), ['', 'A', 'A and B', 'A, B and C']);
  assert.equal(whereabouts([YARD, 4, 52, HOME]), '1 in the yard, 1 on the track, 1 in the home lane, 1 home');
  assert.deepEqual(players.map(player => [player.name, player.colour]), [['Dev', 'red'], ['Aarav', 'green'], ['Maa', 'blue']]);
  const nameOf = key => cast.find(item => item.key === key)?.name ?? 'A companion';
  const item = { companions: ['aarav', 'maa'], status: 'completed', outcome: 'loss', position: { ranking: [2, 0, 1] } };
  assert.equal(ludoSummary(item, nameOf), 'You came 2nd');
  assert.equal(ludoSummary({ ...item, companions: ['maa'], position: { ranking: [1, 0] } }, nameOf), 'Maa won');
  assert.equal(ludoSummary({ ...item, outcome: 'win' }, nameOf), 'You won');
  assert.equal(ludoSummary({ ...item, status: 'abandoned', outcome: null }, nameOf), 'Ended early');
  assert.equal(ludoSummary({ ...item, status: 'paused' }, nameOf), 'Paused');
});
