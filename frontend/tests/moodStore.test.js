import test from 'node:test';
import assert from 'node:assert/strict';

const { addCheckins, clearMoods, clearQuickMood, createCheckin, importLegacy, legacyKey, legacyMarkerKey, markUploaded, moodsBackupKey,
  moodsKey, quickCheckinFor, readMoods, removeCheckin, replaceUnreadable, setQuickMood, updateCheckin, verifyWrites } = await import('../src/lib/mood/store.js');
const { clockLooksWrong, dayFitsTime, dayInZone, isTimeZone, recordedTime, stampFor } = await import('../src/lib/mood/time.js');
const { catalog, intensityLabel, isQuickMood, moodFor, moods, moodsFor, quickMoodIds } = await import('../src/lib/moods.js');

// A fake localStorage. `onRead` runs once, right after a read of `key` (after `skip` reads), to stand in for
// another tab writing between this tab's read and its write.
function fakeStorage() {
  const data = new Map();
  const storage = {
    data, failWrites: false, failReads: false, onRead: null,
    getItem(key) {
      if (storage.failReads) throw new Error('SecurityError');
      const value = data.has(key) ? data.get(key) : null;
      const hook = storage.onRead;
      if (hook && hook.key === key && !(hook.skip-- > 0)) { storage.onRead = null; hook.run(); }
      return value;
    },
    setItem(key, value) { if (storage.failWrites) throw new Error('QuotaExceededError'); data.set(key, String(value)); },
    removeItem(key) { data.delete(key); },
  };
  return storage;
}

const A = 'acct';
const KEY = moodsKey(A);
const stamp = (iso = '2026-12-24T09:15:00.000Z', zone = 'Asia/Kolkata') => stampFor(new Date(iso), zone);
const stored = storage => JSON.parse(storage.data.get(KEY));
const make = (storage, fields = {}) => createCheckin(A, { id: crypto.randomUUID(), mood: 'calm', source: 'mood-insights', stamp: stamp(), now: 1, ...fields }, storage);

test('the catalogue keeps Home’s five moods, IDs and order, and adds five more without a neutral', () => {
  assert.deepEqual(quickMoodIds, ['low', 'tense', 'okay', 'good', 'great']);
  assert.deepEqual(moods.map(mood => [mood.id, mood.label, mood.tone]),
    [['low', 'Low', 'lilac'], ['tense', 'Tense', 'peach'], ['okay', 'Okay', 'sand'], ['good', 'Good', 'sage'], ['great', 'Great', 'honey']]);
  assert.deepEqual(catalog.map(mood => mood.id), ['low', 'tense', 'okay', 'good', 'great', 'happy', 'calm', 'sad', 'anxious', 'frustrated']);
  assert.equal(moodFor('neutral'), undefined);
  assert.equal(new Set(catalog.map(mood => mood.tone)).size, 10, 'each mood has its own colour');
  assert.equal(new Set(catalog.map(mood => `${mood.eyes}|${mood.mouth}`)).size, 10, 'each mood has its own face');
  assert.deepEqual([moodFor('tense', 'hinglish').label, moodFor('sad', 'hindi').label, moodFor('calm', 'english').label], ['Tension mein', 'उदास', 'Calm']);
  assert.equal(moodsFor('english').length, 10);
  assert.equal(isQuickMood('anxious'), false);
  assert.deepEqual([intensityLabel(null), intensityLabel(0), intensityLabel(3), intensityLabel(5, 'hindi')], ['Not given', 'Not given', 'Moderate', 'बहुत तेज़']);
});

test('the legacy Home value is imported once, exactly, with no invented time or zone, and its key is never written', () => {
  const storage = fakeStorage();
  const legacy = JSON.stringify({ day: '2026-12-20', mood: 'tense', extra: { kept: true } });
  storage.setItem(legacyKey(A), legacy);
  const first = importLegacy(A, { now: 50 }, storage);
  assert.equal(first.checkin.id, 'legacy-home:2026-12-20');
  const [record] = stored(storage).checkins;
  assert.deepEqual(record, { id: 'legacy-home:2026-12-20', mood: 'tense', intensity: null, note: '', recordedAt: null, day: '2026-12-20',
    timeZone: null, source: 'legacy-home', createdAt: 50, updatedAt: 50, version: 1 });
  assert.equal(storage.data.get(legacyKey(A)), legacy, 'the old value, unknown fields and all, is untouched');
  assert.deepEqual(JSON.parse(storage.data.get(legacyMarkerKey(A))), { imported: true, day: '2026-12-20', mood: 'tense', importedAt: 50 });
  assert.equal(importLegacy(A, { now: 60 }, storage).skipped, 'done');
  assert.equal(stored(storage).checkins.length, 1);
});

