import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { afterMove, arrange, kingInCheck, lastMove, lead, moveRows, readFen, resultText, squareLabel, squaresFor, stepText, tableStatus,
  takenBy } from '../src/lib/games/chess.js';
import { chessFrameTime, manner, moveSound, PACE, playReply, thinkingTime } from '../src/lib/games/chessPlayback.js';
import { SPEEDS } from '../src/lib/games/ludoPace.js';
import { personas } from './fixtures.js';

const START = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1';
const { mate, lost, endgame } = JSON.parse(readFileSync(new URL('./chessGames.json', import.meta.url)));
const companions = personas.flatMap(category => category.characters.map(item => item.key));
const at = (men, square) => men.find(man => man.square === square);

function match(fields = {}, position = {}) {
  return { id: 'm1', status: 'active', turn: 'human', outcome: null, companion: 'aarav', version: 1, moves: [],
    position: { fen: START, turn: 'white', check: false, san: [], captured: { white: [], black: [] }, result: null, claim: null, draw_offer: false, ...position },
    ...fields };
}
const step = (seq, seat, action) => ({ seq, seat, actor: seat ? 'companion' : 'human', action });

test('squares run from the far corner to the near one, for either colour', () => {
  const white = squaresFor('white');
  assert.equal(white.length, 64);
  assert.deepEqual([white[0], white[7], white[56], white[63]], ['a8', 'h8', 'a1', 'h1']);
  assert.deepEqual(squaresFor('black'), white.toReversed());
});

test('a position is read from its FEN', () => {
  const men = readFen(START);
  assert.equal(men.length, 32);
  assert.deepEqual(at(men, 'e1'), { square: 'e1', kind: 'king', colour: 'white' });
  assert.deepEqual(at(men, 'd8'), { square: 'd8', kind: 'queen', colour: 'black' });
  assert.equal(at(men, 'e4'), undefined);
  assert.deepEqual(readFen('8/8/8/3k4/8/8/1R6/K7 b - - 0 1').map(man => man.square), ['d5', 'b2', 'a1']);
});

test('pieces keep their ids through moves, captures, castling, en passant and promotion', () => {
  // Every move of every scripted game: what the board draws for a move must be what the server then says.
  for (const { plies } of [mate, lost, endgame]) {
    let men = arrange([], plies[0].position.fen);
    assert.equal(new Set(men.map(man => man.id)).size, men.length);
    for (const { action, position } of plies.slice(1)) {
      const moved = at(men, action.from).id;
      const taken = action.captured && at(men, action.captured.square).id;
      const drawn = afterMove(men, action);
      const next = arrange(men, position.fen);
      assert.deepEqual(readFen(position.fen).map(man => ({ ...man, id: at(next, man.square).id })), next);
      assert.equal(at(next, action.to).id, moved, `${action.san} keeps its id`);
      assert.equal(at(next, action.to).kind, action.promotion ?? action.piece);
      if (taken != null) assert.equal(next.some(man => man.id === taken), false);
      assert.equal(next.length, men.length - (action.captured ? 1 : 0));
      assert.deepEqual(drawn.toSorted((a, b) => a.id - b.id), next.toSorted((a, b) => a.id - b.id));
      assert.deepEqual(arrange(drawn, position.fen), next);
      men = next;
    }
  }
});

test('a position that isn’t the next one still gets one id for each piece', () => {
  const later = arrange(arrange([], START), mate.plies.at(-1).position.fen);
  assert.equal(new Set(later.map(man => man.id)).size, later.length);
  const fewer = arrange(arrange([], '8/8/8/3k4/8/8/1R6/K7 b - - 0 1'), START);
  assert.equal(new Set(fewer.map(man => man.id)).size, 32);
});

test('checks, taken pieces and the count ahead come from the position', () => {
  const check = endgame.plies.find(ply => ply.position.check).position;
  assert.equal(kingInCheck(check), 'e8');
  assert.equal(kingInCheck(mate.plies[0].position), null);
  const over = mate.plies.at(-1).position;
  assert.equal(lead(over, 'white'), 1);
  assert.equal(lead(over, 'black'), 0);
  assert.deepEqual(takenBy({ captured: { white: ['pawn', 'queen', 'knight'], black: [] } }, 'white'), ['queen', 'knight', 'pawn']);
  assert.deepEqual(moveRows(['e4', 'e5', 'Nf3']), [{ number: 1, white: 'e4', black: 'e5' }, { number: 2, white: 'Nf3', black: undefined }]);
  assert.deepEqual(moveRows([]), []);
  const offered = match({ moves: [step(1, 0, { type: 'move', from: 'e2', to: 'e4' }), step(2, 0, { type: 'offer_draw', accepted: false })] });
  assert.equal(lastMove(offered).to, 'e4');
  assert.equal(lastMove(match()), null);
});

