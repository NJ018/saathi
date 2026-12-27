import test from 'node:test';
import assert from 'node:assert/strict';

const store = new Map();
let failWrites = false;
Object.defineProperty(globalThis, 'localStorage', { configurable: true, value: {
  getItem: key => (store.has(key) ? store.get(key) : null),
  setItem: (key, value) => { if (failWrites) throw new Error('QuotaExceededError'); store.set(key, String(value)); },
  removeItem: key => store.delete(key),
  clear: () => store.clear(),
} });

const { addLocalEntries, clearLocalJournal, markUploaded, readJournal, removeLocalEntry, replaceUnreadable, saveLocalEntry } = await import('../src/lib/journal/local.js');
const { DRAFT_LIMIT, clearDrafts, dropDraft, dropDraftsFor, keepDraft, readDrafts } = await import('../src/lib/journal/drafts.js');
const { changedFields, cleanTag, codePoints, dayCounts, editableFields, filterEntries, readableEntry, utf8Bytes, wordCount } = await import('../src/lib/journal/entries.js');
const { backupJson, backupMarkdown, parseBackup, planImport } = await import('../src/lib/journal/backup.js');
const { PROMPT_COUNT, gratitudePrompt, promptAt, promptIndexFor } = await import('../src/lib/journal/prompts.js');
const { cloudEntry, cloudProblem, deviceCopy, deviceOnlyFields, importBatches, mergeJournals, toCloud } = await import('../src/lib/journal/cloud.js');

const KEY = 'saathi_diary:acct';
const stored = () => JSON.parse(store.get(KEY));
const fields = (body, extra = {}) => ({ title: '', body, day: '2026-12-20', mood: '', tags: [], ...extra });

test('editing one entry keeps unknown fields, moods and tags, and records that can’t be shown, exactly as they were', () => {
  store.clear();
  const legacy = { id: 'a', title: 'Old', body: 'kept', day: '2026-12-01', mood: 'calm', tags: ['travel', 'work', 7], updatedAt: 5, source: 'import', pinned: true };
  const broken = { id: 'b', title: 'Bad date', body: 'still mine', day: '2026-02-30', mood: 'good', tags: [] };
  const odd = ['not', 'an', 'entry'];
  store.set(KEY, JSON.stringify([legacy, broken, { id: 'c', title: 'Edit me', body: 'before', day: '2026-12-02', mood: '', tags: [], updatedAt: 9 }, odd, 42]));
  const journal = readJournal('acct');
  assert.equal(journal.status, 'ready');
  assert.deepEqual(journal.entries.map(entry => entry.id), ['a', 'c']);
  assert.equal(journal.unsupported.length, 3, 'records that can’t be shown are counted, not dropped');
  assert.equal(journal.entries[0].mood, 'calm');
  assert.deepEqual(journal.entries[0].tags, ['travel', 'work']);
  assert.ok(saveLocalEntry('acct', { id: 'c', fields: { body: 'after' }, base: 9, now: 100 }).entry);
  const after = stored();
  assert.deepEqual(after[0], legacy, 'an unrelated legacy record is untouched');
  assert.deepEqual(after[1], broken);
  assert.deepEqual(after[3], odd);
  assert.equal(after[4], 42);
  assert.deepEqual(after[2], { id: 'c', title: 'Edit me', body: 'after', day: '2026-12-02', mood: '', tags: [], updatedAt: 100 });
  assert.ok(saveLocalEntry('acct', { id: 'a', fields: { title: 'Old, renamed' }, base: 5, now: 101 }).entry);
  assert.deepEqual(stored()[0], { ...legacy, title: 'Old, renamed', updatedAt: 101 }, 'editing the title keeps the unknown mood, tags and fields');
  assert.ok(removeLocalEntry('acct', 'c', { base: 100 }).entry);
  assert.equal(stored().length, 4);
  assert.deepEqual(stored()[1], broken);
});

