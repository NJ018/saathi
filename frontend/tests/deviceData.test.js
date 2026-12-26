import test from 'node:test';
import assert from 'node:assert/strict';
import { ACCOUNT_KEYS, assertWritable, beginAccount, removeDeviceData, removedKey, removedSinceStart } from '../src/lib/deviceData.js';
import { recordDeletion, writeChats } from '../src/lib/chatStore.js';
import { writeStored } from '../src/lib/state.js';
import { saveLocalEntry } from '../src/lib/journal/local.js';
import { keepDraft } from '../src/lib/journal/drafts.js';
import { createCheckin } from '../src/lib/mood/store.js';
import { createRecord } from '../src/lib/scrapbook/store.js';

function memory(values = {}, { onRemove, fullUntil = 0 } = {}) {
  const data = new Map(Object.entries(values));
  return {
    data, writes: [], removals: 0, cleared: false,
    getItem(key) { return data.has(key) ? data.get(key) : null; },
    setItem(key, value) {
      if (this.removals < fullUntil) throw Object.assign(new Error('full'), { name: 'QuotaExceededError' });
      this.writes.push(key); data.set(key, String(value));
    },
    removeItem(key) { this.removals += 1; onRemove?.(key, this); data.delete(key); },
    clear() { this.cleared = true; data.clear(); },
  };
}

let counter = 0;
const freshAccount = () => `supabase:device-${++counter}`;
const other = 'supabase:someone-else';
const filled = (accountId) => ({
  ...Object.fromEntries(ACCOUNT_KEYS.map(prefix => [`${prefix}:${accountId}`, '"kept"'])),
  ...Object.fromEntries(ACCOUNT_KEYS.map(prefix => [`${prefix}:${other}`, '"theirs"'])),
  saathi_navigation_collapsed: 'true',
});

test('removing an account’s data takes only its keys and leaves a dated marker', () => {
  const account = freshAccount();
  const storage = memory(filled(account));
  const result = removeDeviceData(account, storage, 5_000);
  assert.deepEqual(result, { marked: true, failed: [] });
  assert.equal(storage.cleared, false, 'localStorage.clear() is never used');
  for (const prefix of ACCOUNT_KEYS) {
    assert.equal(storage.getItem(`${prefix}:${account}`), null, prefix);
    assert.equal(storage.getItem(`${prefix}:${other}`), '"theirs"', `${prefix} of another account stays`);
  }
  assert.equal(storage.getItem('saathi_navigation_collapsed'), 'true');
  assert.equal(storage.getItem(removedKey(account)), '5000');
  assert.deepEqual(storage.writes, [removedKey(account)], 'the marker is the only thing written');
});

test('the marker comes first, so a tab writing during the removal is already refused', () => {
  const account = freshAccount();
  beginAccount(account, 1_000);
  let attempted = 0;
  const storage = memory(filled(account), { onRemove: (_key, store) => {
    attempted += 1;
    assert.equal(writeStored(`saathi_preferences:${account}`, { theme: 'dark' }, store), false);
    assert.equal(writeChats(account, [{ id: 'late', messages: [] }], store), false);
  } });
  removeDeviceData(account, storage, 2_000);
  assert.equal(attempted, ACCOUNT_KEYS.length);
  for (const prefix of ACCOUNT_KEYS) assert.equal(storage.getItem(`${prefix}:${account}`), null);
});

test('a marker the browser refused is tried again once the keys have made room', () => {
  const account = freshAccount();
  const storage = memory(filled(account), { fullUntil: 1 });
  assert.deepEqual(removeDeviceData(account, storage, 3_000), { marked: true, failed: [] });
  assert.equal(storage.getItem(removedKey(account)), '3000');
});

test('a removal that fails part-way says which keys stayed', () => {
  const account = freshAccount();
  const storage = memory(filled(account));
  const remove = storage.removeItem.bind(storage);
  storage.removeItem = key => { if (key.startsWith('saathi_moods:')) throw new Error('SecurityError'); remove(key); };
  assert.deepEqual(removeDeviceData(account, storage, 3_000).failed, ['saathi_moods']);
});

test('a tab that began before the removal can’t write any of the account’s data back', () => {
  const account = freshAccount();
  beginAccount(account, 1_000);
  const storage = memory();
  removeDeviceData(account, storage, 2_000);
  assert.equal(removedSinceStart(account, storage), true);
  assert.throws(() => assertWritable(`saathi_relax:${account}`, storage), { name: 'RemovedError' });
  assert.doesNotThrow(() => assertWritable(`saathi_relax:${other}`, storage), 'another account is unaffected');
  assert.doesNotThrow(() => assertWritable('saathi_navigation_collapsed', storage));

  assert.equal(writeStored(`saathi_preferences:${account}`, { theme: 'dark' }, storage), false);
  assert.equal(writeChats(account, [{ id: 'c', messages: [] }], storage), false);
  assert.equal(recordDeletion(account, { chats: ['c'], now: 2_500 }, storage), null);
  assert.equal(saveLocalEntry(account, { id: 'e1', fields: { title: 'T', body: 'Body', day: '2026-12-26', mood: null, tags: [] }, now: 2_500 }, storage).error, 'storage');
  storage.data.set(`saathi_preferences:${account}`, JSON.stringify({ diaryDrafts: true }));
  assert.equal(keepDraft(account, { id: 'd1', title: '', body: 'Draft', savedAt: 2_500 }, storage), 'failed');
  storage.data.delete(`saathi_preferences:${account}`);
  assert.equal(createCheckin(account, { id: 'm1', mood: 'calm', source: 'mood-insights', stamp: { day: '2026-12-26', timeZone: 'UTC', recordedAt: '2026-12-26T10:00:00Z' }, now: 2_500 }, storage).error, 'storage');
  assert.equal(createRecord(account, { id: 'k1', type: 'keepsake', text: 'A kept line', origin: 'manual' }, { now: 2_500 }, storage).error, 'storage');
  assert.deepEqual(storage.writes, [removedKey(account)], 'nothing but the marker was written');
});

test('a tab that signs in after the removal saves as usual', () => {
  const account = freshAccount();
  const storage = memory();
  removeDeviceData(account, storage, 2_000);
  beginAccount(account, 2_001);
  assert.equal(removedSinceStart(account, storage), false);
  assert.equal(writeStored(`saathi_preferences:${account}`, { theme: 'dark' }, storage), true);
  assert.equal(writeChats(account, [], storage), true);
});
