import test from 'node:test';
import assert from 'node:assert/strict';

const { addMonths, appearedLine, averageTenths, byDay, calendarMonth, dayColumns, formatTenths, latestOf, madeOrder, monthBounds,
  newestFirst, sentences, shares, summarize, weekStart } = await import('../src/lib/mood/insights.js');
const { PROMPT_COUNT, promptAt, promptIndexFor } = await import('../src/lib/mood/prompts.js');
const { COMPANION_HINTS, suggestionsFor } = await import('../src/lib/mood/suggestions.js');
const { moodIds } = await import('../src/lib/moods.js');

let made = 0;
const checkin = (day, mood, fields = {}) => ({ id: `c${++made}`, day, mood, intensity: null, recordedAt: `${day}T10:00:00.000Z`,
  createdAt: 1_766_000_000_000 + made, location: 'device', ...fields });

test('a day’s representative mood is its latest check-in: no time counts as earliest, then time, creation and device ID', () => {
  const untimed = checkin('2026-12-20', 'great', { recordedAt: null, createdAt: 9e12 });
  const early = checkin('2026-12-20', 'low', { recordedAt: '2026-12-20T08:00:00.000Z' });
  const late = checkin('2026-12-20', 'tense', { recordedAt: '2026-12-20T21:00:00.000Z' });
  assert.equal(latestOf([late, untimed, early]).mood, 'tense');
  assert.deepEqual(byDay([late, untimed, early]).get('2026-12-20').map(item => item.mood), ['great', 'low', 'tense']);
  const same = { recordedAt: '2026-12-20T09:00:00.000Z', createdAt: 5 };
  const b = checkin('2026-12-20', 'sad', { ...same, id: 'b' });
  const a = checkin('2026-12-20', 'calm', { ...same, id: 'a' });
  assert.equal(latestOf([b, a]).mood, 'sad', 'the device ID settles a tie');
  assert.equal(madeOrder({ ...a, createdAt: 6 }, b), 1);
  const cloud = { ...a, id: 'cloud-row', clientId: 'z' };
  assert.equal(latestOf([cloud, b]).id, 'cloud-row', 'a cloud check-in is ordered by its device ID, not the server’s');
  assert.deepEqual([checkin('2026-12-19', 'okay'), late, early].sort(newestFirst).map(item => item.mood), ['tense', 'low', 'okay']);
});

test('averages are per mood, from at least 3 values, rounded half up in tenths the way the server rounds', () => {
  assert.deepEqual([averageTenths(10, 3), averageTenths(7, 2), averageTenths(5, 3), averageTenths(1, 3), averageTenths(14, 4)], [33, 35, 17, 3, 35]);
  assert.deepEqual([formatTenths(33), formatTenths(40), formatTenths(3)], ['3.3', '4.0', '0.3']);
  const rows = [
    checkin('2026-12-21', 'tense', { intensity: 3 }), checkin('2026-12-21', 'tense', { intensity: 4 }), checkin('2026-12-22', 'tense', { intensity: 3 }),
    checkin('2026-12-22', 'tense'), checkin('2026-12-22', 'calm', { intensity: 5 }), checkin('2026-12-23', 'calm', { intensity: 1 }),
  ];
  const summary = summarize(rows);
  assert.deepEqual(summary.moods.map(row => [row.mood, row.count, row.withIntensity, row.notGiven, row.averageTenths]),
    [['tense', 4, 3, 1, 33], ['calm', 2, 2, 0, null]], 'two values aren’t enough for an average, and a missing value is never 0');
  assert.deepEqual([summary.checkins, summary.days, summary.withIntensity], [6, 3, 5]);
});

test('check-ins and days are counted separately, shares add up to 100, and ties are named together', () => {
  const rows = [
    checkin('2026-12-21', 'calm'), checkin('2026-12-21', 'calm'), checkin('2026-12-21', 'tense'),
    checkin('2026-12-22', 'tense'), checkin('2026-12-23', 'low'), checkin('2026-12-23', 'serene'),
  ];
  const summary = summarize(rows);
  assert.deepEqual([summary.checkins, summary.days], [6, 3]);
  assert.deepEqual(summary.moods.map(row => [row.mood, row.count, row.percent]),
    [['low', 1, 17], ['tense', 2, 33], ['calm', 2, 33], ['serene', 1, 17]], 'catalogue order, an unknown mood last and kept as it is');
  assert.equal(summary.moods.reduce((sum, row) => sum + row.percent, 0), 100);
  assert.deepEqual(summary.mostOften, { moods: ['tense', 'calm'], count: 2 });
  assert.deepEqual(shares([{ mood: 'low', count: 1 }, { mood: 'good', count: 1 }, { mood: 'calm', count: 1 }], 3), [34, 33, 33],
    'the point left over goes to the first mood in catalogue order');
  assert.deepEqual(shares([{ mood: 'calm', count: 2 }, { mood: 'low', count: 1 }], 3), [67, 33]);
  assert.equal(summarize(rows.slice(0, 2)).mostOften, null, 'fewer than 3 check-ins say nothing about “most often”');
  assert.deepEqual(summarize([]), { checkins: 0, days: 0, withIntensity: 0, moods: [], mostOften: null });
});