test('storage that can’t be read is never treated as an empty journal or written over', () => {
  for (const raw of ['{"broken": tru', '{"entries": []}', '"text"']) {
    store.clear();
    store.set(KEY, raw);
    const journal = readJournal('acct');
    assert.equal(journal.status, raw.startsWith('{"b') ? 'invalid' : 'unsupported');
    assert.equal(journal.raw, raw);
    assert.deepEqual(saveLocalEntry('acct', { id: 'n', fields: fields('new') }), { error: journal.status });
    assert.deepEqual(removeLocalEntry('acct', 'n'), { error: journal.status });
    assert.equal(addLocalEntries('acct', [{ id: 'x' }]).error, journal.status);
    assert.equal(store.get(KEY), raw, 'nothing was written');
  }
  store.clear();
  assert.deepEqual(readJournal('acct'), { status: 'ready', missing: true, entries: [], unsupported: [], records: [] });
  store.set(KEY, '[]');
  assert.equal(readJournal('acct').missing, false);
  const unavailable = { getItem() { throw new Error('SecurityError'); } };
  assert.equal(readJournal('acct', unavailable).status, 'unavailable');
});

test('starting fresh after unreadable storage keeps a copy first, unless the user replaces it knowingly', () => {
  store.clear();
  store.set(KEY, '{oops');
  assert.deepEqual(replaceUnreadable('acct'), { ok: true });
  assert.equal(store.get('saathi_diary_backup:acct'), '{oops');
  assert.equal(store.get(KEY), '[]');
  assert.deepEqual(replaceUnreadable('acct'), { error: 'ready' }, 'a readable journal is never replaced');
  store.clear();
  store.set(KEY, '{oops');
  failWrites = true;
  try { assert.deepEqual(replaceUnreadable('acct'), { error: 'backup' }); } finally { failWrites = false; }
  assert.equal(store.get(KEY), '{oops');
  const noRoom = { getItem: key => store.get(key) ?? null, setItem(key, value) { if (key.includes('backup')) throw new Error('full'); store.set(key, value); } };
  assert.deepEqual(replaceUnreadable('acct', { keepCopy: false }, noRoom), { ok: true });
  assert.equal(store.get(KEY), '[]');
});

test('writing is saved exactly: spaces, blank lines, Hindi, Hinglish, emoji and mixed scripts', () => {
  store.clear();
  const body = '  Pehla din.\n\n\tआज बारिश हुई 🌧️ — and I smiled.  \n\n  नमस्ते, kal milte hain!\r\n ';
  const saved = saveLocalEntry('acct', { id: 'u', fields: fields(body, { title: 'मेरा दिन ✨', tags: ['गृह', 'gratitude'] }), now: 1 }).entry;
  assert.equal(saved.body, body);
  assert.equal(stored()[0].body, body);
  assert.equal(readJournal('acct').entries[0].title, 'मेरा दिन ✨');
  assert.equal(codePoints('नमस्ते 🌧️'), 9);
  assert.equal(utf8Bytes('नमस्ते'), 18, 'Devanagari takes three bytes a character');
  assert.equal(wordCount('Aaj  मौसम अच्छा है 🙂 and\nthat’s nice'), 7);
  assert.equal(wordCount('   \n  '), 0);
});

test('an entry changed in another tab since it was opened is a conflict, not an overwrite', () => {
  store.clear();
  const first = saveLocalEntry('acct', { id: 'e', fields: fields('mine'), now: 10 }).entry;
  assert.equal(first.updatedAt, 10);
  saveLocalEntry('acct', { id: 'e', fields: { body: 'other tab' }, base: 10, now: 10 });
  const conflict = saveLocalEntry('acct', { id: 'e', fields: { body: 'this tab' }, base: 10, now: 12 });
  assert.equal(conflict.conflict.body, 'other tab');
  assert.equal(stored()[0].body, 'other tab');
  assert.equal(removeLocalEntry('acct', 'e', { base: 10 }).conflict.body, 'other tab');
  assert.equal(saveLocalEntry('acct', { id: 'e2', fields: { body: 'x' }, base: 3 }).missing, true, 'an update never becomes a create');
  assert.ok(saveLocalEntry('acct', { id: 'e', fields: { body: 'this tab' }, base: conflict.conflict.updatedAt, now: 13 }).entry, 'saving again from the newest version works');
  saveLocalEntry('acct', { id: 'f', fields: fields('another entry'), now: 14 });
  assert.equal(stored().length, 2, 'different entries from different tabs are both kept');
});

