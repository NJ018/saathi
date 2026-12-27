import test from 'node:test';
import assert from 'node:assert/strict';

const { createRecord, readBackupCopy, readScrapbook, removeBackupCopy, removeRecord, removeRecords, replaceUnreadable, restoreRecords,
  RECORD_LIMIT, scrapbookBackupKey, scrapbookKey, updateRecord, verifyWrites } = await import('../src/lib/scrapbook/store.js');
const { daysLeftLabel, daysUntil, findMoment, goalAchievementId, label, sameZone, scrapbookMarkdown, sections } = await import('../src/lib/scrapbook/records.js');
const { backupJson, parseBackup, planRestore } = await import('../src/lib/scrapbook/backup.js');

// A fake localStorage. `onRead` runs once, right after a read of `key`, to stand in for another tab writing
// between this tab's read and its write. `refuse` lists keys whose writes fail, and `failWith` names the error.
function fakeStorage() {
  const data = new Map();
  const storage = {
    data, failReads: false, refuse: new Set(), failWith: 'QuotaExceededError', onRead: null,
    getItem(key) {
      if (storage.failReads) throw new Error('SecurityError');
      const value = data.has(key) ? data.get(key) : null;
      const hook = storage.onRead;
      if (hook && hook.key === key) { storage.onRead = null; hook.run(); }
      return value;
    },
    setItem(key, value) {
      if (storage.refuse.has(key) || storage.refuse.has('*')) throw Object.assign(new Error(storage.failWith), { name: storage.failWith });
      data.set(key, String(value));
    },
    removeItem(key) { data.delete(key); },
  };
  return storage;
}

const A = 'acct';
const KEY = scrapbookKey(A);
const stored = storage => JSON.parse(storage.data.get(KEY));
const EVENT = { type: 'event', title: 'Pottery class', date: '2027-01-16', category: 'milestone', status: 'upcoming' };
const GOAL = { type: 'goal', title: 'Run 5 km', status: 'in_progress' };
const MOMENT = { type: 'moment', companion: 'aarav', author: 'companion', text: 'Chai first, then the plan.', source: { threadId: 't1', messageId: 'm1' } };
const add = (storage, fields, id = crypto.randomUUID(), now = 1) => createRecord(A, { id, ...fields }, { now }, storage);

test('a new record is stored with every field, its words exactly as typed, under the account’s own key', () => {
  const storage = fakeStorage();
  const result = add(storage, { ...EVENT, title: '  Pottery class  ', description: 'Bring an apron\n', time: '' }, 'e1', 5);
  assert.equal(result.error, undefined);
  assert.equal(KEY, 'saathi_scrapbook:acct');
  assert.equal(scrapbookBackupKey(A), 'saathi_scrapbook_backup:acct');
  const value = stored(storage);
  assert.deepEqual(Object.keys(value).sort(), ['format', 'records', 'removed', 'storeId', 'version']);
  assert.deepEqual([value.format, value.version], ['saathi-scrapbook', 1]);
  assert.deepEqual(value.records, [{ id: 'e1', type: 'event', title: 'Pottery class', description: 'Bring an apron\n', date: '2027-01-16',
    time: null, timeZone: null, category: 'milestone', companion: null, status: 'upcoming', createdAt: 5, updatedAt: 5, version: 1 }]);
  assert.equal(readScrapbook('someone-else', storage).missing, true, 'another account on this browser sees nothing');
  const keepsake = add(storage, { type: 'keepsake', text: '  मेरी पहली कविता  ', origin: 'manual' }, 'k1');
  assert.equal(keepsake.record.text, '  मेरी पहली कविता  ', 'body text is never trimmed or changed');
});

