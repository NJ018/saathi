// The product is called JoySide AI, but the identifiers that browsers and saved files already hold keep their
// original `saathi` spelling (docs/REBRANDING.md#preserved-technical-identifiers). Renaming one would hide a
// person's saved chats, moods, diary or scrapbook, end their session hint, or stop an old backup importing.
import test from 'node:test';
import assert from 'node:assert/strict';

const store = new Map();
Object.defineProperty(globalThis, 'localStorage', { configurable: true, value: {
  getItem: key => (store.has(key) ? store.get(key) : null),
  setItem: (key, value) => store.set(key, String(value)),
  removeItem: key => store.delete(key),
  clear: () => store.clear(),
  key: index => [...store.keys()][index] ?? null,
  get length() { return store.size; },
} });

const { ACCOUNT_KEYS, removedKey } = await import('../src/lib/deviceData.js');
const { chatsKey } = await import('../src/lib/chatStore.js');
const { preferencesKeyFor } = await import('../src/lib/state.js');
const { STATUS_KEY } = await import('../src/lib/accountDeletion.js');
const journal = await import('../src/lib/journal/backup.js');
const { channelName } = await import('../src/lib/journal/useCloudJournal.js');
const mood = await import('../src/lib/mood/store.js');
const { moodChannelName } = await import('../src/lib/mood/useCloudMoods.js');
const scrapbook = await import('../src/lib/scrapbook/store.js');
const scrapbookBackup = await import('../src/lib/scrapbook/backup.js');
const { DEVICE_FORMAT, ACCOUNT_FORMAT, exportFilename } = await import('../src/lib/accountExport.js');
const { SESSION_CHANGED } = await import('../src/api/client.js');

test('browser storage keys keep their original names', () => {
  assert.deepEqual(ACCOUNT_KEYS, ['saathi_preferences', 'saathi_chats', 'saathi_chats_deleted', 'saathi_diary',
    'saathi_diary_drafts', 'saathi_diary_backup', 'saathi_moods', 'saathi_moods_backup', 'saathi_daily_mood',
    'saathi_moods_legacy', 'saathi_scrapbook', 'saathi_scrapbook_backup', 'saathi_relax', 'saathi_name']);
  assert.equal(chatsKey('a'), 'saathi_chats:a');
  assert.equal(preferencesKeyFor('a'), 'saathi_preferences:a');
  assert.equal(removedKey('a'), 'saathi_account_removed:a');
  assert.equal(STATUS_KEY, 'saathi_deletion_status');
  assert.equal(mood.moodsKey('a'), 'saathi_moods:a');
  assert.equal(scrapbook.scrapbookKey('a'), 'saathi_scrapbook:a');
});

test('cross-tab channels and the session event keep their names, so tabs on either version still hear each other', () => {
  assert.equal(channelName('a'), 'saathi-diary:a');
  assert.equal(moodChannelName('a'), 'saathi-moods:a');
  assert.equal(SESSION_CHANGED, 'saathi-session-changed');
});

test('backup and export formats keep their identifiers, and a backup made under the old name still imports', () => {
  assert.equal(journal.BACKUP_FORMAT, 'saathi-diary');
  assert.equal(mood.FORMAT, 'saathi-moods');
  assert.equal(scrapbook.FORMAT, 'saathi-scrapbook');
  assert.equal(DEVICE_FORMAT, 'saathi-device-export');
  assert.equal(ACCOUNT_FORMAT, 'saathi-account-export');
  // A file exactly as the app wrote it before the rename: the format field is what's checked, never the name.
  const entry = { id: 'e1', title: 'Before the new name', body: 'Kept exactly.', day: '2026-12-01', mood: 'great', tags: [],
    createdAt: 1, updatedAt: 2 };
  const old = JSON.stringify({ format: 'saathi-diary', version: 1, exportedAt: '2026-12-01T10:00:00.000Z', entries: [entry] });
  const parsed = journal.parseBackup(old);
  assert.equal(parsed.error, undefined);
  assert.equal(parsed.entries[0].body, 'Kept exactly.');
  const oldScrapbook = JSON.stringify({ format: 'saathi-scrapbook', version: 1, exportedAt: '2026-12-01T10:00:00.000Z', records: [] });
  assert.equal(scrapbookBackup.parseBackup(oldScrapbook).error, undefined);
});

test('new download names use the new brand', () => {
  assert.equal(exportFilename('device', new Date(2026, 11, 27)), 'joyside-ai-device-export-2026-12-27.json');
});
