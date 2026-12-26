import test from 'node:test';
import assert from 'node:assert/strict';
import { applyDeletions, chatsKey, contextGeneration, deletionsKey, loadSavedChats, mergeChats, readChats, readDeletions,
  recordDeletion, writeChats } from '../src/lib/chatStore.js';
import { consentForRequest, loadPreferences, sameChoices, withStoredChoices } from '../src/lib/state.js';

function memory(values = {}) {
  const data = new Map(Object.entries(values));
  return {
    writes: 0,
    getItem(key) { return data.has(key) ? data.get(key) : null; },
    setItem(key, value) { this.writes += 1; data.set(key, String(value)); },
    removeItem(key) { data.delete(key); },
  };
}

const account = 'supabase:chat-store';
const other = 'supabase:other-account';
const message = (id, from, createdAt, extra = {}) => ({ id, from, text: `${id} text`, createdAt, ...extra });
const chat = (id, messages, extra = {}) => ({ id, personaKey: 'aarav', updatedAt: 1, messages, ...extra });
const none = { generation: 0, clearedAt: 0, chats: {}, messages: {} };

test('deletion records are read defensively and kept per account', () => {
  const storage = memory({ [deletionsKey(account)]: JSON.stringify({ generation: -2, clearedAt: 'soon', chats: { a: 'x', b: 5 }, messages: [] }) });
  assert.deepEqual(readDeletions(account, storage), { generation: 0, clearedAt: 0, chats: { b: 5 }, messages: {} });
  assert.deepEqual(readDeletions(account, memory({ [deletionsKey(account)]: '{broken' })), none);
  const denied = { getItem() { throw new Error('blocked'); }, setItem() { throw new Error('full'); } };
  assert.deepEqual(readDeletions(account, denied), none);
  assert.equal(recordDeletion(account, { all: true }, denied), null, 'a refused write is reported, so nothing is removed');

  const recorded = recordDeletion(account, { all: true, now: 1_000 }, storage);
  assert.equal(recorded.generation, 1);
  assert.equal(recorded.clearedAt, 1_000);
  assert.equal(recordDeletion(account, { chats: ['c'], messages: ['m'], now: 2_000 }, storage).generation, 1, 'deleting one conversation is not a clear');
  assert.deepEqual(readDeletions(account, storage), { generation: 1, clearedAt: 1_000, chats: { b: 5, c: 2_000 }, messages: { m: 2_000 } });
  assert.deepEqual(readDeletions(other, storage), none, 'another account on this browser keeps its chats');
  assert.equal(chatsKey(account), `saathi_chats:${account}`, 'the stored chats keep their key');
});

test('old deletion markers are dropped after 180 days and capped at 500', () => {
  const storage = memory();
  const day = 86_400_000;
  recordDeletion(account, { chats: ['ancient'], now: 0 }, storage);
  recordDeletion(account, { chats: Array.from({ length: 600 }, (_, index) => `chat-${index}`), now: 181 * day }, storage);
  const { chats } = readDeletions(account, storage);
  assert.equal(Object.keys(chats).length, 500);
  assert.equal(Object.hasOwn(chats, 'ancient'), false);
});

test('a clear removes everything older, keeps a conversation continued afterwards, and keeps its greeting', () => {
  const deletions = { ...none, clearedAt: 100 };
  const greeting = { id: 'welcome', from: 'bot', text: 'Hello' };
  const result = applyDeletions([
    chat('old', [greeting, message('old-me', 'me', 50), message('old-bot', 'bot', 60)]),
    chat('continued', [greeting, message('before', 'me', 90), message('after', 'me', 150), message('reply', 'bot', 160)]),
    chat('late-reply', [greeting, message('asked', 'me', 90), message('answer', 'bot', 200)]),
    chat('new', [greeting, message('fresh', 'me', 300)]),
  ], deletions);
  assert.deepEqual(result.map(item => [item.id, item.messages.map(entry => entry.id)]), [
    ['continued', ['welcome', 'after', 'reply']],
    ['new', ['welcome', 'fresh']],
  ], 'a reply to a message sent before the clear brings nothing back');
  const unchanged = chat('kept', [message('a', 'me', 1)]);
  assert.equal(applyDeletions([unchanged], none)[0], unchanged);
  assert.deepEqual(applyDeletions([chat('gone', [message('a', 'me', 1)]), chat('stays', [message('b', 'me', 1), message('c', 'bot', 2)])],
    { ...none, chats: { gone: 5 }, messages: { c: 5 } }).map(item => [item.id, item.messages.length]), [['stays', 1]]);
});