test('a deleted legacy record, a cleared history and a new history never bring the legacy value back', () => {
  const storage = fakeStorage();
  storage.setItem(legacyKey(A), JSON.stringify({ day: '2026-12-20', mood: 'good' }));
  importLegacy(A, { now: 1 }, storage);
  assert.ok(removeCheckin(A, 'legacy-home:2026-12-20', { base: 1, now: 2 }, storage).removed);
  assert.equal(importLegacy(A, { now: 3 }, storage).skipped, 'done');
  assert.equal(readMoods(A, storage).checkins.length, 0);

  make(storage);
  assert.equal(clearMoods(A, { now: 4 }, storage).cleared, 1);
  storage.removeItem(legacyMarkerKey(A));
  assert.equal(importLegacy(A, { now: 5 }, storage).skipped, 'done', 'the store remembers the import too');
  assert.ok(stored(storage).legacyHome);

  storage.setItem(KEY, '{broken');
  assert.equal(importLegacy(A, { now: 6 }, storage).skipped, 'done', 'the marker key alone is enough');
  assert.ok(replaceUnreadable(A, {}, storage).ok);
  assert.equal(importLegacy(A, { now: 7 }, storage).skipped, 'done');
  assert.equal(readMoods(A, storage).checkins.length, 0);
});

test('two tabs importing the legacy value at the same moment add it once', () => {
  // Tab B runs its whole import after tab A first looks (skip 0), and again after tab A has read the store it
  // is about to change (skip 1), so tab A's write lands on top of tab B's.
  for (const skip of [0, 1]) {
    const storage = fakeStorage();
    storage.setItem(legacyKey(A), JSON.stringify({ day: '2026-12-21', mood: 'low' }));
    storage.onRead = { key: KEY, skip, run: () => importLegacy(A, { now: 9 }, storage) };
    importLegacy(A, { now: 10 }, storage);
    const value = stored(storage);
    assert.deepEqual(value.checkins.map(record => record.id), ['legacy-home:2026-12-21']);
    assert.equal(value.legacyHome.day, '2026-12-21');
    assert.equal(importLegacy(A, { now: 11 }, storage).skipped, 'done');
  }
});

test('a legacy value that can’t be used is left as it is and not imported, and invents no history', () => {
  for (const legacy of ['{not json', JSON.stringify({ day: '2026-02-30', mood: 'good' }), JSON.stringify({ day: '2026-12-01', mood: 'nostalgic' }),
    JSON.stringify(['good'])]) {
    const storage = fakeStorage();
    storage.setItem(legacyKey(A), legacy);
    assert.equal(importLegacy(A, {}, storage).skipped, 'unsupported');
    assert.equal(storage.data.get(legacyKey(A)), legacy);
    assert.equal(storage.data.has(KEY), false);
    assert.equal(storage.data.has(legacyMarkerKey(A)), false);
  }
  const none = fakeStorage();
  assert.equal(importLegacy(A, {}, none).skipped, 'none');
  assert.equal(none.data.size, 0);
});

test('unreadable or newer stored moods are never overwritten; a new history keeps a copy first', () => {
  for (const raw of ['{broken', JSON.stringify([1, 2]), JSON.stringify({ format: 'saathi-moods', version: 2, checkins: [] })]) {
    const storage = fakeStorage();
    storage.setItem(KEY, raw);
    const store = readMoods(A, storage);
    assert.notEqual(store.status, 'ready');
    assert.equal(make(storage).error, store.status);
    assert.equal(clearMoods(A, {}, storage).error, store.status);
    assert.equal(setQuickMood(A, 'good', { stamp: stamp(), id: 'q' }, storage).error, store.status);
    assert.equal(storage.data.get(KEY), raw);
    assert.ok(replaceUnreadable(A, {}, storage).ok);
    assert.equal(storage.data.get(moodsBackupKey(A)), raw);
    assert.equal(readMoods(A, storage).status, 'ready');
  }
  const blocked = fakeStorage();
  blocked.failReads = true;
  assert.equal(readMoods(A, blocked).status, 'unavailable');
});

