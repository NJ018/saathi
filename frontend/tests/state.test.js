import test from 'node:test';
import assert from 'node:assert/strict';
import { buildCompanionList, formatChatTimestamp, formatDuration, indexCharacters, loadChats, loadPreferences, readStored, writeStored } from '../src/lib/state.js';
import { personas, profile } from './fixtures.js';
import { greetingFor, localDay } from '../src/lib/home.js';

test('Home uses local hours for greetings and the local calendar day for check-ins', () => {
  const at = hour => new Date(2026, 11, 8, hour);
  assert.deepEqual(greetingFor(at(5)), { text: 'Good morning', icon: 'sun' });
  assert.equal(greetingFor(at(11)).text, 'Good morning');
  assert.equal(greetingFor(at(12)).text, 'Good afternoon');
  assert.equal(greetingFor(at(16)).text, 'Good afternoon');
  assert.deepEqual(greetingFor(at(17)), { text: 'Good evening', icon: 'moon' });
  assert.equal(localDay(at(0)), '2026-12-08');
});

function storage(values = {}) { return { getItem: key => values[key] ?? null, setItem: (key, value) => { values[key] = value; } }; }

test('corrupted or unavailable storage does not prevent startup', () => {
  assert.deepEqual(loadChats(storage({ saathi_chats: '{bad json' })), []);
  assert.deepEqual(loadChats(storage({ saathi_chats: null })), []);
  const denied = { getItem() { throw new Error('blocked'); }, setItem() { throw new Error('full'); } };
  assert.equal(readStored('name', 'fallback', denied), 'fallback');
  assert.equal(writeStored('name', 'value', denied), false);
});

test('preferences validate stored values and preserve explicit opt-outs', () => {
  assert.deepEqual(loadPreferences(storage({ saathi_preferences: JSON.stringify({ voiceReplies: false, remember: false, saveDetails: true, speed: '1.15', loungeVoice: 'default', relaxReduceMotion: true, theme: 'system', gameSpeed: 'fast', partner: 'aditya' }) })), { voiceReplies: false, remember: false, saveDetails: false, speed: '1.15', loungeVoice: 'default', relaxReduceMotion: true, theme: 'system', gameSpeed: 'fast', partner: 'aditya', diaryDrafts: true, diaryAutosave: false, diaryPreviews: true, diaryCloud: false, diaryNewEntries: 'device', moodCloud: false, moodNewCheckins: 'device', favourites: [], homeChatPreviews: true, homeScrapbookDetails: false, reduceMotion: 'system' });
  assert.deepEqual(loadPreferences(storage({ saathi_preferences: JSON.stringify({ voiceReplies: 'no', speed: '9', relaxReduceMotion: 'yes', theme: 'automatic', gameSpeed: 'toString', partner: 1 }) })), { voiceReplies: true, remember: true, saveDetails: false, speed: '1', loungeVoice: 'companion', relaxReduceMotion: false, theme: 'light', gameSpeed: 'normal', partner: '', diaryDrafts: true, diaryAutosave: false, diaryPreviews: true, diaryCloud: false, diaryNewEntries: 'device', moodCloud: false, moodNewCheckins: 'device', favourites: [], homeChatPreviews: true, homeScrapbookDetails: false, reduceMotion: 'system' });
  const diary = loadPreferences(storage({ saathi_preferences: JSON.stringify({ diaryDrafts: false, diaryAutosave: true, diaryPreviews: false, diaryCloud: true, diaryNewEntries: 'cloud' }) }));
  assert.deepEqual([diary.diaryDrafts, diary.diaryAutosave, diary.diaryPreviews, diary.diaryCloud, diary.diaryNewEntries], [false, true, false, true, 'cloud']);
  const odd = loadPreferences(storage({ saathi_preferences: JSON.stringify({ diaryDrafts: 0, diaryAutosave: 'yes', diaryCloud: 1, diaryNewEntries: 'server' }) }));
  assert.deepEqual([odd.diaryDrafts, odd.diaryAutosave, odd.diaryCloud, odd.diaryNewEntries], [true, false, false, 'device'], 'only exact values change a diary preference');
  const mood = loadPreferences(storage({ saathi_preferences: JSON.stringify({ moodCloud: true, moodNewCheckins: 'cloud' }) }));
  assert.deepEqual([mood.moodCloud, mood.moodNewCheckins], [true, 'cloud']);
  const oddMood = loadPreferences(storage({ saathi_preferences: JSON.stringify({ moodCloud: 'yes', moodNewCheckins: 'server' }) }));
  assert.deepEqual([oddMood.moodCloud, oddMood.moodNewCheckins], [false, 'device'], 'only exact values change a mood preference');
  assert.equal(loadPreferences(storage({ saathi_preferences: JSON.stringify({ reduceMotion: 'reduce' }) })).reduceMotion, 'reduce');
  assert.equal(loadPreferences(storage({ saathi_preferences: JSON.stringify({ reduceMotion: true }) })).reduceMotion, 'system',
    'only "reduce" overrides the device setting');
});

