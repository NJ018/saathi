// Home's pure parts (docs/HOME_DASHBOARD.md): what each section shows, the day's reflection and featured game,
// and the in-memory summary cache. The screens themselves are covered in interactions.test.js.
import test from 'node:test';
import assert from 'node:assert/strict';
import { buildCompanionList, indexCharacters } from '../src/lib/state.js';
import { createHomeCache, HOME_TTL_MS } from '../src/lib/home/cache.js';
import { dayNumber, greetingFor, reflectionFor, REFLECTIONS } from '../src/lib/home/copy.js';
import { favouriteKeys, featuredGame, journalSummary, lastCompleted, openSession, orderedCompanions, previewOf, recentConversations,
  recentGroups, resumableGames, scrapbookSummary, trimCalendar, trimGroups, trimHistory, trimMatches, trimSession } from '../src/lib/home/selectors.js';
import { localDay } from '../src/lib/dates.js';
import { games } from '../src/lib/games.js';
import { personas, profile } from './fixtures.js';

const chat = (id, personaKey, messages, extra = {}) => ({ id, personaKey, updatedAt: 1, messages, ...extra });
const rowsFor = (age, chats = [], partner) => buildCompanionList(personas, { ...profile, age }, chats, partner).rows;
const deferred = () => { let resolve, reject; const promise = new Promise((yes, no) => { resolve = yes; reject = no; }); return { promise, resolve, reject }; };
const nextDay = (day, by = 1) => { const [y, m, d] = day.split('-').map(Number); return localDay(new Date(y, m - 1, d + by, 12)); };

test('a voice note is labelled once while it is sending or after it failed, and each preview says whether it was sent', () => {
  assert.deepEqual(previewOf({ from: 'me', text: 'Voice note', voice: true, status: 'sending' }),
    { voice: true, text: '', state: 'sending', fromMe: true });
  assert.deepEqual(previewOf({ from: 'me', text: 'Voice note', audio: 'blob:x', status: 'failed' }),
    { voice: true, text: '', state: 'failed', fromMe: true });
  assert.deepEqual(previewOf({ from: 'me', text: 'What I said', voice: true }), { voice: true, text: 'What I said', state: 'sent', fromMe: true });
  assert.deepEqual(previewOf({ from: 'bot', text: 'A reply' }), { voice: false, text: 'A reply', state: 'sent', fromMe: false });
  assert.equal(previewOf({ from: 'bot', text: 'Voice note', status: 'failed' }).state, 'sent', 'only the user’s own messages fail to send');
});

test('recent conversations open the thread they preview and are unread as Chats counts it', () => {
  const now = Date.now();
  const rows = rowsFor(30, [
    chat('aarav-old', 'aarav', [{ id: 'a1', from: 'me', text: 'Older', createdAt: now - 5000 }], { unread: true }),
    chat('aarav-new', 'aarav', [{ id: 'a2', from: 'me', text: 'Newer', createdAt: now - 1000 }]),
    chat('maa', 'maa', [{ id: 'm1', from: 'me', text: 'Hi Maa', createdAt: now - 3000 }, { id: 'm2', from: 'me', text: 'Not sent yet', createdAt: now - 2000, status: 'failed' }]),
  ]);
  const recent = recentConversations(rows);
  assert.deepEqual(recent.map(item => [item.character.key, item.threadId, item.text, item.state, item.unread]),
    [['aarav', 'aarav-new', 'Newer', 'sent', true], ['maa', 'maa', 'Not sent yet', 'failed', false]]);
  assert.equal(recentConversations(rows, 1).length, 1);
});

test('favourites are canonical, chosen order first, each companion once, and only companions the account can see', () => {
  const characters = indexCharacters(personas);
  assert.deepEqual(favouriteKeys(['friend', 'aarav', 'maa', 'gone'], characters), ['aarav', 'maa', 'gone'], 'a legacy alias becomes its character');
  const teen = rowsFor(16);
  const ordered = orderedCompanions(teen, ['meera', 'kiara', 'maa']);
  assert.deepEqual(ordered.slice(0, 2).map(item => [item.row.character.key, item.favourite]), [['meera', true], ['maa', true]]);
  assert.equal(ordered.some(item => item.row.character.key === 'kiara'), false, 'a Partner favourite never shows under 18');
  assert.equal(new Set(ordered.map(item => item.row.character.key)).size, ordered.length);
  assert.equal(ordered.length, teen.length);
  const adult = rowsFor(30, [], 'aditya');
  assert.equal(orderedCompanions(adult, ['kiara']).some(item => item.favourite), false, 'only the selected Partner can be shown');
  assert.equal(orderedCompanions(adult, ['aditya'])[0].row.character.key, 'aditya');
});