test('saving keeps unknown fields, top-level keys and records this version can’t show', () => {
  const storage = fakeStorage();
  const future = { id: 'f', mood: 'nostalgic', day: '2026-12-01', source: 'watch', createdAt: 1, updatedAt: 1, version: 3, colour: 'blue' };
  const broken = { id: 'b', mood: 'good', day: '2026-13-01', source: 'home', createdAt: 1, updatedAt: 1 };
  const mine = { id: 'm', mood: 'calm', day: '2026-12-02', source: 'mood-insights', intensity: 2, note: 'x', recordedAt: '2026-12-02T03:00:00.000Z',
    timeZone: 'Asia/Kolkata', createdAt: 1, updatedAt: 1, version: 1, pinned: true };
  storage.setItem(KEY, JSON.stringify({ format: 'saathi-moods', version: 1, checkins: [future, broken, mine, 'odd'], removed: [], device: 'phone' }));
  const store = readMoods(A, storage);
  assert.deepEqual(store.checkins.map(item => [item.id, item.mood]), [['f', 'nostalgic'], ['m', 'calm']]);
  assert.equal(store.unsupported.length, 2);
  assert.ok(updateCheckin(A, 'm', { note: 'y' }, { base: 1, now: 5 }, storage).checkin);
  assert.ok(updateCheckin(A, 'f', { note: 'kept mood' }, { base: 3, now: 6 }, storage).checkin, 'a mood this version doesn’t know survives an edit');
  const value = stored(storage);
  assert.equal(value.device, 'phone');
  assert.deepEqual(value.checkins[1], broken);
  assert.equal(value.checkins[3], 'odd');
  assert.equal(value.checkins[2].pinned, true);
  assert.deepEqual([value.checkins[0].mood, value.checkins[0].colour, value.checkins[0].version], ['nostalgic', 'blue', 4]);
});

test('notes are kept exactly as typed, and a note over 600 characters is refused, never cut', () => {
  const storage = fakeStorage();
  const note = '  Thoda thak gaya hoon 😮‍💨\nमन भारी है।\t  ';
  const id = 'n1';
  const created = createCheckin(A, { id, mood: 'low', note, intensity: 4, source: 'mood-insights', stamp: stamp(), now: 1 }, storage);
  assert.equal(created.checkin.note, note);
  assert.equal(stored(storage).checkins[0].note, note);
  const longest = '😊'.repeat(600);
  assert.ok(createCheckin(A, { id: 'n2', mood: 'happy', note: longest, source: 'mood-insights', stamp: stamp(), now: 1 }, storage).checkin,
    '600 emoji are 600 characters, though 1,200 UTF-16 units');
  const before = storage.data.get(KEY);
  assert.equal(createCheckin(A, { id: 'n3', mood: 'happy', note: `${longest}!`, source: 'mood-insights', stamp: stamp() }, storage).error, 'note-too-long');
  assert.equal(updateCheckin(A, id, { note: `${longest}!` }, { base: 1 }, storage).error, 'note-too-long');
  assert.equal(storage.data.get(KEY), before);
});

test('creating is idempotent on the check-in’s ID, and moods, intensities and sources are checked', () => {
  const storage = fakeStorage();
  const fields = { id: 'same', mood: 'anxious', intensity: 3, note: 'a', source: 'mood-insights', stamp: stamp(), now: 1 };
  assert.ok(createCheckin(A, fields, storage).checkin);
  assert.equal(createCheckin(A, fields, storage).unchanged, true, 'a double click or retry saves nothing new');
  assert.equal(createCheckin(A, { ...fields, note: 'b' }, storage).error, 'exists');
  assert.equal(stored(storage).checkins.length, 1);
  assert.equal(make(storage, { mood: 'neutral' }).error, 'mood');
  assert.equal(make(storage, { intensity: 0 }).error, 'intensity');
  assert.equal(make(storage, { intensity: 2.5 }).error, 'intensity');
  assert.equal(make(storage, { source: 'diary' }).error, 'source');
  assert.equal(make(storage, { stamp: { ...stamp(), day: '2026-02-30' } }).error, 'day');
});

