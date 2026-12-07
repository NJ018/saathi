import test from 'node:test';
import assert from 'node:assert/strict';
import { loadChats, loadPreferences, conversationTitle, filterChats, formatDuration, readStored, writeStored } from '../src/lib/state.js';

function storage(values = {}) { return { getItem: key => values[key] ?? null, setItem: (key, value) => { values[key] = value; } }; }
test('corrupted or unavailable storage does not prevent startup', () => {
  assert.deepEqual(loadChats(storage({ saathi_chats: '{bad json' })), []);
  assert.deepEqual(loadChats(storage({ saathi_chats: null })), []);
  const denied = { getItem() { throw new Error('blocked'); }, setItem() { throw new Error('full'); } };
  assert.equal(readStored('name', 'fallback', denied), 'fallback');
  assert.equal(writeStored('name', 'value', denied), false);
});
test('preferences validate stored values and preserve explicit opt-outs', () => {
  assert.deepEqual(loadPreferences(storage({ saathi_preferences: JSON.stringify({ voiceReplies: false, remember: false, saveDetails: false, speed: '1.15' }) })), { voiceReplies: false, remember: false, saveDetails: false, speed: '1.15' });
  assert.deepEqual(loadPreferences(storage({ saathi_preferences: JSON.stringify({ voiceReplies: 'no', speed: '9' }) })), { voiceReplies: true, remember: true, saveDetails: false, speed: '1' });
});
test('invalid conversation records are discarded', () => {
  const records = [{ id: 'valid', personaKey: 'friend', messages: [{ from: 'me', text: 'Hello' }, null, { from: 'other', text: 'invalid' }] }, { id: 'bad', personaKey: 'unknown', messages: [] }];
  const loaded = loadChats(storage({ saathi_chats: JSON.stringify(records) }));
  assert.equal(loaded.length, 1);
  assert.deepEqual(loaded[0].messages, [{ from: 'me', text: 'Hello' }]);
});
test('history searches real conversations and sorts newest first', () => {
  const chats = [{ id: 'older', personaKey: 'friend', updatedAt: 1, messages: [{ from: 'me', text: 'Family worries' }] }, { id: 'newer', personaKey: 'parent', updatedAt: 2, messages: [{ from: 'me', text: 'A long day' }] }, { id: 'empty', personaKey: 'friend', updatedAt: 3, messages: [{ from: 'bot', text: 'Welcome' }] }];
  assert.deepEqual(filterChats(chats, '').map(chat => chat.id), ['newer', 'older']);
  assert.deepEqual(filterChats(chats, 'FRIEND').map(chat => chat.id), ['older']);
  assert.deepEqual(filterChats(chats, 'family').map(chat => chat.id), ['older']);
  assert.equal(conversationTitle(chats[0].messages), 'Family worries');
});
test('recording and playback timers handle unknown durations', () => {
  assert.equal(formatDuration(64.8), '01:04');
  for (const invalid of [Infinity, NaN, -3, 0]) assert.equal(formatDuration(invalid), '00:00');
});
