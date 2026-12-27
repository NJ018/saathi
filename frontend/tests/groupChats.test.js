import test from 'node:test';
import assert from 'node:assert/strict';
import { GROUP_PACE, failureText, joinNames, matchesSearch, membersOf, membersProblem, mentionAtCaret, mergeMessages, newTurnId,
  previewText, replyDelay, sendErrorText, typingText } from '../src/lib/groups.js';

const roster = new Map([
  ['maa', { key: 'maa', name: 'Maa', role: 'Mother' }],
  ['arjun', { key: 'arjun', name: 'Arjun Bhaiya', role: 'Elder brother' }],
  ['kiara', { key: 'kiara', name: 'Kiara', role: 'Partner', adultsOnly: true }],
  ['aditya', { key: 'aditya', name: 'Aditya', role: 'Partner', adultsOnly: true }],
]);
const group = (fields = {}) => ({ name: 'Family Room', description: 'A little catch-up.', last_message: null,
  members: [{ companion: 'maa', available: true, sees_from_seq: 0 }, { companion: 'arjun', available: true, sees_from_seq: 4 }], ...fields });

test('turn IDs fit the server’s pattern and differ each time', () => {
  const first = newTurnId();
  assert.match(first, /^[A-Za-z0-9_-]{8,64}$/);
  assert.notEqual(first, newTurnId());
});

test('a mention is found only where the caret is typing one', () => {
  assert.deepEqual(mentionAtCaret('Hi @ar', 6), { start: 3, end: 6, query: 'ar' });
  assert.deepEqual(mentionAtCaret('@', 1), { start: 0, end: 1, query: '' });
  assert.deepEqual(mentionAtCaret('(@Ma) later', 4), { start: 1, end: 4, query: 'ma' });
  assert.deepEqual(mentionAtCaret('Hi @Arjun now', 6), { start: 3, end: 9, query: 'ar' }, 'the rest of the word is replaced');
  assert.equal(mentionAtCaret('mail me@home.com', 16), null, 'an email address is not a mention');
  assert.equal(mentionAtCaret('Hi @Arjun now', 13), null);
});

test('members keep their names, and a companion the account can’t use stays listed as unavailable', () => {
  const list = membersOf(group({ members: [{ companion: 'maa', available: true, sees_from_seq: 0 },
    { companion: 'kiara', available: false, sees_from_seq: 3 }, { companion: 'gone', available: false, sees_from_seq: 0 }] }), roster);
  assert.deepEqual(list.map(member => [member.key, member.name, member.available, member.seesFrom]),
    [['maa', 'Maa', true, 0], ['kiara', 'Kiara', false, 3], ['gone', 'Companion', false, 0]]);
});

test('a room’s preview line says who spoke last, and never repeats a safety message', () => {
  assert.equal(previewText(group(), roster), 'A little catch-up.');
  assert.equal(previewText(group({ description: '' }), roster), '2 companions');
  assert.equal(previewText(group({ last_message: { sender: 'companion', companion: 'arjun', text: 'Proud of you' } }), roster), 'Arjun: Proud of you');
  assert.equal(previewText(group({ last_message: { sender: 'user', text: 'Hello' } }), roster), 'You: Hello');
  assert.equal(previewText(group({ last_message: { sender: 'safety', text: 'Please call a helpline' } }), roster), 'JoySide AI shared support resources');
});

test('search matches every word against the name, description and members', () => {
  assert.equal(matchesSearch(group(), '', roster), true);
  assert.equal(matchesSearch(group(), 'family arjun', roster), true);
  assert.equal(matchesSearch(group(), 'CATCH-UP', roster), true);
  assert.equal(matchesSearch(group(), 'family kiara', roster), false);
});

test('the server’s copy of a sent message replaces the local one, and messages stay in order', () => {
  const local = { id: 'local-turn-1', local: true, sender: 'user', turn_id: 'turn-1', text: 'Hi', status: 'sending' };
  const earlier = { id: 'm1', seq: 1, sender: 'companion', companion: 'maa', text: 'Hello' };
  const mine = { id: 'm2', seq: 2, sender: 'user', turn_id: 'turn-1', text: 'Hi', status: 'answered' };
  const reply = { id: 'm3', seq: 3, sender: 'companion', companion: 'arjun', text: 'Hey' };
  const merged = mergeMessages([earlier, local], [reply, mine]);
  assert.deepEqual(merged.map(message => message.id), ['m1', 'm2', 'm3']);
  assert.deepEqual(mergeMessages(merged, [{ ...reply, text: 'Hey there' }]).map(message => message.text), ['Hello', 'Hi', 'Hey there']);
  const other = { ...local, id: 'local-turn-2', turn_id: 'turn-2' };
  assert.deepEqual(mergeMessages([earlier, other], [mine]).map(message => message.id), ['m1', 'm2', 'local-turn-2'],
    'a message still sending stays at the end');
});

test('replies are paced from their own numbers within the gap, the same way every time', () => {
  const [low, high] = GROUP_PACE.gap;
  const delays = [1, 2, 3, 4, 5, 6].map(replyDelay);
  for (const delay of delays) assert.ok(delay >= low && delay <= high, `${delay} is within the gap`);
  assert.deepEqual(delays, [1, 2, 3, 4, 5, 6].map(replyDelay));
  assert.ok(new Set(delays).size > 3, 'pauses differ from reply to reply');
});

test('typing, failures and refusals are told in plain words', () => {
  assert.equal(typingText(null, roster), 'Companions are replying…');
  assert.equal(typingText({ sender: 'companion', companion: 'arjun' }, roster), 'Arjun is typing…');
  assert.equal(typingText({ sender: 'safety' }, roster), '');
  assert.equal(failureText('no_reply'), 'The companions couldn’t answer this one.');
  assert.equal(failureText('interrupted'), 'This message wasn’t answered.');
  assert.equal(failureText('something_new'), 'This message wasn’t sent.');
  // The server's provider cap and Groq's spend limit (G6, G7): plain words, never the provider's.
  assert.equal(failureText('busy'), 'Companions are busy right now. Try again in a moment.');
  assert.equal(failureText('ai_paused'), 'Companion replies are paused for now. Try again later.');
  assert.equal(sendErrorText({ code: 'turn_in_progress' }), 'The companions are still answering your last message.');
  assert.equal(sendErrorText({ code: 'not_enough_companions', message: 'Add a companion.' }), 'Add a companion.');
  assert.equal(sendErrorText({ code: 'reply_failed' }), '');
  assert.equal(joinNames(['Maa', 'Papa', 'Arjun']), 'Maa, Papa and Arjun');
  assert.equal(joinNames(['Maa']), 'Maa');
});

test('a member list needs two to six companions and at most one Partner', () => {
  assert.equal(membersProblem(['maa'], roster), 'Choose at least 2 companions.');
  assert.equal(membersProblem(['maa', 'arjun'], roster), '');
  assert.equal(membersProblem(['maa', 'kiara'], roster), '');
  assert.equal(membersProblem(['maa', 'kiara', 'aditya'], roster), 'A group can include one Partner companion.');
  assert.equal(membersProblem(['a', 'b', 'c', 'd', 'e', 'f', 'g'], roster), 'A group can have up to 6 companions.');
});