test('editing changes mood, intensity and note only, and a change from an older version is a conflict', () => {
  const storage = fakeStorage();
  const { checkin } = make(storage, { id: 'e', intensity: 2, stamp: stamp('2026-12-24T03:00:00.000Z') });
  const edited = updateCheckin(A, 'e', { intensity: null, note: 'later', mood: 'sad' }, { base: 1, now: 99 }, storage).checkin;
  assert.deepEqual([edited.mood, edited.intensity, edited.note, edited.version], ['sad', null, 'later', 2]);
  assert.deepEqual([edited.recordedAt, edited.day, edited.timeZone, edited.createdAt, edited.source],
    [checkin.recordedAt, checkin.day, checkin.timeZone, checkin.createdAt, checkin.source], 'an edit never moves the check-in in time');
  assert.equal(edited.updatedAt, 99);
  const conflict = updateCheckin(A, 'e', { note: 'stale' }, { base: 1 }, storage);
  assert.equal(conflict.error, 'conflict');
  assert.equal(conflict.current.note, 'later');
  assert.equal(updateCheckin(A, 'e', { note: 'x' }, { base: 2, reselect: stamp() }, storage).error, 'reselect', 'only Home re-dates a check-in');
});

test('deleting leaves a marker, so an old ID is never created again and a stale delete is a conflict', () => {
  const storage = fakeStorage();
  make(storage, { id: 'd' });
  updateCheckin(A, 'd', { note: 'v2' }, { base: 1 }, storage);
  assert.equal(removeCheckin(A, 'd', { base: 1 }, storage).error, 'conflict');
  assert.ok(removeCheckin(A, 'd', { base: 2, now: 5 }, storage).removed);
  assert.equal(removeCheckin(A, 'd', { base: 2 }, storage).unchanged, true);
  assert.equal(make(storage, { id: 'd' }).error, 'deleted');
  assert.equal(updateCheckin(A, 'd', { note: 'x' }, { base: 2 }, storage).error, 'deleted', 'an outdated edit never becomes a create');
  assert.deepEqual(stored(storage).removed, [{ id: 'd', version: 2, at: 5 }]);
});

test('Home keeps one quick check-in a day: choosing again updates it and clearing leaves detailed check-ins alone', () => {
  const storage = fakeStorage();
  const morning = stamp('2026-12-24T03:00:00.000Z');
  const first = setQuickMood(A, 'good', { stamp: morning, id: 'q1', now: 1 }, storage).checkin;
  const detailed = make(storage, { id: 'detail', mood: 'calm', stamp: stamp('2026-12-24T04:00:00.000Z') }).checkin;
  assert.equal(setQuickMood(A, 'good', { stamp: morning, id: 'q2', now: 2 }, storage).unchanged, true);
  const evening = stamp('2026-12-24T13:00:00.000Z');
  const changed = setQuickMood(A, 'tense', { stamp: evening, id: 'q3', now: 3 }, storage).checkin;
  assert.deepEqual([changed.id, changed.mood, changed.version, changed.recordedAt, changed.createdAt], ['q1', 'tense', 2, evening.recordedAt, first.createdAt],
    'the same check-in, re-dated to when the mood was chosen again');
  assert.equal(setQuickMood(A, 'anxious', { stamp: evening, id: 'q4' }, storage).error, 'mood', 'Home offers its five moods only');
  assert.equal(createCheckin(A, { id: 'q5', mood: 'low', source: 'home', stamp: evening }, storage).error, 'home-taken');
  assert.ok(clearQuickMood(A, '2026-12-24', { now: 4 }, storage).removed);
  assert.deepEqual(readMoods(A, storage).checkins.map(item => item.id), [detailed.id]);
  assert.equal(clearQuickMood(A, '2026-12-24', {}, storage).unchanged, true);
});

test('an imported legacy record holds its day’s quick slot, and choosing again re-dates it to that moment', () => {
  const storage = fakeStorage();
  storage.setItem(legacyKey(A), JSON.stringify({ day: '2026-12-24', mood: 'low' }));
  importLegacy(A, { now: 1 }, storage);
  assert.equal(quickCheckinFor(readMoods(A, storage).checkins, '2026-12-24').id, 'legacy-home:2026-12-24');
  const now = stamp('2026-12-24T10:00:00.000Z');
  const changed = setQuickMood(A, 'okay', { stamp: now, id: 'new', now: 2 }, storage).checkin;
  assert.deepEqual([changed.id, changed.source, changed.mood, changed.recordedAt, changed.timeZone],
    ['legacy-home:2026-12-24', 'legacy-home', 'okay', now.recordedAt, 'Asia/Kolkata']);
  assert.equal(readMoods(A, storage).checkins.length, 1);
});