test('loading marks unfinished turns failed, but reading for a merge leaves them as another tab left them', () => {
  const storage = memory({ [chatsKey(account)]: JSON.stringify([chat('a', [message('m', 'me', 10, { turnId: 't', status: 'sending' })]), { id: 'bad' }]) });
  assert.equal(readChats(account, storage)[0].messages[0].status, 'sending');
  assert.equal(loadSavedChats(account, storage)[0].messages[0].status, 'failed');
  recordDeletion(account, { chats: ['a'] }, storage);
  assert.deepEqual(loadSavedChats(account, storage), []);
});

test('merging keeps both tabs’ messages and conversations, newest copy of each message, in order', () => {
  const stored = [
    chat('shared', [message('1', 'me', 1), message('2', 'bot', 2), message('theirs', 'me', 3), message('their-reply', 'bot', 4)], { updatedAt: 4 }),
    chat('only-theirs', [message('x', 'me', 5)]),
  ];
  const mine = [
    chat('shared', [message('1', 'me', 1, { status: 'failed', changedAt: 9 }), message('2', 'bot', 2), message('mine', 'me', 6)], { updatedAt: 6 }),
    chat('only-mine', [message('y', 'me', 7)]),
  ];
  const merged = mergeChats(stored, mine, none);
  assert.deepEqual(merged.map(item => item.id), ['shared', 'only-mine', 'only-theirs']);
  assert.deepEqual(merged[0].messages.map(item => item.id), ['1', '2', 'theirs', 'their-reply', 'mine']);
  assert.equal(merged[0].messages[0].status, 'failed', 'the copy changed last wins');
  assert.equal(merged[0].updatedAt, 6);
  assert.equal(merged[1], mine[1]);

  const newer = mergeChats([chat('a', [message('m', 'me', 1, { changedAt: 5 })])], [chat('a', [message('m', 'me', 1, { status: 'failed' })])], none);
  assert.equal(newer[0].messages[0].status, undefined, 'a delivered message from another tab replaces an older failure');
  const tie = [chat('a', [message('m', 'me', 1, { status: 'failed' })])];
  assert.equal(mergeChats([chat('a', [message('m', 'me', 1, { status: 'sending' })])], tie, none), tie, 'on a tie this tab keeps its own copy');
  const same = [chat('a', [message('m', 'me', 1)])];
  assert.equal(mergeChats(JSON.parse(JSON.stringify(same)), same, none), same, 'nothing new leaves this tab’s list untouched');
});

test('two tabs writing from stale copies lose nothing, and a deleted conversation never comes back', () => {
  const storage = memory();
  const tab = mine => {
    const merged = mergeChats(readChats(account, storage), mine, readDeletions(account, storage));
    writeChats(account, merged, storage);
    return merged;
  };
  // Both tabs start from the same empty list; each writes without having seen the other's write.
  const first = tab([chat('from-first', [message('f', 'me', 10)])]);
  const second = tab([chat('from-second', [message('s', 'me', 11)])]);
  assert.deepEqual(second.map(item => item.id), ['from-second', 'from-first']);
  assert.deepEqual(tab(first).map(item => item.id), ['from-first', 'from-second']);

  // The first tab deletes a conversation; the second, still holding it, writes again.
  recordDeletion(account, { chats: ['from-first'], now: 20 }, storage);
  writeChats(account, readChats(account, storage).filter(item => item.id !== 'from-first'), storage);
  assert.deepEqual(tab(second).map(item => item.id), ['from-second']);

  // A clear, then a stale tab writing every chat it had.
  recordDeletion(account, { all: true, now: 30 }, storage);
  writeChats(account, [], storage);
  assert.deepEqual(tab(second), []);
  assert.deepEqual(readChats(account, storage), []);
  assert.deepEqual(readChats(other, storage), [], 'nothing was written for another account');
});

