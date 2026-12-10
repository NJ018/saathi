import assert from 'node:assert/strict';
import test from 'node:test';
import { EVERYONE, likelyToAnswer, sharedHistory, typingPause } from '../src/lib/games/tableTalk.js';

const cast = [{ key: 'aarav', name: 'Aarav' }, { key: 'kiara', name: 'Kiara' }, { key: 'ananya', name: 'Ananya Didi' }];

test('everyone’s delivered lines are sent in order, saying whose they are', () => {
  const entries = [
    { id: 'r', from: 'companion', companion: 'aarav', text: 'Game on!', reaction: true },
    { id: 'n', from: 'notice', text: 'AI notice' },
    { id: 'u', from: 'you', companion: EVERYONE, text: 'x'.repeat(2500) },
    { id: 'k', from: 'companion', companion: 'kiara', text: 'Bring it.' },
    { id: 'f', from: 'you', companion: 'aarav', text: 'Lost', status: 'failed' },
    { id: 's', from: 'you', companion: 'aarav', text: 'Going', status: 'sending' },
  ];
  assert.deepEqual(sharedHistory(entries), [
    { id: 'r', text: 'Game on!', role: 'assistant', speaker: 'aarav', reaction: true },
    { id: 'u', text: 'x'.repeat(2000), role: 'user', to: EVERYONE },
    { id: 'k', text: 'Bring it.', role: 'assistant', speaker: 'kiara', reaction: false },
  ]);
  const many = Array.from({ length: 90 }, (_, i) => ({ id: `${i}`, from: 'you', companion: 'aarav', text: `m${i}` }));
  assert.deepEqual([sharedHistory(many).length, sharedHistory(many).at(-1).text], [48, 'm89']);
});

test('who is typing is only named when it is clear', () => {
  assert.equal(likelyToAnswer('aarav', 'Nice roll', cast), 'Aarav');
  assert.equal(likelyToAnswer('aarav', 'hi kiara!', cast), 'Someone');
  assert.equal(likelyToAnswer('ananya', 'Ananya, your turn', cast), 'Ananya Didi');
  assert.equal(likelyToAnswer(EVERYONE, 'Hello', cast), 'Someone');
});

test('a second companion takes a moment, but never long', () => {
  assert.ok(typingPause('Ha!') >= 700);
  assert.ok(typingPause('x'.repeat(2000)) <= 2200);
});