test('past midnight, Home’s next choice starts the new day’s check-in and leaves yesterday’s as it was', () => {
  const storage = fakeStorage();
  const lateNight = stamp('2026-12-24T18:20:00.000Z');          // 23:50 in Kolkata
  const afterMidnight = stamp('2026-12-24T18:40:00.000Z');      // 00:10 the next day
  assert.deepEqual([lateNight.day, afterMidnight.day], ['2026-12-24', '2026-12-25']);
  setQuickMood(A, 'low', { stamp: lateNight, id: 'night', now: 1 }, storage);
  setQuickMood(A, 'okay', { stamp: afterMidnight, id: 'morning', now: 2 }, storage);
  const checkins = readMoods(A, storage).checkins;
  assert.deepEqual(checkins.map(item => [item.id, item.day, item.mood, item.version]), [['night', '2026-12-24', 'low', 1], ['morning', '2026-12-25', 'okay', 1]]);
});

test('a write lost to another tab’s write at the same moment is applied again, and a real clash is reported', () => {
  const storage = fakeStorage();
  make(storage, { id: 'x' });
  // This tab edits x; before it writes, another tab adds y from the old value and its write lands after ours.
  let otherTabValue;
  storage.onRead = { key: KEY, run: () => { otherTabValue = storage.data.get(KEY); } };
  const mine = updateCheckin(A, 'x', { note: 'mine' }, { base: 1, now: 10 }, storage);
  const other = JSON.parse(otherTabValue);
  other.checkins.push({ id: 'y', mood: 'happy', day: '2026-12-24', intensity: null, note: '', recordedAt: null, timeZone: null,
    source: 'mood-insights', createdAt: 11, updatedAt: 11, version: 1 });
  storage.setItem(KEY, JSON.stringify(other));
  assert.equal(readMoods(A, storage).checkins.find(item => item.id === 'x').note, '', 'our edit was lost');
  const check = verifyWrites(A, mine.writes.map(item => ({ ...item, at: 10 })), { now: 12 }, storage);
  assert.equal(check.reapplied, 1);
  assert.deepEqual(readMoods(A, storage).checkins.map(item => [item.id, item.note]), [['x', 'mine'], ['y', '']]);

  // Both tabs edited x from version 2 at once, and theirs landed last: both versions are kept for the user.
  const ours = updateCheckin(A, 'x', { note: 'ours' }, { base: 2, now: 20 }, storage);
  const theirs = stored(storage);
  theirs.checkins[0] = { ...theirs.checkins[0], note: 'theirs' };
  storage.setItem(KEY, JSON.stringify(theirs));
  const clash = verifyWrites(A, ours.writes.map(item => ({ ...item, at: 20 })), { now: 21 }, storage);
  assert.equal(clash.reapplied, 0);
  assert.deepEqual(clash.conflicts.map(item => [item.kind, item.mine.note, item.theirs.note]), [['changed', 'ours', 'theirs']]);
  assert.equal(readMoods(A, storage).checkins[0].note, 'theirs', 'nothing is chosen silently');
  assert.deepEqual(verifyWrites(A, ours.writes.map(item => ({ ...item, at: 20 })), { now: 20 + 11_000 }, storage).writes, [], 'old writes stop being watched');
});

test('a lost delete is applied again, and a check-in edited elsewhere after this tab deleted it is kept and reported', () => {
  const storage = fakeStorage();
  make(storage, { id: 'z' });
  const before = storage.data.get(KEY);
  const deleted = removeCheckin(A, 'z', { base: 1, now: 5 }, storage);
  storage.setItem(KEY, before);                                   // another tab's stale write brings it back
  assert.equal(verifyWrites(A, deleted.writes.map(item => ({ ...item, at: 5 })), { now: 6 }, storage).reapplied, 1);
  assert.equal(readMoods(A, storage).checkins.length, 0);

  make(storage, { id: 'w' });
  const gone = removeCheckin(A, 'w', { base: 1, now: 7 }, storage);
  const edited = JSON.parse(before);
  edited.checkins[0] = { ...edited.checkins[0], id: 'w', note: 'edited there', version: 2 };
  storage.setItem(KEY, JSON.stringify(edited));
  const result = verifyWrites(A, gone.writes.map(item => ({ ...item, at: 7 })), { now: 8 }, storage);
  assert.deepEqual(result.conflicts.map(item => [item.kind, item.theirs.note]), [['kept', 'edited there']]);
});