test('unknown fields, top-level keys and record types are kept through every change', () => {
  const storage = fakeStorage();
  const sticker = { id: 'x', type: 'sticker', shape: 'star', createdAt: 1, updatedAt: 1, version: 1 };
  storage.setItem(KEY, JSON.stringify({ format: 'saathi-scrapbook', version: 1, storeId: 's1', future: { kept: true }, removed: [], records: [
    sticker, { id: 'g1', ...GOAL, description: '', targetDate: null, completedAt: null, colour: 'teal', createdAt: 1, updatedAt: 1, version: 1 },
    { id: 'e1', ...EVENT, category: 'concert', status: 'rescheduled', createdAt: 1, updatedAt: 1, version: 1 },
  ] }));
  const read = readScrapbook(A, storage);
  assert.deepEqual(read.records.map(record => record.id), ['g1', 'e1'], 'values a newer version added are still shown');
  assert.deepEqual(read.unsupported, [sticker]);
  assert.equal(updateRecord(A, 'g1', { title: 'Run 10 km' }, { base: 1, now: 9 }, storage).record.title, 'Run 10 km');
  assert.equal(updateRecord(A, 'e1', { description: 'Front row' }, { base: 1, now: 9 }, storage).record.category, 'concert');
  assert.equal(updateRecord(A, 'e1', { category: 'gig' }, { base: 2, now: 9 }, storage).error, 'category', 'a new unknown value can’t be chosen');
  add(storage, GOAL, 'g2');
  removeRecord(A, 'g2', { base: 1, now: 10 }, storage);
  const value = stored(storage);
  assert.deepEqual(value.future, { kept: true });
  assert.equal(value.storeId, 's1');
  assert.deepEqual(value.records[0], sticker);
  assert.deepEqual([value.records[1].colour, value.records[1].version, value.records[2].status], ['teal', 2, 'rescheduled']);
});

test('missing, empty, unreadable, newer and unavailable storage are told apart, and nothing unreadable is written over', () => {
  const storage = fakeStorage();
  assert.deepEqual([readScrapbook(A, storage).status, readScrapbook(A, storage).missing], ['ready', true]);
  add(storage, GOAL, 'g1');
  removeRecord(A, 'g1', { base: 1 }, storage);
  assert.deepEqual([readScrapbook(A, storage).status, readScrapbook(A, storage).missing, readScrapbook(A, storage).records], ['ready', false, []]);

  storage.setItem(KEY, '{"broken"');
  assert.equal(readScrapbook(A, storage).status, 'invalid');
  assert.equal(add(storage, GOAL).error, 'invalid');
  assert.equal(storage.data.get(KEY), '{"broken"');
  storage.setItem(KEY, JSON.stringify({ format: 'saathi-scrapbook', version: 2, records: [] }));
  assert.deepEqual([readScrapbook(A, storage).status, readScrapbook(A, storage).newer], ['unsupported', true]);
  storage.setItem(KEY, JSON.stringify({ format: 'something-else', records: [] }));
  assert.deepEqual([readScrapbook(A, storage).status, readScrapbook(A, storage).newer], ['unsupported', false]);
  storage.failReads = true;
  assert.equal(readScrapbook(A, storage).status, 'unavailable');
  storage.failReads = false;

  storage.setItem(KEY, '{"broken"');
  storage.refuse.add(scrapbookBackupKey(A));
  assert.equal(replaceUnreadable(A, { keepCopy: true }, storage).error, 'backup');
  assert.equal(storage.data.get(KEY), '{"broken"', 'with no room for a copy, nothing changes');
  storage.refuse.clear();
  assert.deepEqual(replaceUnreadable(A, { keepCopy: true }, storage), { ok: true });
  assert.equal(readBackupCopy(A, storage), '{"broken"');
  assert.deepEqual(readScrapbook(A, storage).records, []);
  assert.equal(removeBackupCopy(A, storage), true);
  assert.equal(readBackupCopy(A, storage), null);
});

