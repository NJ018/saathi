import test from 'node:test';
import assert from 'node:assert/strict';
import { boardCells, boardSize, colours, rotateCell, yards, yardSlots } from '../src/lib/games/ludoBoard.js';
import { createLudoPreview, ludoPreviewReducer, makeLudoPlayers, previewPositions } from '../src/lib/games/ludoPreview.js';

const companions = [{ key: 'aarav', name: 'Aarav' }, { key: 'meera', name: 'Meera' }, { key: 'maa', name: 'Maa' }];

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

test('two preview players sit opposite each other and four get distinct colours', () => {
  assert.deepEqual(makeLudoPlayers('Dev', companions.slice(0, 1)).map(player => player.colour), ['red', 'blue']);
  assert.deepEqual(makeLudoPlayers('Dev', companions).map(player => player.colour), colours);
});

test('the Ludo demo moves only after a scripted reveal and finishes after its fixed sequence', () => {
  const players = makeLudoPlayers('Dev', companions.slice(0, 1));
  let state = createLudoPreview(players);
  assert.equal(ludoPreviewReducer(state, { type: 'move', players }), state);
  for (const expectedFace of [3, 3, 5, 5, 3, 3]) {
    const previous = state;
    state = ludoPreviewReducer(state, { type: 'roll' });
    assert.equal(state.phase, 'rolling');
    assert.deepEqual(state.steps, previous.steps);
    state = ludoPreviewReducer(state, { type: 'reveal' });
    assert.equal(state.face, expectedFace);
    assert.deepEqual(state.steps, previous.steps);
    const next = previewPositions(players[state.turn].colour, state.steps[state.turn]).next;
    state = ludoPreviewReducer(state, { type: 'move', players });
    assert.deepEqual(previewPositions(state.lastMove.colour, state.lastMove.step).current, next);
  }
  assert.equal(state.phase, 'complete');
  assert.equal(ludoPreviewReducer(state, { type: 'roll' }), state);
  assert.deepEqual(ludoPreviewReducer(state, { type: 'restart', players }), createLudoPreview(players));
});