test('a full or blocked browser storage saves nothing and says so', () => {
  const storage = fakeStorage();
  storage.failWrites = true;
  assert.equal(make(storage).error, 'storage');
  assert.equal(setQuickMood(A, 'good', { stamp: stamp(), id: 'q' }, storage).error, 'storage');
  assert.equal(storage.data.has(KEY), false);
});

test('marking uploads and adding copies keep existing and deleted check-ins as they are', () => {
  const storage = fakeStorage();
  make(storage, { id: 'u' });
  make(storage, { id: 'gone' });
  removeCheckin(A, 'gone', { base: 1 }, storage);
  markUploaded(A, ['u'], 77, storage);
  assert.equal(readMoods(A, storage).checkins[0].uploadedAt, 77);
  const copy = { id: 'c', mood: 'sad', day: '2026-12-23', intensity: null, note: '', recordedAt: null, timeZone: null, source: 'mood-insights',
    createdAt: 1, updatedAt: 1, version: 1 };
  assert.equal(addCheckins(A, [copy, { ...copy, id: 'u' }, { ...copy, id: 'gone' }], storage).added, 1);
  assert.deepEqual(readMoods(A, storage).checkins.map(item => item.id), ['u', 'c']);
});

test('dates come from the zone the check-in was made in, across midnight, daylight saving, the date line and leap days', () => {
  assert.equal(stampFor(new Date('2026-12-24T18:40:00Z'), 'Asia/Kolkata').day, '2026-12-25');
  assert.equal(stampFor(new Date('2026-12-24T18:40:00Z'), 'UTC').day, '2026-12-24');
  assert.equal(stampFor(new Date('2026-03-08T06:59:00Z'), 'America/New_York').day, '2026-03-08', '01:59 EST, before clocks go forward');
  assert.equal(stampFor(new Date('2026-03-08T07:01:00Z'), 'America/New_York').day, '2026-03-08', '03:01 EDT, after');
  assert.equal(stampFor(new Date('2026-11-01T05:30:00Z'), 'America/New_York').day, '2026-11-01', 'the repeated hour in autumn');
  assert.equal(stampFor(new Date('2026-12-31T10:30:00Z'), 'Pacific/Kiritimati').day, '2027-01-01', 'UTC+14 reaches the new year first');
  assert.equal(stampFor(new Date('2028-02-29T12:00:00Z'), 'Europe/London').day, '2028-02-29');
  assert.deepEqual(stampFor(new Date('2026-12-24T09:00:00Z'), 'Not/AZone').timeZone, null);
  assert.equal(isTimeZone('Asia/Kolkata'), true);
  assert.equal(isTimeZone('x'.repeat(65)), false);
  assert.equal(dayInZone(new Date('2027-01-01T00:30:00Z'), 'America/Los_Angeles'), '2026-12-31', 'a year boundary');
  assert.equal(dayFitsTime('2026-12-25', '2026-12-24T18:40:00.000Z', 'Asia/Kolkata'), true);
  assert.equal(dayFitsTime('2026-12-24', '2026-12-24T18:40:00.000Z', 'Asia/Kolkata'), false);
  assert.equal(dayFitsTime('2026-12-25', '2026-12-24T11:00:00.000Z', null), true, 'without a zone, any date on Earth at that moment');
  assert.equal(dayFitsTime('2026-12-26', '2026-12-24T11:00:00.000Z', null), false);
  assert.equal(dayFitsTime('2026-12-20', null, null), true, 'a legacy check-in has only a date');
  assert.equal(clockLooksWrong(new Date('2001-01-01T00:00:00Z')), true);
  assert.equal(clockLooksWrong(new Date('2026-12-24T00:00:00Z')), false);
});