test('a full or blocked storage saves nothing and says which', () => {
  const storage = fakeStorage();
  storage.refuse.add('*');
  assert.equal(add(storage, GOAL).error, 'full');
  storage.failWith = 'SecurityError';
  assert.equal(add(storage, GOAL).error, 'storage');
  assert.equal(storage.data.has(KEY), false);
  storage.refuse.clear();
  storage.setItem(KEY, JSON.stringify({ format: 'saathi-scrapbook', version: 1, storeId: 's', removed: [],
    records: Array.from({ length: RECORD_LIMIT }, (_, index) => ({ id: `n${index}`, type: 'keepsake', text: 'x', origin: 'manual', createdAt: 1, updatedAt: 1, version: 1 })) }));
  assert.equal(add(storage, GOAL).error, 'limit', 'a full scrapbook is reported, never trimmed');
  assert.equal(stored(storage).records.length, RECORD_LIMIT);
});

test('saving the same record again is not a second record, and a deleted ID is never reused', () => {
  const storage = fakeStorage();
  add(storage, GOAL, 'g1');
  assert.equal(add(storage, GOAL, 'g1', 7).unchanged, true);
  assert.equal(add(storage, { ...GOAL, title: 'Something else' }, 'g1').error, 'exists');
  removeRecord(A, 'g1', { base: 1 }, storage);
  assert.equal(add(storage, GOAL, 'g1').error, 'deleted');
  assert.equal(stored(storage).records.length, 0);
});

test('an edit from an older version is a conflict, and an edit that changes nothing writes nothing', () => {
  const storage = fakeStorage();
  add(storage, GOAL, 'g1');
  assert.equal(updateRecord(A, 'g1', { status: 'paused' }, { base: 1, now: 5 }, storage).record.version, 2);
  const stale = updateRecord(A, 'g1', { status: 'completed' }, { base: 1, now: 6 }, storage);
  assert.deepEqual([stale.error, stale.current.version, stale.current.status], ['conflict', 2, 'paused']);
  const before = storage.data.get(KEY);
  assert.equal(updateRecord(A, 'g1', { status: 'paused', title: ' Run 5 km ' }, { base: 2 }, storage).unchanged, true);
  assert.equal(storage.data.get(KEY), before);
  assert.equal(removeRecord(A, 'g1', { base: 1 }, storage).error, 'conflict');
  assert.equal(updateRecord(A, 'g1', { id: 'other', type: 'event', title: 'Run 6 km' }, { base: 2 }, storage).record.id, 'g1',
    'an ID or type can’t be changed');
});

test('limits count characters as people see them, and text over a limit is refused, never cut', () => {
  const storage = fakeStorage();
  assert.equal(add(storage, { ...GOAL, title: '🌸'.repeat(120) }).error, undefined);
  assert.equal(add(storage, { ...GOAL, title: '🌸'.repeat(121) }).error, 'title-too-long');
  assert.equal(add(storage, { ...GOAL, title: '   ' }).error, 'title');
  assert.equal(add(storage, { ...MOMENT, text: 'क'.repeat(2_000), source: null }).error, undefined);
  assert.equal(add(storage, { ...MOMENT, text: 'क'.repeat(2_001), source: null }).error, 'text-too-long');
  assert.equal(add(storage, { ...MOMENT, text: 'x', source: null, tags: ['a', 'b', 'c', 'd', 'e', 'f'] }).error, 'tags');
  assert.equal(add(storage, { ...MOMENT, text: 'x', source: null, tags: ['y'.repeat(33)] }).error, 'tag-too-long');
  assert.deepEqual(add(storage, { ...MOMENT, text: 'y', source: null, tags: [' tea ', 'tea', ''] }).record.tags, ['tea']);
  assert.equal(add(storage, { ...MOMENT, text: 'z', source: null, caption: 'c'.repeat(281) }).error, 'caption-too-long');
  assert.equal(add(storage, { ...EVENT, date: '2027-02-30' }).error, 'date');
  assert.equal(add(storage, { ...EVENT, time: '25:00' }).error, 'time');
  assert.equal(add(storage, { ...EVENT, time: '09:30', timeZone: 'Not/A_Zone' }).error, 'time-zone');
  assert.equal(add(storage, { ...EVENT, category: 'concert' }).error, 'category');
  assert.deepEqual(['timeZone', 'time'].map(key => add(storage, { ...EVENT, timeZone: 'Asia/Kolkata' }).record[key]), [null, null],
    'a date-only event never gets a time zone or a made-up time');
  assert.equal(add(storage, { ...EVENT, time: '09:30', timeZone: 'Asia/Kolkata' }).record.timeZone, 'Asia/Kolkata');
  assert.equal(add(storage, { type: 'keepsake', text: 'x', origin: 'somewhere' }).error, 'origin');
});