test('a full or refused storage reports a failure and changes nothing', () => {
  store.clear();
  saveLocalEntry('acct', { id: 'k', fields: fields('keep'), now: 1 });
  const before = store.get(KEY);
  failWrites = true;
  try {
    assert.deepEqual(saveLocalEntry('acct', { id: 'k2', fields: fields('new') }), { error: 'storage' });
    assert.deepEqual(removeLocalEntry('acct', 'k'), { error: 'storage' });
    assert.equal(keepDraft('acct', { id: 'd', entryId: 'k', location: 'device', base: 1, savedAt: 1, fields: fields('x') }), 'failed');
  } finally { failWrites = false; }
  assert.equal(store.get(KEY), before);
});

test('drafts stay on this device per account, one per open editor, up to a limit, and are removed on request', () => {
  store.clear();
  const draft = (id, entryId, savedAt) => ({ id, entryId, location: 'device', base: null, savedAt, fields: fields(`draft ${id}`) });
  assert.equal(keepDraft('acct', draft('d1', 'e1', 1)), 'kept');
  assert.equal(keepDraft('acct', draft('d2', 'e1', 2)), 'kept', 'another tab’s draft of the same entry is a second draft');
  assert.equal(keepDraft('acct', { ...draft('d1', 'e1', 3), fields: fields('newer text') }), 'kept');
  assert.deepEqual(readDrafts('acct').map(item => [item.id, item.fields.body]), [['d1', 'newer text'], ['d2', 'draft d2']]);
  assert.deepEqual(readDrafts('other'), []);
  for (let index = 3; index <= DRAFT_LIMIT; index += 1) keepDraft('acct', draft(`d${index}`, `e${index}`, index));
  assert.equal(keepDraft('acct', draft('extra', 'ex', 99)), 'full');
  assert.equal(keepDraft('acct', { ...draft('d3', 'e3', 100) }), 'kept', 'an existing draft can still be updated at the limit');
  dropDraft('acct', 'd2');
  dropDraftsFor('acct', 'e1');
  assert.equal(readDrafts('acct').some(item => item.entryId === 'e1'), false);
  store.set('saathi_diary_drafts:acct', '{bad');
  assert.equal(keepDraft('acct', draft('d9', 'e9', 1)), 'failed', 'unreadable drafts aren’t written over');
  assert.equal(store.get('saathi_diary_drafts:acct'), '{bad');
  clearDrafts('acct');
  assert.equal(store.has('saathi_diary_drafts:acct'), false);
  store.set('saathi_preferences:acct', JSON.stringify({ diaryDrafts: false }));
  assert.equal(keepDraft('acct', draft('d10', 'e10', 1)), 'off', 'no draft is kept once drafts are turned off, in any tab');
  assert.equal(store.has('saathi_diary_drafts:acct'), false);
  failWrites = true;
  store.delete('saathi_preferences:acct');
  try { assert.equal(keepDraft('acct', draft('d11', 'e11', 1)), 'failed', 'a full browser is reported'); } finally { failWrites = false; }
});

test('search and filters match title, writing, tags and mood labels in any script, newest first', () => {
  const entries = [
    readableEntry({ id: '1', title: 'Office', body: 'Long meeting', day: '2026-12-01', mood: 'tense', tags: ['work'], updatedAt: 1 }),
    readableEntry({ id: '2', title: '', body: 'मम्मी के साथ चाय', day: '2026-12-03', mood: 'good', tags: ['family', 'gratitude'], updatedAt: 2 }),
    readableEntry({ id: '3', title: 'Café', body: 'Ghar wapas aaye', day: '2026-12-03', mood: '', tags: ['family', 'Trip ✈️'], updatedAt: 3 }),
  ];
  const ids = filters => filterEntries(entries, filters).map(entry => entry.id);
  assert.deepEqual(ids({}), ['3', '2', '1']);
  assert.deepEqual(ids({ query: 'चाय' }), ['2']);
  assert.deepEqual(ids({ query: 'GHAR' }), ['3']);
  assert.deepEqual(ids({ query: 'cafe\u0301' }), ['3'], 'composed and decomposed accents match');
  assert.deepEqual(ids({ query: 'personal' }), []);
  assert.deepEqual(ids({ query: 'tense' }), ['1'], 'mood labels are searchable');
  assert.deepEqual(ids({ query: 'trip ✈️' }), ['3'], 'custom tags are searchable');
  assert.deepEqual(ids({ tags: ['family', 'gratitude'] }), ['2'], 'several tags narrow together');
  assert.deepEqual(ids({ from: '2026-12-02', to: '2026-12-03' }), ['3', '2']);
  assert.deepEqual(ids({ gratitude: true }), ['2']);
  assert.deepEqual(ids({ location: 'cloud' }), []);
  assert.deepEqual([...dayCounts(entries)], [['2026-12-01', 1], ['2026-12-03', 2]]);
  assert.equal(cleanTag('  personal   GOALS '), 'goals');
  assert.equal(cleanTag('  late   night '), 'late night');
  assert.equal(cleanTag('x'.repeat(25)), '');
  assert.deepEqual(changedFields(editableFields(entries[1]), { ...editableFields(entries[1]), tags: ['gratitude', 'family'] }), {}, 'tag order isn’t a change');
});