test('sentences state only what the counted check-ins show, in three languages', () => {
  const rows = [
    checkin('2026-12-21', 'calm', { intensity: 2 }), checkin('2026-12-21', 'calm', { intensity: 3 }), checkin('2026-12-22', 'calm', { intensity: 3 }),
    checkin('2026-12-22', 'tense'),
  ];
  const summary = summarize(rows);
  assert.deepEqual(sentences(summary, 'week', 'english'), [
    'You recorded 4 check-ins on 2 days this week.',
    'Calm came up most often this week: 3 of 4 check-ins.',
    'When you chose Calm, you rated it 2.7 of 5 on average (3 check-ins).',
  ]);
  assert.deepEqual(sentences(summarize([...rows, checkin('2026-12-23', 'tense'), checkin('2026-12-23', 'tense')]), 'month', 'english').slice(0, 2), [
    'You recorded 6 check-ins on 3 days this month.',
    'Tense and Calm came up most often this month, 3 each.',
  ]);
  assert.deepEqual(sentences(summary, 'days30', 'hinglish')[0], 'Pichhle 30 din mein aapne 2 din mein 4 check-in kiye.');
  assert.deepEqual(sentences(summary, 'year', 'hindi')[0], 'पिछले एक साल में आपने 2 दिनों में 4 चेक-इन किए।');
  assert.deepEqual(sentences(summarize([rows[0]]), 'week', 'english'), ['You recorded 1 check-in on 1 day this week.']);
  assert.deepEqual(sentences(summarize([]), 'week', 'english'), ['Your mood history will take shape as you check in.']);
  assert.equal(appearedLine(summary.moods[1], 4, 'english'), 'Calm appeared in 3 of your 4 check-ins.');
  const words = sentences(summary, 'week', 'english').join(' ');
  for (const banned of ['better', 'worse', 'trend', 'improv', 'score', 'streak', 'you are', 'you seem', 'dominant']) {
    assert.equal(words.toLowerCase().includes(banned), false, banned);
  }
});

test('weeks start on Monday, columns cover every day, and a month’s calendar shows each day’s latest mood with its count', () => {
  assert.deepEqual([weekStart('2026-12-24'), weekStart('2026-12-21'), weekStart('2026-12-27'), weekStart('2024-03-03')],
    ['2026-12-21', '2026-12-21', '2026-12-21', '2024-02-26']);
  assert.deepEqual(monthBounds('2024-02'), { from: '2024-02-01', to: '2024-02-29' });
  assert.deepEqual([addMonths('2026-12', 1), addMonths('2026-01', -1)], ['2027-01', '2025-12']);
  const rows = [checkin('2026-12-22', 'low', { recordedAt: '2026-12-22T08:00:00.000Z' }), checkin('2026-12-22', 'calm', { recordedAt: '2026-12-22T20:00:00.000Z' }),
    checkin('2026-12-24', 'great'), checkin('2026-11-30', 'sad')];
  const week = dayColumns(rows, '2026-12-21', '2026-12-27');
  assert.equal(week.length, 7);
  assert.deepEqual(week.map(column => [column.day.slice(8), column.checkins.length, column.latest?.mood ?? null]),
    [['21', 0, null], ['22', 2, 'calm'], ['23', 0, null], ['24', 1, 'great'], ['25', 0, null], ['26', 0, null], ['27', 0, null]]);
  assert.deepEqual(calendarMonth(rows, '2026-12'), {
    '2026-12-22': { mood: 'calm', count: 2, moods: ['low', 'calm'] },
    '2026-12-24': { mood: 'great', count: 1, moods: ['great'] },
  });
  assert.equal(dayColumns(rows, '2024-02-27', '2024-03-01').length, 4, 'leap days are days too');
});

test('reflection prompts and suggestions are fixed: chosen by date and mood, never by notes', () => {
  assert.equal(PROMPT_COUNT, 24);
  assert.equal(promptIndexFor('2026-12-24'), promptIndexFor('2026-12-24'));
  assert.notEqual(promptIndexFor('2026-12-24'), promptIndexFor('2026-12-25'));
  assert.equal(promptAt(0, 'english'), 'What felt meaningful today?');
  assert.equal(promptAt(24, 'hindi'), promptAt(0, 'hindi'));
  for (const id of moodIds) {
    assert.ok(suggestionsFor(id).length >= 2, id);
    assert.ok(COMPANION_HINTS[id], id);
    for (const item of suggestionsFor(id)) {
      if (item.search) assert.match(item.search, /^\?activity=(breathing|relaxation|ambient|gratitude|quiet|focus)$/, 'a link carries only the activity');
    }
  }
  assert.deepEqual(suggestionsFor('serene'), []);
});