test('saved games and groups list only what the account can open, and keep nothing they don’t need', () => {
  const rows = rowsFor(16);
  const page = { items: [
    { id: 'm1', game: 'ludo', companion: 'aarav', companions: ['aarav', 'meera'], status: 'paused', position: { board: 'x' }, updated_at: '2026-12-25T10:00:00Z' },
    { id: 'm2', game: 'love-talk', companion: 'kiara', companions: ['kiara'], status: 'active', position: {}, updated_at: '2026-12-25T09:00:00Z' },
    { id: 'm3', game: 'no-such-game', companion: 'aarav', companions: ['aarav'], status: 'active', position: {}, updated_at: '2026-12-25T08:00:00Z' },
    { id: 'm4', game: 'chess', companion: 'maa', companions: ['maa'], status: 'completed', position: {}, updated_at: '2026-12-25T07:00:00Z' },
    { id: 'm5', game: 'chess', companion: 'maa', companions: ['maa'], status: 'active', position: {}, updated_at: '2026-12-25T06:00:00Z' },
  ] };
  const kept = trimMatches(page);
  assert.equal(JSON.stringify(kept).includes('board'), false, 'a match’s board isn’t kept');
  assert.deepEqual(resumableGames(kept, rows).map(match => [match.id, match.game.id, match.companions.map(c => c.key)]),
    [['m1', 'ludo', ['aarav', 'meera']], ['m5', 'chess', ['maa']]]);
  assert.equal(resumableGames(kept, rows, 1).length, 1);

  const groups = trimGroups([
    { id: 'g1', name: 'Family', icon: 'home', tone: 'peach', members: [{ companion: 'maa', available: true }, { companion: 'kiara', available: false }],
      unread: 2, last_message: { text: 'A private line' }, last_message_at: '2026-12-25T10:00:00Z', image: { digest: 'abc' } },
    { id: 'g2', name: 'Quiet room', icon: 'people', tone: 'lilac', members: [{ companion: 'aarav' }], unread: 0, last_message: null, last_message_at: null },
    { id: 'g3', name: 'Study', icon: 'book', tone: 'sage', members: [{ companion: 'meera' }], unread: 0, last_message_at: '2026-12-26T08:00:00Z' },
  ]);
  assert.equal(JSON.stringify(groups).includes('A private line'), false, 'a room’s last line is never kept');
  assert.equal(JSON.stringify(groups).includes('digest'), false);
  assert.deepEqual(recentGroups(groups, rows).map(room => [room.id, room.unread, room.members.map(member => member.key)]),
    [['g3', 0, ['meera']], ['g1', 2, ['maa']]], 'newest first, rooms without a conversation left out, unavailable members not named');
});

test('a Relax Together session shows its own state, and the last finished one says only what its timer recorded', () => {
  const rows = rowsFor(30);
  assert.equal(trimSession({ session: null }), null);
  const open = trimSession({ session: { id: 's1', activity: 'focus', companion: 'meera', status: 'paused', config: { minutes: 25 }, progress: {} } });
  assert.deepEqual(open, { id: 's1', activity: 'focus', companion: 'meera', status: 'paused' });
  assert.deepEqual(openSession(open, rows), { id: 's1', activity: 'focus', name: 'Focus session', state: 'Paused', companion: rows.find(row => row.character.key === 'meera').character });
  assert.equal(openSession({ ...open, status: 'completed' }, rows), null);
  assert.equal(openSession({ ...open, companion: 'gone' }, rows).companion, null);

  const history = trimHistory({ items: [
    { id: 'h1', activity: 'breathing', status: 'ended', duration_ms: 60_000, focus_ms: null, completed_at: '2026-12-25T10:00:00Z', environment: 'x' },
    { id: 'h2', activity: 'focus', status: 'completed', duration_ms: 1_600_000, focus_ms: 1_500_000, completed_at: '2026-12-24T10:00:00Z' },
  ] });
  assert.deepEqual(lastCompleted(history), { id: 'h2', activity: 'focus', name: 'Focus session', recordedMs: 1_500_000, completedAt: '2026-12-24T10:00:00Z' },
    'an ended-early session is skipped, and focus time is what a focus session recorded');
  assert.equal(lastCompleted([{ id: 'h3', activity: 'ambient', status: 'completed', duration_ms: null, completed_at: '2026-12-24T10:00:00Z' }]).recordedMs, null);
  assert.equal(lastCompleted([]), null);
});

