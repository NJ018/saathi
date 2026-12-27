import test from 'node:test';
import assert from 'node:assert/strict';
import { boardWithout, cellLabel, companionReply, conflictNotice, gameFailure, headline, levelLabel, markerOf, percent,
  playSearch, resultText, summaryStatus, talkHistory } from '../src/lib/games/tictactoe.js';
import { changeMatch, companionMove, createMatch, deleteMatch, getMatches, playMove } from '../src/api/client.js';

const participants = [{ seat: 0, kind: 'human', companion: null, marker: 'O' }, { seat: 1, kind: 'companion', companion: 'meera', marker: 'X' }];
const match = (fields = {}) => ({ status: 'active', turn: 'human', participants, moves: [], ...fields });

test('squares are announced by position, mark and winning line', () => {
  assert.equal(cellLabel(0, null), 'Top left, empty');
  assert.equal(cellLabel(4, 'X'), 'Centre, X');
  assert.equal(cellLabel(8, 'O', true), 'Bottom right, O, winning line');
});

test('headlines follow the server’s status, turn and outcome', () => {
  assert.equal(headline(match(), 'Meera'), 'Your turn (O)');
  assert.equal(headline(match({ turn: 'companion' }), 'Meera'), 'Meera’s turn');
  assert.equal(headline(match(), 'Meera', { thinking: true }), 'Meera is thinking…');
  assert.equal(headline(match({ status: 'paused' }), 'Meera'), 'Paused');
  assert.equal(headline(match({ status: 'abandoned', turn: null }), 'Meera'), 'This match ended early');
  assert.equal(headline(match({ status: 'completed', outcome: 'win' }), 'Meera'), 'You won!');
  assert.equal(headline(match({ status: 'completed', outcome: 'loss' }), 'Meera'), 'Meera won');
  assert.equal(headline(match({ status: 'completed', outcome: 'draw' }), 'Meera'), 'It’s a draw');
  assert.equal(resultText('draw', 'Meera').title, 'It’s a draw');
  assert.equal(markerOf(match(), 'companion'), 'X');
});

test('the companion’s reply is found among the moves a response added', () => {
  const before = match({ moves: [{ seq: 1, actor: 'companion', action: { cell: 4 } }] });
  const after = match({ moves: [...before.moves, { seq: 2, actor: 'human', action: { cell: 0 } }, { seq: 3, actor: 'companion', action: { cell: 8 } }] });
  assert.equal(companionReply(before, after), 8);
  assert.equal(companionReply(after, after), null);
  const humanWon = match({ moves: [...before.moves, { seq: 2, actor: 'human', action: { cell: 0 } }] });
  assert.equal(companionReply(before, humanWon), null);
  assert.deepEqual(boardWithout(['X', null, 'O'], 2), ['X', null, null]);
});

test('summaries, levels and rates never invent a result', () => {
  assert.equal(summaryStatus({ status: 'paused' }, 'Meera'), 'Paused');
  assert.equal(summaryStatus({ status: 'active' }, 'Meera'), 'In progress');
  assert.equal(summaryStatus({ status: 'abandoned', outcome: null }, 'Meera'), 'Ended early');
  assert.equal(summaryStatus({ status: 'completed', outcome: 'loss' }, 'Meera'), 'Meera won');
  assert.equal(levelLabel([{ key: 'hard', label: 'Hard' }], 'hard'), 'Hard');
  assert.equal(levelLabel(undefined, 'medium'), 'Medium');
  assert.equal(percent(null), '–');
  assert.equal(percent(2 / 3), '67%');
});

test('errors become plain, specific messages', () => {
  assert.match(conflictNotice({ code: 'cell_taken' }), /square was just taken/);
  assert.match(conflictNotice({ code: 'match_paused' }), /paused/);
  assert.match(conflictNotice({ code: 'version_conflict' }), /another tab/);
  assert.equal(gameFailure(Object.assign(new Error('x'), { name: 'AbortError' })), null);
  assert.match(gameFailure(new TypeError('Failed to fetch')), /Couldn’t reach JoySide AI/);
  assert.equal(gameFailure({ status: 429, message: 'That’s all the chat for this match.' }), 'That’s all the chat for this match.');
  assert.equal(gameFailure({ status: 404 }), 'This match isn’t available.');
  assert.match(gameFailure({ status: 500 }), /couldn’t save/);
});

test('table talk history keeps delivered messages only, newest last and bounded', () => {
  const entries = [
    { from: 'companion', text: 'Ready?' },
    { from: 'notice', text: 'AI companion notice' },
    { from: 'you', text: 'x'.repeat(2500) },
    { from: 'you', text: 'Lost in transit', status: 'failed' },
    { from: 'you', text: 'Still sending', status: 'sending' },
  ];
  const history = talkHistory(entries);
  assert.deepEqual(history.map(item => item.role), ['assistant', 'user']);
  assert.equal(history[1].text.length, 2000);
  assert.equal(talkHistory(Array.from({ length: 20 }, (_, i) => ({ from: 'you', text: `m${i}` }))).length, 12);
});

test('match links keep the companion context', () => {
  assert.equal(playSearch('aarav', 'abc'), '?companion=aarav&match=abc');
  assert.equal(playSearch(null, 'abc'), '?match=abc');
  assert.equal(playSearch('aarav', null), '?companion=aarav');
  assert.equal(playSearch(null, null), '');
});

test('game requests send only the intended move, with the account header', async t => {
  const calls = [];
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    calls.push({ url, method: options.method ?? 'GET', body: options.body ? JSON.parse(options.body) : null, account: options.headers.get('X-Saathi-Account') });
    return new Response('{}');
  });
  await createMatch('acct', { game: 'tic-tac-toe', companion: 'aarav', difficulty: 'hard', first: 'human', request_id: 'req-12345' });
  await playMove('acct', 'm/1', { action: { cell: 4 }, version: 2, action_id: 'act-12345' });
  await companionMove('acct', 'm1', 3);
  await changeMatch('acct', 'm1', 'pause');
  await getMatches('acct', 'saved', { game: 'tic-tac-toe' });
  await getMatches('acct', 'recent', { cursor: 'next page' });
  await deleteMatch('acct', 'm1');
  assert.deepEqual(calls.map(call => [call.method, call.url.replace('http://localhost:8000', '')]), [
    ['POST', '/games/matches'], ['POST', '/games/matches/m%2F1/moves'], ['POST', '/games/matches/m1/companion-move'],
    ['POST', '/games/matches/m1/pause'], ['GET', '/games/matches?view=saved&limit=5&game=tic-tac-toe'],
    ['GET', '/games/matches?view=recent&limit=5&cursor=next+page'], ['DELETE', '/games/matches/m1']]);
  assert.deepEqual(calls[1].body, { action: { cell: 4 }, version: 2, action_id: 'act-12345' });
  assert.deepEqual(calls[2].body, { version: 3 });
  assert.ok(calls.every(call => call.account === 'acct'));
});

test('a 409 error carries the latest match so the board can be redrawn', async t => {
  const latest = { id: 'm1', version: 4 };
  t.mock.method(globalThis, 'fetch', async () => new Response(JSON.stringify({ detail: 'Changed', code: 'version_conflict', match: latest }), { status: 409 }));
  await assert.rejects(playMove('acct', 'm1', { action: { cell: 0 }, version: 3, action_id: 'act-12345' }),
    error => error.status === 409 && error.code === 'version_conflict' && error.match.version === 4);
});