test('keeping the same message, or the same piece of it, again opens the moment already kept', () => {
  const storage = fakeStorage();
  add(storage, MOMENT, 'm1');
  const again = add(storage, MOMENT, 'm2');
  assert.deepEqual([again.error, again.current.id], ['duplicate', 'm1']);
  assert.equal(add(storage, { ...MOMENT, text: 'Chai first' }, 'm3').error, undefined, 'another piece of it is another moment');
  const all = readScrapbook(A, storage).records;
  assert.equal(findMoment(all, { source: MOMENT.source, text: MOMENT.text }).id, 'm1');
  assert.equal(findMoment(all, { source: null, text: MOMENT.text }), null);
});

test('a goal’s achievement has an ID made from the goal, so recording it twice adds one', () => {
  const storage = fakeStorage();
  const id = goalAchievementId('g1');
  assert.equal(id, 'goal:g1');
  const fields = { type: 'achievement', title: 'Ran 5 km', date: '2026-12-25', goalId: 'g1' };
  add(storage, fields, id);
  assert.equal(add(storage, fields, id).unchanged, true);
  assert.equal(stored(storage).records.length, 1);
});

test('days left count calendar days, so leap years and clock changes never move them', () => {
  assert.equal(daysUntil('2028-03-01', '2028-02-28'), 2);
  assert.equal(daysUntil('2027-03-01', '2027-02-28'), 1);
  assert.equal(daysUntil('2026-11-02', '2026-10-31'), 2, 'across the end of daylight saving in many zones');
  assert.equal(daysUntil('2027-03-29', '2027-03-27'), 2, 'and its start');
  assert.equal(daysUntil('2026-12-24', '2026-12-25'), -1);
  assert.equal(daysUntil('not a day', '2026-12-25'), null);
  assert.deepEqual([0, 1, 5, -1].map(daysLeftLabel), ['Today', 'Tomorrow', 'In 5 days', 'Date passed']);
});

test('sections order events, goals and achievements, and a past event is never marked done for the user', () => {
  const record = (id, fields) => ({ id, createdAt: 1, updatedAt: 1, version: 1, ...fields });
  const today = '2026-12-25';
  const list = [
    record('later', { ...EVENT, date: '2027-02-01' }), record('soon', { ...EVENT, date: '2026-12-25', time: '18:00' }),
    record('sooner', { ...EVENT, date: '2026-12-25', time: null }), record('passed', { ...EVENT, date: '2026-12-01' }),
    record('done', { ...EVENT, date: '2026-12-02', status: 'done' }),
    record('g-done', { ...GOAL, status: 'completed' }), record('g-now', GOAL), record('g-new', { ...GOAL, status: 'not_started' }),
    record('a-old', { type: 'achievement', title: 'A', date: '2026-01-01' }), record('a-new', { type: 'achievement', title: 'B', date: '2026-12-01' }),
  ];
  const result = sections(list, today);
  assert.deepEqual(result.events.coming.map(item => item.id), ['sooner', 'soon', 'later']);
  assert.deepEqual(result.events.passed.map(item => [item.id, item.status]), [['passed', 'upcoming']]);
  assert.deepEqual(result.events.settled.map(item => item.id), ['done']);
  assert.deepEqual(result.goals.map(item => item.id), ['g-now', 'g-new', 'g-done']);
  assert.deepEqual(result.achievements.map(item => item.id), ['a-new', 'a-old']);
});