test('read state: reading wins for messages both have, a new message stays unread where it arrived', () => {
  const both = [message('1', 'me', 1), message('2', 'bot', 2)];
  assert.equal(mergeChats([chat('a', both, { unread: false })], [chat('a', both, { unread: true })], none)[0].unread, false,
    'read in another tab');
  const mineRead = [chat('a', both, { unread: false })];
  assert.equal(mergeChats([chat('a', both, { unread: true })], mineRead, none), mineRead, 'read here');
  const arrived = mergeChats([chat('a', [...both, message('3', 'bot', 3)], { unread: true })], mineRead, none);
  assert.equal(arrived[0].unread, true, 'a reply another tab received is unread here');
  const received = mergeChats([chat('a', both, { unread: false })], [chat('a', [...both, message('3', 'bot', 3)], { unread: true })], none);
  assert.equal(received[0].unread, true, 'a reply this tab received stays unread');
});

test('chats are written only when they change, and a refused write is reported', () => {
  const storage = memory();
  const list = [chat('a', [message('m', 'me', 1)])];
  assert.equal(writeChats(account, list, storage), true);
  assert.equal(writeChats(account, JSON.parse(JSON.stringify(list)), storage), true);
  assert.equal(storage.writes, 1, 'an identical list is not written again, so other tabs aren’t woken for nothing');
  assert.equal(writeChats(account, list, { getItem() { return null; }, setItem() { throw new Error('full'); } }), false);
});

test('a tab writes only the choices it changed and sends what storage allows', () => {
  const stored = { ...loadPreferences({ getItem: () => null }), remember: false, saveDetails: false, theme: 'dark' };
  const stale = { ...stored, remember: true, saveDetails: true, theme: 'light', speed: '1.15' };
  const next = withStoredChoices(stale, stored, new Set(['speed']));
  assert.deepEqual([next.remember, next.saveDetails, next.theme, next.speed], [false, false, 'dark', '1.15']);
  assert.equal(sameChoices(next, stored), false);
  assert.equal(sameChoices({ ...stored, favourites: ['aarav'] }, { ...stored, favourites: ['aarav'] }), true, 'lists compare by value');
  assert.deepEqual(consentForRequest(stale, stored), { remember: false, saveDetails: false });
  assert.deepEqual(consentForRequest(stale, { ...stored, remember: true, saveDetails: false }), { remember: true, saveDetails: false });
  assert.deepEqual(consentForRequest(stale, stale), { remember: true, saveDetails: true });
});

test('merging keeps the latest generation of a chat’s server context, which only goes up', () => {
  const chat = (generation, messages = [{ id: 'a', from: 'me', text: 'Hi', createdAt: 1 }]) => ({ id: 'c1', personaKey: 'aarav', updatedAt: 1,
    messages, ...(generation ? { contextGeneration: generation } : {}) });
  const none = { generation: 0, clearedAt: 0, chats: {}, messages: {} };
  assert.equal(contextGeneration(chat()), 1, 'a chat saved before generations is on the first');
  assert.equal(contextGeneration(chat(0)), 1);
  assert.equal(contextGeneration({ contextGeneration: 'two' }), 1);
  const mine = [chat(2)];
  assert.equal(mergeChats([chat(1)], mine, none), mine, 'an older copy elsewhere changes nothing');
  const [merged] = mergeChats([chat(3)], [chat()], none);
  assert.equal(merged.contextGeneration, 3, 'another tab started it fresh');
  assert.equal(mergeChats([chat()], [chat()], none)[0].contextGeneration, undefined);
});