test('a check-in’s time is shown in the zone it was made in, with the zone named when it differs from the device’s', () => {
  const checkin = { recordedAt: '2026-12-24T18:20:00.000Z', timeZone: 'Asia/Kolkata' };
  assert.equal(recordedTime(checkin, { deviceZone: 'Asia/Kolkata', locale: 'en-GB' }), '23:50');
  assert.match(recordedTime(checkin, { deviceZone: 'Europe/London', locale: 'en-GB' }), /^23:50 (IST|GMT\+5:30)$/);
  assert.equal(recordedTime({ recordedAt: null, timeZone: null }), null);
});

test('a watched write is never applied again into a history that replaced the one it was made in', () => {
  const storage = fakeStorage();
  const made = make(storage, { id: 'old' });
  const watched = made.writes.map(item => ({ ...item, at: 1 }));
  storage.removeItem(KEY);                                        // this device's moods were removed
  assert.equal(verifyWrites(A, watched, { now: 2 }, storage).reapplied, 0);
  assert.equal(storage.data.has(KEY), false);
  make(storage, { id: 'new' });                                   // and a new history started
  assert.equal(verifyWrites(A, watched, { now: 2 }, storage).reapplied, 0);
  assert.deepEqual(readMoods(A, storage).checkins.map(item => item.id), ['new']);
});

test('a day can hold many detailed check-ins, each kept in the order it was made, beside one Home check-in', () => {
  const storage = fakeStorage();
  const times = ['2026-12-24T02:00:00.000Z', '2026-12-24T07:30:00.000Z', '2026-12-24T07:30:00.000Z', '2026-12-24T15:00:00.000Z'];
  times.forEach((iso, index) => make(storage, { id: `d${index}`, mood: ['sad', 'calm', 'happy', 'anxious'][index], stamp: stamp(iso) }));
  setQuickMood(A, 'okay', { stamp: stamp('2026-12-24T05:00:00.000Z'), id: 'q', now: 2 }, storage);
  const checkins = readMoods(A, storage).checkins;
  assert.deepEqual(checkins.map(item => [item.id, item.day]), [['d0', '2026-12-24'], ['d1', '2026-12-24'], ['d2', '2026-12-24'], ['d3', '2026-12-24'], ['q', '2026-12-24']]);
  assert.equal(checkins.filter(item => item.source === 'home').length, 1);
});

const { cloudCheckin, cloudProblem, homeTwins, importBatches, mergeCheckins, toCloud } = await import('../src/lib/mood/cloud.js');

const cloudItem = (fields = {}) => cloudCheckin({ id: 'c1', client_id: 'd1', mood: 'calm', intensity: null, has_note: true, day: '2026-12-24',
  recorded_at: '2026-12-24T09:15:00Z', time_zone: 'Asia/Kolkata', source: 'mood-insights', version: 1,
  created_at: '2026-12-24T09:15:00Z', updated_at: '2026-12-24T09:15:00Z', ...fields });
const deviceItem = (fields = {}) => ({ id: 'd1', mood: 'calm', intensity: null, note: 'n', day: '2026-12-24', recordedAt: '2026-12-24T09:15:00.000Z',
  timeZone: 'Asia/Kolkata', source: 'mood-insights', createdAt: 1, updatedAt: 1, version: 1, location: 'device', uploadedAt: null, ...fields });

test('a device check-in and its cloud copy are counted once, and a copy changed here since is shown as the device version', () => {
  const listed = cloudItem();
  assert.equal(listed.note, null, 'lists carry no note');
  assert.equal(listed.hasNote, true);
  assert.deepEqual(mergeCheckins([deviceItem({ uploadedAt: 5, updatedAt: 1 })], [listed]).map(item => [item.location, item.id, Boolean(item.copyKept)]),
    [['cloud', 'c1', true]]);
  const changed = mergeCheckins([deviceItem({ uploadedAt: 5, updatedAt: 9 })], [listed]);
  assert.deepEqual(changed.map(item => [item.location, item.id, item.cloudTwin?.id]), [['device', 'd1', 'c1']]);
  assert.equal(mergeCheckins([deviceItem()], [listed]).length, 2, 'a check-in never saved from here isn’t the cloud one, even with the same ID');
  assert.equal(mergeCheckins([deviceItem({ id: 'other' })], [listed]).length, 2);
});