test('squares are announced with what stands on them and what can be done', () => {
  const pawn = { square: 'e2', kind: 'pawn', colour: 'white' };
  assert.equal(squareLabel('e2', pawn), 'e2, white pawn');
  assert.equal(squareLabel('e2', pawn, { selected: true }), 'e2, white pawn, selected');
  assert.equal(squareLabel('e4', undefined, { target: {} }), 'e4, empty, can move here');
  assert.equal(squareLabel('d5', { kind: 'queen', colour: 'black' }, { target: { captured: {} } }), 'd5, black queen, can capture');
  assert.equal(squareLabel('e1', { kind: 'king', colour: 'white' }, { checked: true }), 'e1, white king, in check');
});

test('steps are put into words', () => {
  const said = (seat, action) => stepText(step(1, seat, action), 'Aarav');
  assert.equal(said(0, { type: 'move', piece: 'pawn', to: 'e4' }), 'You moved the pawn to e4.');
  assert.equal(said(1, { type: 'move', piece: 'knight', to: 'f6', captured: { piece: 'pawn', square: 'f6' }, check: true }), 'Aarav moved the knight to f6, taking a pawn. Check.');
  assert.equal(said(0, { type: 'move', piece: 'king', to: 'g1', castle: { from: 'h1', to: 'f1' } }), 'You castled kingside.');
  assert.equal(said(1, { type: 'move', piece: 'king', to: 'c8', castle: { from: 'a8', to: 'd8' } }), 'Aarav castled queenside.');
  assert.equal(said(0, { type: 'move', piece: 'pawn', to: 'a8', promotion: 'queen' }), 'You moved the pawn to a8, and it became a queen.');
  assert.equal(said(0, { type: 'move', piece: 'queen', to: 'f7', check: true, result: 'checkmate' }), 'You moved the queen to f7. Checkmate.');
  assert.equal(said(0, { type: 'resign' }), 'You resigned.');
  assert.equal(said(0, { type: 'offer_draw', accepted: false }), 'Aarav would rather play on.');
  assert.equal(said(0, { type: 'offer_draw', accepted: true }), 'Aarav agreed to a draw.');
  assert.equal(said(0, { type: 'claim_draw' }), 'You claimed a draw.');
});

test('the line above the board says whose turn it is and what matters', () => {
  assert.deepEqual(tableStatus(match(), 'Aarav'), { title: 'Your turn', detail: 'You have the white pieces.' });
  assert.equal(tableStatus(match({ turn: 'companion' }), 'Aarav').title, 'Aarav’s turn');
  assert.equal(tableStatus(match({ status: 'paused' }), 'Aarav').title, 'Paused');
  const long = { san: ['e4', 'e5'] };
  assert.equal(tableStatus(match({}, long), 'Aarav').detail, '');
  assert.equal(tableStatus(match({}, { ...long, check: true }), 'Aarav').detail, 'You’re in check.');
  assert.equal(tableStatus(match({}, { ...long, claim: 'fifty_moves' }), 'Aarav').detail, 'You can claim a draw.');
  assert.equal(tableStatus(match({ moves: [step(3, 0, { type: 'offer_draw', accepted: false })] }, long), 'Aarav').detail, 'Aarav would rather play on.');
});

test('every ending is explained', () => {
  const ended = (outcome, result, san = ['e4', 'e5', 'Qh5']) => resultText(match({ status: 'completed', outcome }, { result, san }), 'Aarav');
  assert.deepEqual(ended('win', 'checkmate'), { title: 'You won!', detail: 'Checkmate in 2 moves. Nicely played.' });
  assert.equal(ended('loss', 'checkmate').title, 'Aarav won');
  assert.match(ended('loss', 'resignation').detail, /^You resigned/);
  for (const reason of ['stalemate', 'insufficient_material', 'threefold_repetition', 'fivefold_repetition', 'fifty_moves', 'seventyfive_moves', 'draw_agreement']) {
    assert.equal(ended('draw', reason).title, 'It’s a draw');
    assert.match(ended('draw', reason).detail, /\w\.$|\w: .+\.$/, reason);
  }
});