test('labels follow the language, and a value this version doesn’t know is shown as stored', () => {
  assert.deepEqual([label('interview', 'hindi'), label('in_progress', 'hinglish'), label('upcoming', 'english'), label('moments', 'hindi')],
    ['इंटरव्यू', 'Chal raha hai', 'Upcoming', 'पल']);
  assert.equal(label('concert', 'hindi'), 'concert');
});

test('a backup keeps every stored record exactly, and a restore is planned and confirmed before anything changes', () => {
  const storage = fakeStorage();
  add(storage, GOAL, 'a');
  add(storage, { ...EVENT, title: 'Before' }, 'b');
  add(storage, { type: 'keepsake', text: 'gone', origin: 'manual' }, 'deleted');
  removeRecord(A, 'deleted', { base: 1 }, storage);
  const value = { ...stored(storage), records: [...stored(storage).records, { id: 'x', type: 'sticker', createdAt: 1, updatedAt: 1, version: 1 }] };
  const file = JSON.parse(backupJson(value, new Date('2026-12-25T10:00:00Z')));
  assert.deepEqual([file.format, file.version, file.exportedAt], ['saathi-scrapbook', 1, '2026-12-25T10:00:00.000Z']);
  assert.deepEqual(file.records, value.records);

  assert.match(parseBackup('nope').error, /isn’t valid JSON/);
  assert.match(parseBackup(JSON.stringify({ format: 'saathi-diary', entries: [] })).error, /isn’t a JoySide AI scrapbook backup/);
  assert.match(parseBackup(JSON.stringify({ format: 'saathi-scrapbook', version: 2, records: [] })).error, /newer version/);
  assert.match(parseBackup(JSON.stringify({ format: 'saathi-scrapbook', version: 1, records: [{ id: 'g', type: 'goal', createdAt: 1, updatedAt: 1, version: 1 }] })).error,
    /Item 1 .* nothing was restored/);
  assert.match(parseBackup(JSON.stringify({ ...file, records: [file.records[0], file.records[0]] })).error, /Item 2/);

  const incoming = [
    file.records[0], { ...file.records[1], title: 'From the backup' }, { id: 'c', type: 'keepsake', text: 'new', origin: 'manual', createdAt: 2, updatedAt: 2, version: 1 },
    { ...file.records[0], id: 'copy-of-a' }, { id: 'deleted', type: 'keepsake', text: 'gone', origin: 'manual', createdAt: 1, updatedAt: 1, version: 1 },
    file.records[2],
  ];
  const plan = planRestore(stored(storage).records, parseBackup(JSON.stringify({ ...file, records: incoming })).records);
  assert.deepEqual(plan.add.map(item => item.record.id), ['c', 'deleted', 'x']);
  assert.deepEqual(plan.same.map(item => item.record.id), ['a']);
  assert.deepEqual(plan.different.map(item => [item.record.id, item.current.title]), [['b', 'Before']]);
  assert.deepEqual(plan.duplicates.map(item => item.record.id), ['copy-of-a']);
  assert.equal(stored(storage).records.length, 2, 'planning changes nothing');

  const restored = restoreRecords(A, { add: plan.add.map(item => item.record), replace: [] }, { now: 50 }, storage);
  assert.deepEqual([restored.added, restored.replaced], [3, 0]);
  const ids = stored(storage).records.map(record => record.id);
  assert.ok(ids.includes('c') && ids.includes('x') && !ids.includes('deleted'), 'a record deleted here comes back under a new ID');
  assert.equal(stored(storage).records.find(record => record.text === 'gone').origin, 'manual');
  assert.equal(stored(storage).records.find(record => record.id === 'b').title, 'Before', 'nothing is replaced unless chosen');
  restoreRecords(A, { replace: [plan.different[0].record] }, { now: 60 }, storage);
  assert.deepEqual(['title', 'version'].map(key => stored(storage).records.find(record => record.id === 'b')[key]), ['From the backup', 2]);
});