test('Coming up lists events from today, active goals and the newest achievement, as Memory Lane orders them', () => {
  const base = { createdAt: 1, updatedAt: 1, version: 1 };
  const records = [
    { ...base, id: 'e-past', type: 'event', title: 'Gone', date: '2026-12-20', category: 'other', status: 'upcoming' },
    { ...base, id: 'e-later', type: 'event', title: 'Trip', date: '2027-01-05', category: 'trip', status: 'upcoming' },
    { ...base, id: 'e-today', type: 'event', title: 'Interview', date: '2026-12-26', category: 'interview', status: 'upcoming' },
    { ...base, id: 'e-done', type: 'event', title: 'Done', date: '2026-12-28', category: 'other', status: 'done' },
    { ...base, id: 'g-on', type: 'goal', title: 'Run', status: 'in_progress' },
    { ...base, id: 'g-paused', type: 'goal', title: 'Paused', status: 'paused' },
    { ...base, id: 'a-old', type: 'achievement', title: 'Old', date: '2026-01-01' },
    { ...base, id: 'a-new', type: 'achievement', title: 'New', date: '2026-12-01' },
  ];
  const summary = scrapbookSummary(records, '2026-12-26');
  assert.deepEqual(summary.events.map(event => event.id), ['e-today', 'e-later']);
  assert.deepEqual(summary.goals.map(goal => goal.id), ['g-on']);
  assert.equal(summary.achievement.id, 'a-new');
  assert.equal(summary.achievements, 2);
  assert.deepEqual(scrapbookSummary([], '2026-12-26'), { events: [], goals: [], achievement: null, achievements: 0 });
});

test('the diary line counts days, not entries, so a device copy of a cloud entry is never counted twice', () => {
  const entries = [{ id: 'a', day: '2026-12-24' }, { id: 'b', day: '2026-12-24' }, { id: 'future', day: '2027-03-01' }];
  assert.deepEqual(journalSummary(entries, null, '2026-12-26'), { wroteToday: false, last: '2026-12-24', deviceEmpty: false });
  assert.deepEqual(journalSummary(entries, { '2026-12-26': 1, '2026-12-24': 2, 'bad-day': 3 }, '2026-12-26'),
    { wroteToday: true, last: '2026-12-26', deviceEmpty: false });
  assert.deepEqual(journalSummary([], { '2026-12-25': 0 }, '2026-12-26'), { wroteToday: false, last: null, deviceEmpty: true });
  assert.deepEqual(trimCalendar({ month: '2026-12', days: { '2026-12-02': 1, '2026-12-40': 2, '2026-12-03': '4' } }), { '2026-12-02': 1 });
});

test('the reflection is the same all day, changes at local midnight, returns every 42 days and falls back to English', () => {
  assert.equal(REFLECTIONS.length, 42);
  assert.equal(new Set(REFLECTIONS.map(row => row[0])).size, 42, 'no question repeats');
  assert.ok(REFLECTIONS.every(row => row.length === 3 && row.every(text => typeof text === 'string' && text.trim())));
  const morning = new Date(2026, 11, 26, 0, 1);
  const night = new Date(2026, 11, 26, 23, 59);
  assert.equal(reflectionFor(localDay(morning)).text, reflectionFor(localDay(night)).text);
  const seen = new Set();
  let day = '2026-12-26';
  for (let i = 0; i < 42; i += 1) { seen.add(reflectionFor(day).text); day = nextDay(day); }
  assert.equal(seen.size, 42, 'six weeks without a repeat, unlike the old weekday list');
  assert.equal(reflectionFor(day).text, reflectionFor('2026-12-26').text);
  assert.notEqual(reflectionFor('2026-12-28').text, reflectionFor('2027-01-04').text, 'the same weekday a week later asks something else');
  assert.deepEqual(reflectionFor('2026-12-26', 'hindi'), { text: REFLECTIONS[dayNumber('2026-12-26') % 42][2], lang: 'hi' });
  assert.equal(reflectionFor('2026-12-26', 'hinglish').lang, 'hi-Latn');
  assert.equal(reflectionFor('2026-12-26', 'klingon').text, REFLECTIONS[dayNumber('2026-12-26') % 42][0]);
  assert.equal(reflectionFor('not a day').text, REFLECTIONS[0][0]);
  // Day numbers come from the calendar date, so the hour, a daylight-saving change or the time zone don't move them.
  assert.equal(dayNumber('2026-03-29') - dayNumber('2026-03-28'), 1);
  assert.equal(dayNumber('2026-11-01') - dayNumber('2026-10-31'), 1);
});