test('a day with a Home check-in here and a different one in the cloud is found, and nothing else is', () => {
  const home = deviceItem({ id: 'here', source: 'home', mood: 'good' });
  const theirs = cloudItem({ id: 'c9', client_id: 'phone', source: 'home', mood: 'low' });
  assert.deepEqual(homeTwins([home, theirs, deviceItem({ id: 'x' })]).map(pair => [pair.day, pair.mine.id, pair.theirs.id]), [['2026-12-24', 'here', 'c9']]);
  assert.deepEqual(homeTwins([home, cloudItem({ source: 'home', day: '2026-12-23' })]), []);
  assert.deepEqual(homeTwins(mergeCheckins([{ ...home, uploadedAt: 5 }], [cloudItem({ client_id: 'here', source: 'home' })])), [], 'a check-in and its own copy are one');
});

test('a device check-in that can’t be saved to the cloud says why, and nothing is changed to fit', () => {
  const limits = { note_chars: 600 };
  assert.equal(cloudProblem(deviceItem(), limits), '');
  assert.match(cloudProblem(deviceItem({ id: 'has space' }), limits), /ID/);
  assert.match(cloudProblem(deviceItem({ mood: 'serene' }), limits), /doesn’t know/);
  assert.match(cloudProblem(deviceItem({ mood: 'calm', source: 'home' }), limits), /Home’s five/);
  assert.match(cloudProblem(deviceItem({ source: 'watch' }), limits), /where it was made/);
  assert.match(cloudProblem(deviceItem({ note: '😀'.repeat(601) }), limits), /longer than 600 characters/);
  assert.equal(cloudProblem(deviceItem({ note: '😀'.repeat(600) }), limits), '', 'characters are counted, not bytes');
  assert.match(cloudProblem(deviceItem({ recordedAt: null }), limits), /no time/);
  assert.equal(cloudProblem(deviceItem({ recordedAt: null, timeZone: null, source: 'legacy-home', mood: 'good' }), limits), '');
  assert.match(cloudProblem(deviceItem({ day: '2026-12-26' }), limits), /date doesn’t match/);
  assert.deepEqual(Object.keys(toCloud({ ...deviceItem(), weather: 'rain' })).sort(),
    ['client_id', 'created_ms', 'day', 'intensity', 'mood', 'note', 'recorded_at', 'source', 'time_zone']);
});

test('imports go in batches no larger than the server allows, by count and by size', () => {
  const many = Array.from({ length: 60 }, (_, index) => deviceItem({ id: `d${index}` }));
  assert.deepEqual(importBatches(many, 25).map(batch => batch.length), [25, 25, 10]);
  const big = Array.from({ length: 4 }, (_, index) => deviceItem({ id: `b${index}`, note: 'x'.repeat(600) }));
  const one = new TextEncoder().encode(JSON.stringify(toCloud(big[0]))).length;
  assert.deepEqual(importBatches(big, 25, one * 2).map(batch => batch.length), [2, 2]);
  assert.deepEqual(importBatches(big, 25, one * 2 - 1).map(batch => batch.length), [1, 1, 1, 1]);
  assert.deepEqual(importBatches([], 25), []);
});

test('copying cloud check-ins here never gives a day two Home check-ins', () => {
  const storage = fakeStorage();
  setQuickMood(A, 'good', { stamp: stamp(), id: 'mine', now: 1 }, storage);
  const day = stamp().day;
  const copies = [
    { id: 'phone-home', mood: 'low', intensity: null, note: '', day, recordedAt: null, timeZone: null, source: 'home', createdAt: 2, updatedAt: 2, version: 1, uploadedAt: 3 },
    { id: 'other-day', mood: 'low', intensity: null, note: '', day: '2026-12-01', recordedAt: '2026-12-01T09:00:00.000Z', timeZone: null, source: 'home', createdAt: 2, updatedAt: 2, version: 1, uploadedAt: 3 },
    { id: 'detail', mood: 'sad', intensity: 2, note: 'x', day, recordedAt: '2026-12-24T09:30:00.000Z', timeZone: null, source: 'mood-insights', createdAt: 2, updatedAt: 2, version: 1, uploadedAt: 3 },
  ];
  assert.deepEqual(addCheckins(A, copies, storage), { added: 2, homeTaken: 1 });
  assert.deepEqual(stored(storage).checkins.map(item => item.id), ['mine', 'other-day', 'detail']);
  assert.equal(quickCheckinFor(readMoods(A, storage).checkins, day).id, 'mine');
});