test('the readable copy holds the words exactly, with labels in the profile’s language', () => {
  const storage = fakeStorage();
  add(storage, { ...EVENT, description: 'Bring an apron' }, 'e');
  add(storage, { ...MOMENT, caption: 'A good evening', tags: ['tea'] }, 'm');
  add(storage, { type: 'keepsake', title: '', text: 'Line one\nLine two', origin: 'manual' }, 'k');
  const { records, unsupported } = readScrapbook(A, storage);
  const text = scrapbookMarkdown(records, { unsupported: 2, companionName: key => key === 'aarav' ? 'Aarav' : key, today: '2026-12-25' });
  for (const part of ['# Memory Lane scrapbook', 'readable private text', '## Events', '### Pottery class', 'Bring an apron', '## Moments', '### Aarav',
    '> Chai first, then the plan.', 'A good evening', 'Tags: tea', '## Keepsakes', 'Line one\nLine two', "2 items this version of JoySide AI can't show"]) {
    assert.ok(text.includes(part), part);
  }
  assert.equal(unsupported.length, 0);
  assert.ok(scrapbookMarkdown(records, { language: 'hindi', today: '2026-12-25' }).includes('## इवेंट'));
});

test('a write lost to another tab is applied again, and a real clash is reported without choosing', () => {
  const storage = fakeStorage();
  add(storage, GOAL, 'g1');
  const before = storage.data.get(KEY);
  const mine = updateRecord(A, 'g1', { title: 'Mine' }, { base: 1, now: 10 }, storage);
  storage.setItem(KEY, before);                                   // another tab's stale write
  assert.equal(verifyWrites(A, mine.writes.map(item => ({ ...item, at: 10 })), { now: 12 }, storage).reapplied, 1);
  assert.equal(readScrapbook(A, storage).records[0].title, 'Mine');

  const ours = updateRecord(A, 'g1', { title: 'Ours' }, { base: 2, now: 20 }, storage);
  const theirs = stored(storage);
  theirs.records[0] = { ...theirs.records[0], title: 'Theirs' };
  storage.setItem(KEY, JSON.stringify(theirs));
  const clash = verifyWrites(A, ours.writes.map(item => ({ ...item, at: 20 })), { now: 21 }, storage);
  assert.deepEqual(clash.conflicts.map(item => [item.kind, item.mine.title, item.theirs.title]), [['changed', 'Ours', 'Theirs']]);
  assert.equal(readScrapbook(A, storage).records[0].title, 'Theirs', 'nothing is chosen silently');

  const gone = removeRecord(A, 'g1', { base: 3, now: 30 }, storage);
  assert.equal(gone.error, undefined);
  storage.setItem(KEY, JSON.stringify(theirs));
  assert.equal(verifyWrites(A, gone.writes.map(item => ({ ...item, at: 30 })), { now: 31 }, storage).reapplied, 1);
  assert.equal(readScrapbook(A, storage).records.length, 0);
});

test('deleting everything leaves deletion markers, and only chosen records go when some are named', () => {
  const storage = fakeStorage();
  add(storage, GOAL, 'g1');
  add(storage, MOMENT, 'm1');
  assert.equal(removeRecords(A, ['m1'], { now: 5 }, storage).removed, 1);
  assert.deepEqual(stored(storage).records.map(record => record.id), ['g1']);
  assert.equal(removeRecords(A, ['nope'], {}, storage).unchanged, true);
  assert.equal(removeRecords(A, null, { now: 6 }, storage).removed, 1);
  assert.deepEqual(stored(storage).removed.map(marker => marker.id), ['m1', 'g1']);
  assert.equal(add(storage, GOAL, 'g1').error, 'deleted');
});

const { answeredMessage, keepable } = await import('../src/lib/scrapbook/moments.js');
const { detailExpiry, detailOrigin, detailProblem, readDetail } = await import('../src/lib/memoryLane.js');