test('the greeting follows the hour and the profile’s language', () => {
  assert.deepEqual(greetingFor(new Date(2026, 11, 26, 9), 'hindi'), { text: 'सुप्रभात', icon: 'sun' });
  assert.deepEqual(greetingFor(new Date(2026, 11, 26, 14), 'hinglish'), { text: 'Good afternoon', icon: 'sun' });
  assert.deepEqual(greetingFor(new Date(2026, 11, 26, 21), 'english'), { text: 'Good evening', icon: 'moon' });
  assert.deepEqual(greetingFor(new Date(2026, 11, 26, 3)), { text: 'Good evening', icon: 'moon' });
});

test('the featured game rotates by date, stays all day, and offers Love Talk only to accounts that may have a Partner', () => {
  const playable = games.filter(game => game.playable);
  assert.equal(featuredGame('2026-12-26', true).id, featuredGame('2026-12-26', true).id);
  const adult = new Set();
  const minor = new Set();
  let day = '2026-12-26';
  for (let i = 0; i < playable.length * 2; i += 1) { adult.add(featuredGame(day, true).id); minor.add(featuredGame(day, false).id); day = nextDay(day); }
  assert.equal(adult.size, playable.length);
  assert.ok(adult.has('love-talk'));
  assert.equal(minor.has('love-talk'), false);
  assert.equal(minor.size, playable.length - 1);
});

test('the cache keeps an answer for a minute, shares a request in flight, and never keeps one that arrives after it was forgotten', async () => {
  let clock = 0;
  const cache = createHomeCache({ now: () => clock });
  assert.equal(HOME_TTL_MS, 60_000);
  let calls = 0;
  const answer = deferred();
  const fetch = () => { calls += 1; return answer.promise; };
  const first = cache.load('games', fetch);
  const second = cache.load('games', fetch);
  answer.resolve(['m1']);
  assert.deepEqual(await first, ['m1']);
  assert.deepEqual(await second, ['m1']);
  assert.equal(calls, 1, 'one request for two callers');
  assert.deepEqual(cache.fresh('games'), ['m1']);
  clock = 59_999;
  assert.deepEqual(await cache.load('games', () => { calls += 1; return ['m2']; }), ['m1']);
  clock = 60_000;
  assert.equal(cache.fresh('games'), undefined, 'older than a minute');
  assert.deepEqual(await cache.load('games', () => { calls += 1; return ['m2']; }), ['m2']);
  assert.deepEqual(await cache.load('games', () => ['m3'], { force: true }), ['m3'], 'Try again skips the cache');

  const late = deferred();
  const loading = cache.load('groups', () => late.promise);
  cache.forget('groups');
  late.resolve(['old room']);
  assert.deepEqual(await loading, ['old room'], 'its caller still gets it');
  assert.equal(cache.fresh('groups'), undefined, 'but it isn’t kept after a change elsewhere');
  assert.deepEqual(await cache.load('groups', () => ['new room']), ['new room'], 'a forgotten section is asked for again');

  await cache.load('diary:2026-12', () => ({ '2026-12-01': 1 }));
  cache.forget('diary');
  assert.equal(cache.fresh('diary:2026-12'), undefined, 'forgetting the diary forgets every month');
});

test('clearing the cache aborts its requests and keeps nothing that arrives afterwards, then asks afresh', async () => {
  const cache = createHomeCache();
  let signal;
  const late = deferred();
  const loading = cache.load('games', given => { signal = given; return late.promise; });
  await Promise.resolve();
  cache.clear();
  assert.equal(signal.aborted, true);
  late.resolve(['from before the clear']);
  await loading;
  assert.equal(cache.fresh('games'), undefined);
  // StrictMode's second mount keeps the same cache: it must answer again, with a signal that isn't aborted.
  let next;
  assert.deepEqual(await cache.load('games', given => { next = given; return ['asked again']; }), ['asked again']);
  assert.equal(next.aborted, false);
  assert.deepEqual(cache.fresh('games'), ['asked again']);
});