test('invalid conversation records are discarded', () => {
  const records = [{ id: 'valid', personaKey: 'friend', messages: [{ from: 'me', text: 'Hello' }, null, { from: 'other', text: 'invalid' }] }, { id: 'bad', personaKey: null, messages: [] }];
  const loaded = loadChats(storage({ saathi_chats: JSON.stringify(records) }));
  assert.equal(loaded.length, 1);
  assert.deepEqual(loaded[0].messages, [{ from: 'me', text: 'Hello' }]);
});

test('catalog aliases keep old conversations under their default character', () => {
  const characters = indexCharacters(personas);
  assert.equal(characters.get('friend'), characters.get('aarav'));
  assert.equal(characters.get('meera').category.key, 'friend');
  assert.equal(characters.get('partner').key, 'kiara');
});

test('partner selection respects age, explicit preference, legacy history, then existing defaults', () => {
  const adult = { ...profile, gender: 'woman' };
  const savedPartner = [{ id: 'old-partner', personaKey: 'partner', updatedAt: 100, messages: [{ from: 'me', text: 'Hi Kiara' }] }];
  assert.equal(buildCompanionList(personas, adult, [], '').partnerKey, 'aditya');
  assert.equal(buildCompanionList(personas, profile, [], '').partnerKey, 'kiara');
  assert.equal(buildCompanionList(personas, adult, savedPartner, '').partnerKey, 'kiara');
  assert.equal(buildCompanionList(personas, adult, savedPartner, 'aditya').partnerKey, 'aditya');
  const minor = buildCompanionList(personas, { ...adult, age: 17 }, savedPartner, 'kiara');
  assert.equal(minor.partnerOptions.length, 0);
  assert.equal(minor.rows.length, 7);
});

test('the companion list groups legacy threads and ranks only actual messages above untouched companions', () => {
  const chats = [
    { id: 'archive', personaKey: 'aarav', updatedAt: 12, messages: [{ from: 'me', text: 'An earlier chat' }] },
    { id: 'legacy', personaKey: 'friend', updatedAt: 40, messages: [{ from: 'me', text: 'A long day' }, { from: 'bot', text: 'Tell me more', createdAt: 20 }, { from: 'system', text: 'Not a preview', createdAt: 40 }] },
    { id: 'voice', personaKey: 'meera', updatedAt: 22, messages: [{ from: 'me', text: 'A voice note', voice: true, createdAt: 22 }] },
    { id: 'only-greeting', personaKey: 'parent', updatedAt: 50, messages: [{ from: 'bot', text: 'Hello' }] },
  ];
  const { rows } = buildCompanionList(personas, profile, chats, 'kiara');
  assert.deepEqual(rows.map(row => row.character.key), ['meera', 'aarav', 'arjun', 'ananya', 'papa', 'maa', 'kabir', 'kiara']);
  assert.deepEqual(rows[1].threads.map(({ chat }) => chat.id), ['legacy', 'archive']);
  assert.equal(rows[1].lastMessage.text, 'Tell me more');
  assert.equal(rows[1].timestamp, 20);
  assert.equal(rows[5].lastMessage, undefined);
  assert.equal(rows[5].threads[0].chat.id, 'only-greeting');
});

test('chat times use the actual message day and handle missing or invalid dates', () => {
  const now = new Date(2026, 11, 8, 12);
  assert.equal(formatChatTimestamp(now, { dayOnly: true, now }), 'Today');
  assert.equal(formatChatTimestamp(new Date(2026, 11, 7, 16), { now }), 'Yesterday');
  assert.match(formatChatTimestamp(new Date(2025, 11, 8), { now }), /2025/);
  assert.equal(formatChatTimestamp(undefined), '');
  assert.equal(formatChatTimestamp('invalid'), '');
});

test('recording and playback timers handle unknown durations', () => {
  assert.equal(formatDuration(64.8), '01:04');
  for (const invalid of [Infinity, NaN, -3, 0]) assert.equal(formatDuration(invalid), '00:00');
});