test('only delivered text messages from the user or the companion can be kept, and the answered message is the one before', () => {
  const chat = [
    { id: 'welcome', from: 'bot', text: 'Hello' },
    { id: 'me-1', from: 'me', text: 'My exam went well' },
    { id: 'notice', from: 'system', text: 'Replies are written by AI.' },
    { id: 'bot-1', from: 'bot', text: 'I’m proud of you' },
    { id: 'voice', from: 'me', text: 'A transcript', voice: true },
    { id: 'audio', from: 'bot', text: 'A spoken reply', audio: 'AAAA' },
    { id: 'crisis', from: 'bot', text: 'Support is here', crisis: true },
    { id: 'sending', from: 'me', text: 'On its way', status: 'sending' },
    { id: 'failed', from: 'me', text: 'Not sent', status: 'failed' },
    { id: 'blank', from: 'bot', text: '   ' },
  ];
  assert.deepEqual(chat.filter(keepable).map(message => message.id), ['me-1', 'bot-1']);
  assert.equal(answeredMessage(chat, chat[3]).id, 'me-1', 'a notice in between is skipped');
  assert.equal(answeredMessage(chat, chat[1]).id, 'welcome', 'the greeting can be the message a first reply answered');
  assert.equal(answeredMessage(chat, chat[0]), null);
  assert.equal(answeredMessage(chat, chat[5]), null, 'a voice note is never copied as the other half');
  const twice = [{ id: 'a', from: 'me', text: 'One' }, { id: 'b', from: 'me', text: 'Two' }];
  assert.equal(answeredMessage(twice, twice[1]), null, 'two messages from the same side aren’t an exchange');
  const long = [{ id: 'a', from: 'me', text: 'x'.repeat(2001) }, { id: 'b', from: 'bot', text: 'Short' }];
  assert.equal(answeredMessage(long, long[1]), null, 'an answered message too long to keep is left out, never cut');
});

test('a saved detail says where it came from and when it ends, and an edited one is never shown as exact words', () => {
  const base = readDetail({ id: 'd', quote: 'I like tea', kind: 'preference', created_at: '2026-12-01T10:00:00', expires_at: '2027-03-01T10:00:00Z',
    edited_at: null, kept: false, origin: 'chat' });
  assert.equal(base.savedAt.toISOString(), '2026-12-01T10:00:00.000Z', 'a SQLite timestamp without a zone is UTC');
  assert.equal(detailOrigin(base, 'Meera'), 'Saved from a chat with Meera');
  assert.equal(detailOrigin({ ...base, origin: null }, 'Meera'), 'Saved from a chat with Meera', 'details from before Memory Lane');
  assert.equal(detailOrigin({ ...base, origin: 'manual' }, 'Meera'), 'Written by you');
  assert.match(detailOrigin(readDetail({ ...base, edited_at: '2027-01-03T09:00:00Z' }), 'Meera'), /^Edited by you on /);
  assert.match(detailExpiry(base), /^Removed on .+ unless you keep it$/);
  assert.match(detailExpiry({ ...base, kept: true }), /^Kept until /);
  assert.equal(detailExpiry({ ...base, expiresAt: null }), '');
});

test('the browser checks a detail’s length and line breaks before sending, counting characters in any script', () => {
  assert.equal(detailProblem('abc'), 'A saved detail needs 4 to 200 characters.');
  assert.equal(detailProblem('   abcd   '), '');
  assert.equal(detailProblem('मुझे चाय'), '');
  assert.equal(detailProblem('😀'.repeat(200)), '', 'emoji count once each');
  assert.equal(detailProblem('😀'.repeat(201)), 'A saved detail needs 4 to 200 characters.');
  assert.equal(detailProblem('two\nlines'), 'A saved detail must be one line.');
});

test('an event’s time zone counts as this device’s under either of its names', () => {
  assert.equal(sameZone('Asia/Kolkata', 'Asia/Calcutta'), true);
  assert.equal(sameZone('Europe/London', 'Europe/London'), true);
  assert.equal(sameZone('Asia/Kolkata', 'Europe/London'), false);
  assert.equal(sameZone('Not/AZone', 'Europe/London'), false, 'a name this browser doesn’t know is compared as written');
});