test('a backup keeps every field, is checked whole before anything changes, and never duplicates entries', () => {
  store.clear();
  const entry = readableEntry({ id: 'b1', title: 'नया', body: ' exact \n\n text ', day: '2026-12-05', mood: 'great', tags: ['gratitude', 'Late night'], createdAt: 3, updatedAt: 4 });
  const text = backupJson([entry], new Date(Date.UTC(2026, 11, 24)));
  const parsed = parseBackup(text);
  assert.deepEqual(parsed.entries, [{ id: 'b1', title: 'नया', body: ' exact \n\n text ', day: '2026-12-05', mood: 'great', tags: ['gratitude', 'Late night'], createdAt: 3, updatedAt: 4 }]);
  assert.equal(JSON.parse(text).entries[0].gratitude, true);
  assert.match(backupMarkdown([entry]), /## नया\n\n_.*Great · Gratitude, Late night_\n\n exact \n\n text /);
  const broken = JSON.parse(text);
  broken.entries.push({ id: 'b2', body: 'no date' });
  assert.match(parseBackup(JSON.stringify(broken)).error, /Entry 2/);
  assert.match(parseBackup('{"format":"other","entries":[]}').error, /isn't a JoySide AI diary backup/);
  assert.match(parseBackup('not json').error, /valid JSON/);
  assert.match(parseBackup(JSON.stringify({ format: 'saathi-diary', version: 2, entries: [] })).error, /newer version/);
  const twice = JSON.parse(text);
  twice.entries.push(twice.entries[0]);
  assert.match(parseBackup(JSON.stringify(twice)).error, /Entry 2/);
  const extended = JSON.parse(text);
  extended.entries[0].weather = { kind: 'rain' };
  assert.deepEqual(parseBackup(JSON.stringify(extended)).entries[0].weather, { kind: 'rain' });
  assert.equal('storage' in parseBackup(JSON.stringify(extended)).entries[0], false);
  saveLocalEntry('acct', { id: 'b1', fields: { title: 'नया', body: ' exact \n\n text ', day: '2026-12-05', mood: 'great', tags: ['Late night', 'gratitude'] }, now: 1 });
  saveLocalEntry('acct', { id: 'b3', fields: fields('mine'), now: 2 });
  const plan = planImport(readJournal('acct').entries, [parsed.entries[0], { ...parsed.entries[0], id: 'b3' }, { ...parsed.entries[0], id: 'b4' }]);
  assert.deepEqual([plan.add.map(item => item.id), plan.same.map(item => item.id), plan.different.map(item => item.id)], [['b4'], ['b1'], ['b3']]);
  assert.equal(addLocalEntries('acct', [...plan.add, plan.same[0]]).added, 1);
  assert.deepEqual(stored().map(item => item.id), ['b1', 'b3', 'b4']);
  markUploaded('acct', ['b4'], 77);
  assert.equal(stored()[2].uploadedAt, 77);
  assert.equal(readJournal('acct').entries[2].uploadedAt, 77);
  assert.equal(clearLocalJournal('acct'), true);
  assert.equal(readJournal('acct').missing, true);
});

test('prompts come in English, Hinglish and Hindi, by date or on request, without any request', () => {
  assert.equal(PROMPT_COUNT, 30);
  const index = promptIndexFor('2026-12-24');
  assert.equal(promptIndexFor('2026-12-24'), index);
  assert.equal(promptAt(0, 'english'), 'What did you notice today that you usually walk past?');
  assert.match(promptAt(0, 'hindi'), /[\u0900-\u097F]/);
  assert.doesNotMatch(promptAt(0, 'hinglish'), /[\u0900-\u097F]/);
  assert.equal(promptAt(PROMPT_COUNT, 'english'), promptAt(0, 'english'), 'another prompt wraps around');
  assert.equal(promptAt(3, undefined), promptAt(3, 'english'));
  for (const language of ['english', 'hinglish', 'hindi']) assert.ok(gratitudePrompt(language).length > 20);
});

const LIMITS = { body_chars: 50_000 };
const fromServer = (fields = {}) => cloudEntry({ id: 'srv-1', client_id: 'c1', title: 'T', body: 'Cloud words', day: '2024-03-04', mood: '', tags: [],
  version: 2, bytes: 12, created_at: '2024-03-04T10:00:00Z', updated_at: '2024-03-04T11:00:00Z', ...fields });

test('only an entry’s known fields are sent to the cloud, exactly as written, and nothing is shortened to fit', () => {
  const record = { id: 'rainy', title: ' Rain ', body: '  Puddles \n\n', day: '2024-03-02', mood: 'calm', tags: ['nature', 'Late night'],
    createdAt: 4, updatedAt: 5, uploadedAt: null, weather: 'rain', attachments: [1] };
  assert.deepEqual(toCloud(readableEntry(record)), { client_id: 'rainy', title: ' Rain ', body: '  Puddles \n\n', day: '2024-03-02',
    mood: 'calm', tags: ['nature', 'Late night'], created_ms: 4 });
  assert.deepEqual(deviceOnlyFields(record), ['weather', 'attachments']);
  const entry = readableEntry({ id: 'e', title: '', body: 'x', day: '2024-03-02', tags: [] });
  assert.equal(cloudProblem(entry, LIMITS), '');
  assert.match(cloudProblem({ ...entry, body: 'x'.repeat(50_001) }, LIMITS), /longer than 50,000 characters/);
  assert.equal(cloudProblem({ ...entry, body: '🙂'.repeat(50_000) }, LIMITS), '', 'characters are counted, not UTF-16 units');
  assert.match(cloudProblem({ ...entry, body: '  \n ' }, LIMITS), /no writing/);
  assert.match(cloudProblem({ ...entry, id: 'has space' }, LIMITS), /ID/);
  assert.match(cloudProblem({ ...entry, tags: Array.from({ length: 11 }, (_, i) => `t${i}`) }, LIMITS), /tags/);
});

test('import batches keep to the batch size and a byte budget, in order, without splitting an entry', () => {
  const entries = Array.from({ length: 7 }, (_, i) => readableEntry({ id: `e${i}`, body: 'b'.repeat(i === 3 ? 600 : 10), day: '2024-03-01', tags: [] }));
  assert.deepEqual(importBatches(entries, 3).map(batch => batch.map(entry => entry.id)), [['e0', 'e1', 'e2'], ['e3', 'e4', 'e5'], ['e6']]);
  const bySize = importBatches(entries, 25, 700);
  assert.deepEqual(bySize.flat().map(entry => entry.id), entries.map(entry => entry.id));
  assert.ok(bySize.some(batch => batch.length === 1 && batch[0].id === 'e3'));
  assert.deepEqual(importBatches([], 25), []);
});

test('an unchanged device copy of a cloud entry shows once, as the cloud entry; an edited copy shows as its own entry', () => {
  const cloud = [fromServer()];
  assert.equal(cloud[0].location, 'cloud');
  assert.equal(cloud[0].updatedAt, Date.parse('2024-03-04T11:00:00Z'));
  const copy = readableEntry(deviceCopy(cloud[0], 0));
  assert.equal(copy.id, 'c1');
  assert.ok(copy.uploadedAt >= copy.updatedAt);
  const merged = mergeJournals([copy], cloud);
  assert.deepEqual(merged.map(entry => [entry.location, entry.copyKept ?? false]), [['cloud', true]]);
  const edited = { ...copy, updatedAt: copy.uploadedAt + 1, body: 'Changed here' };
  assert.deepEqual(mergeJournals([edited], cloud).map(entry => entry.location), ['device', 'cloud']);
  const neverUploaded = readableEntry({ id: 'c1', body: 'Same ID, never uploaded', day: '2024-03-04', tags: [] });
  assert.deepEqual(mergeJournals([neverUploaded], cloud).map(entry => entry.location), ['device', 'cloud']);
  assert.deepEqual(mergeJournals([], []), []);
});