test('each companion takes their own time, within limits that grow with how hard the move looked', () => {
  const limits = { forced: [700, 1500], simple: [1300, 2200], normal: [1500, 3000], complex: [2000, 4000] };
  for (const key of companions) {
    assert.match(manner(key).thinking, /^is .+…$/, key);
    for (const [pace, [low, high]] of Object.entries(limits)) {
      for (let seq = 1; seq < 30; seq += 1) {
        const thinking = thinkingTime(key, pace, seq);
        const turn = thinking + PACE.pick + PACE.slide + PACE.settle;
        assert.ok(turn >= low && turn <= high, `${key} ${pace} ${turn}`);
        assert.equal(thinking, thinkingTime(key, pace, seq));
      }
    }
  }
  assert.equal(new Set(companions.map(key => manner(key).thinking)).size, 9);
  const mean = key => Array.from({ length: 30 }, (_, seq) => thinkingTime(key, 'normal', seq)).reduce((a, b) => a + b) / 30;
  assert.ok(mean('papa') > mean('aarav'));
  assert.equal(thinkingTime('nobody', undefined, 3), thinkingTime('nobody', 'normal', 3));
});

test('time the engine spent counts towards the pause, and speeds change it', () => {
  const think = { stage: 'think', ms: 2000, spent: 0 };
  assert.equal(chessFrameTime(think, 'normal'), 2000);
  assert.equal(chessFrameTime({ ...think, spent: 700 }, 'normal'), 1300);
  assert.equal(chessFrameTime({ ...think, spent: 9000 }, 'normal'), 0);
  assert.equal(chessFrameTime(think, 'fast'), 2000 * SPEEDS.fast.pauses);
  assert.equal(chessFrameTime(think, 'relaxed'), 2000 * SPEEDS.relaxed.pauses);
  assert.equal(chessFrameTime({ stage: 'slide', ms: PACE.slide }, 'fast'), Math.round(PACE.slide * SPEEDS.fast.motion));
  assert.equal(chessFrameTime(think, 'unheard-of'), 2000);
});

test('a companion’s reply plays out as thinking, lifting, sliding and settling', () => {
  const [first, second] = [lost.plies[3], lost.plies[4]];
  const before = arrange([], first.position.fen);
  const previous = match({ moves: [step(3, 0, first.action)] }, first.position);
  const next = match({ version: 2, moves: [step(3, 0, first.action), step(4, 1, { ...second.action, pace: 'complex' })] }, second.position);
  const frames = playReply(previous, next, { before, spent: 400 });
  assert.deepEqual(frames.map(frame => frame.stage), ['think', 'pick', 'slide', 'settle']);
  assert.ok(frames.slice(0, 2).every(frame => frame.match === previous && frame.men === before && frame.seq === 3), 'nothing is given away early');
  assert.ok(frames.slice(2).every(frame => !frame.match && frame.seq === 4));
  assert.equal(frames[0].spent, 400);
  assert.equal(frames[0].ms, thinkingTime('aarav', 'complex', 4));
  assert.equal(frames[1].picked, 'd8');
  assert.equal(frames[2].sound, 'check');
  assert.deepEqual(playReply(previous, next, { before, still: true }).map(frame => frame.stage), ['think']);
  // Nothing plays for the user's own move, another match, or an answer several moves on.
  assert.deepEqual(playReply(match(), previous, { before }), []);
  assert.deepEqual(playReply(previous, { ...next, id: 'm2' }, { before }), []);
  assert.deepEqual(playReply({ ...previous, moves: [step(1, 0, {})] }, next, { before }), []);
  assert.deepEqual(playReply(previous, previous, { before }), []);
});

test('a captured piece stays until the capturing one slides in', () => {
  const index = mate.plies.findIndex(ply => ply.action?.captured);
  const [first, second] = [mate.plies[index - 1], mate.plies[index]];
  const before = arrange([], first.position.fen);
  const previous = match({ moves: [step(1, 0, {})] }, first.position);
  const frames = playReply(previous, match({ moves: [step(1, 0, {}), step(2, 1, second.action)] }, second.position), { before });
  assert.deepEqual(frames[2].leaving.map(man => man.square), [second.action.captured.square]);
  assert.equal(moveSound({ captured: {} }), 'capture');
  assert.equal(moveSound({ castle: {} }), 'castle');
  assert.equal(moveSound({}), 'move');
});
