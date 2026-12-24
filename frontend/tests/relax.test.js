import test from 'node:test';
import assert from 'node:assert/strict';

const store = new Map();
Object.defineProperty(globalThis, 'localStorage', { configurable: true, value: {
  getItem: key => (store.has(key) ? store.get(key) : null),
  setItem: (key, value) => store.set(key, String(value)),
  removeItem: key => store.delete(key),
  clear: () => store.clear(),
} });

const { breathAt, clock, dueAt, elapsedAt, phaseName, remainingAt, spoken, stepAt, timeline } = await import('../src/lib/relax/timer.js');
const { forgetIntention, intentionFor, keepOnlyIntention, markSeen, readRelaxLocal, relaxErrorText, relaxSignals, saveIntention, saveReflection, seenLine } = await import('../src/lib/relax/session.js');
const { contentLanguage, inLanguage, activities, sounds } = await import('../src/lib/relax/catalog.js');
const { readFileSync } = await import('node:fs');
const catalog = JSON.parse(readFileSync(new URL('./relaxCatalog.json', import.meta.url), 'utf8'));

const running = (fields = {}) => ({ status: 'running', phase_ms: 300_000, elapsed_ms: 60_000, ...fields });

test('the countdown counts on from when the server answered, on this device’s clock, and stops at zero', () => {
  const session = running();
  assert.equal(elapsedAt(session, 1_000, 1_000), 60_000);
  assert.equal(elapsedAt(session, 1_000, 31_000), 90_000);
  assert.equal(remainingAt(session, 1_000, 31_000), 210_000);
  assert.equal(remainingAt(session, 1_000, 10_000_000), 0, 'never below zero');
  assert.equal(elapsedAt(session, 1_000, 10_000_000), 300_000);
  assert.equal(dueAt(session, 1_000), 241_000);
});

test('a paused or waiting session doesn’t move, and an untimed one has no countdown', () => {
  const paused = running({ status: 'paused' });
  assert.equal(remainingAt(paused, 0, 999_999), 240_000);
  assert.equal(dueAt(paused, 0), null);
  assert.equal(dueAt(running({ status: 'waiting' }), 0), null);
  const untimed = { status: 'running', phase_ms: null, elapsed_ms: 0 };
  assert.equal(remainingAt(untimed, 0, 50_000), null);
  assert.equal(dueAt(untimed, 0), null);
  assert.equal(elapsedAt(null, 0, 0), 0);
});

test('a wrong device clock makes no difference, because only the time since the answer counts', () => {
  const session = running();
  const fast = 5 * 3_600_000;
  assert.equal(remainingAt(session, 1_000 + fast, 31_000 + fast), remainingAt(session, 1_000, 31_000));
});

test('times read the way people say them', () => {
  assert.equal(clock(0), '00:00');
  assert.equal(clock(1), '00:01', 'part of a second still shows as a second left');
  assert.equal(clock(65_000), '01:05');
  assert.equal(clock(3_725_000), '1:02:05');
  assert.equal(spoken(45_000), '45 sec');
  assert.equal(spoken(25 * 60_000), '25 min');
  assert.equal(spoken(65 * 60_000), '1 hr 5 min');
  assert.equal(spoken(120 * 60_000), '2 hr');
});

test('breathing follows the timer: in for the inhale, out for the exhale, with the circle growing then shrinking', () => {
  assert.equal(breathAt(0, 4, 6).phase, 'in');
  assert.equal(breathAt(3_999, 4, 6).phase, 'in');
  assert.equal(breathAt(4_000, 4, 6).phase, 'out');
  assert.equal(breathAt(9_999, 4, 6).phase, 'out');
  assert.equal(breathAt(10_000, 4, 6).phase, 'in');
  assert.equal(breathAt(10_000, 4, 6).breaths, 1);
  assert.equal(breathAt(0, 4, 6).scale, 0.6);
  assert.ok(Math.abs(breathAt(4_000, 4, 6).scale - 1) < 1e-9);
  assert.ok(breathAt(2_000, 4, 6).scale > 0.6 && breathAt(2_000, 4, 6).scale < 1);
  assert.equal(breathAt(1_000, 4, 6).secondsLeft, 3);
  assert.equal(breathAt(4_500, 4, 6).secondsLeft, 6);
});

test('relaxation steps follow the script’s timeline at every length, and a skip only moves forward', () => {
  const script = catalog.scripts[0];
  for (const minutes of [3, 5, 10]) {
    const times = timeline(script, minutes);
    assert.equal(times[0], 0);
    assert.equal(times.length, script.steps.length);
    assert.ok(times.at(-1) < minutes * 60);
  }
  const times = timeline(script, 5);
  assert.equal(stepAt(times, 0), 0);
  assert.equal(stepAt(times, 31_000), 1);
  assert.equal(stepAt(times, 31_000, 4), 4, 'skipped ahead');
  assert.equal(stepAt(times, 200_000, 1), 6, 'a skip never moves back');
  assert.equal(stepAt(times, 0, 99), script.steps.length - 1);
});

test('Study Together names each phase', () => {
  assert.equal(phaseName({ phase: 'focus', round: 2 }, 4), 'Focus · round 2 of 4');
  assert.equal(phaseName({ phase: 'short_break', round: 2 }, 4), 'Short break');
  assert.equal(phaseName({ phase: 'long_break', round: 4 }, 4), 'Long break');
  assert.equal(phaseName(null, 4), '');
});

test('a reflection saved twice is one diary entry, kept as a gratitude note with its day and tags', () => {
  store.clear();
  const first = saveReflection('acct', { entryId: 'e1', prompt: 'What made you smile?', body: '  A warm cup of tea.  ', now: new Date(2026, 11, 23, 21) });
  // Kept exactly as written, spaces included (approved 24 December 2026; it used to be trimmed).
  assert.deepEqual({ ...first, updatedAt: 0, createdAt: 0 }, { id: 'e1', title: 'What made you smile?', body: '  A warm cup of tea.  ', day: '2026-12-23', mood: '', tags: ['gratitude'], createdAt: 0, updatedAt: 0, uploadedAt: null, location: 'device' });
  assert.equal(JSON.parse(store.get('saathi_diary:acct'))[0].body, '  A warm cup of tea.  ');
  saveReflection('acct', { entryId: 'e1', prompt: 'Another prompt', body: 'Tea and a call.', now: new Date(2026, 11, 24, 1) });
  const entries = JSON.parse(store.get('saathi_diary:acct'));
  assert.equal(entries.length, 1);
  assert.equal(entries[0].body, 'Tea and a call.');
  assert.equal(entries[0].day, '2026-12-23', 'keeps the day it was first written');
  assert.equal(entries[0].title, 'What made you smile?');
  saveReflection('acct', { entryId: 'e2', prompt: 'Q', body: 'Another evening.' });
  assert.equal(JSON.parse(store.get('saathi_diary:acct')).length, 2, 'a new reflection is a new entry');
  assert.equal(store.has('saathi_diary:someone-else'), false);
});

test('a reflection saved over an entry edited in My Diary keeps that entry’s title, mood and tags', () => {
  store.clear();
  store.set('saathi_diary:acct', JSON.stringify([{ id: 'e1', title: 'Sunday', body: 'old', day: '2026-12-20', mood: 'good', tags: ['family'], updatedAt: 1 }]));
  saveReflection('acct', { entryId: 'e1', prompt: 'Q', body: 'new' });
  const [entry] = JSON.parse(store.get('saathi_diary:acct'));
  assert.deepEqual([entry.title, entry.mood, entry.tags, entry.body], ['Sunday', 'good', ['family', 'gratitude'], 'new']);
});

test('focus intentions stay in this browser per account and session, and only until their session is over', () => {
  store.clear();
  assert.equal(saveIntention('acct', 's1', '  Chapter 4  '), true);
  assert.equal(intentionFor('acct', 's1'), 'Chapter 4');
  assert.equal(intentionFor('other', 's1'), '');
  saveIntention('acct', 's1', '');
  assert.equal(intentionFor('acct', 's1'), '');
  saveIntention('acct', 's1', 'one');
  saveIntention('acct', 's2', 'two');
  saveIntention('other', 's1', 'theirs');
  forgetIntention('acct', 's1');
  assert.equal(intentionFor('acct', 's1'), '');
  assert.equal(intentionFor('acct', 's2'), 'two');
  assert.equal(intentionFor('other', 's1'), 'theirs', 'another account’s intention is never touched');
  saveIntention('acct', 's3', 'three');
  keepOnlyIntention('acct', 's3');
  assert.deepEqual(readRelaxLocal('acct').intentions, { s3: 'three' });
  keepOnlyIntention('acct', null);
  assert.deepEqual(readRelaxLocal('acct').intentions, {}, 'nothing is kept once no session is open');
  assert.equal(intentionFor('other', 's1'), 'theirs');
  forgetIntention('acct', 'missing');
  assert.equal(readRelaxLocal('acct').volume, 0.6);
  assert.equal(saveIntention('acct', 's1', 'too late'), false, 'a save that was waiting when its session ended is dropped');
  assert.equal(intentionFor('acct', 's1'), '');
  assert.equal(saveIntention('other', 's9', 'fine'), true);
});

test('seen lines stay in this browser per account and session, and only the latest few are kept', () => {
  store.clear();
  for (let index = 0; index < 15; index += 1) markSeen('acct', `s${index}`, 1);
  assert.equal(Object.keys(readRelaxLocal('acct').seen).length, 10);
  assert.equal(seenLine('acct', 's14', 1), true);
  assert.equal(seenLine('acct', 's0', 1), false);
  assert.equal(seenLine('acct', 's1', 1), false);
  markSeen('acct', 's1', 2);
  assert.equal(seenLine('acct', 's1', 1), true);
  assert.equal(seenLine('acct', 's1', 3), false);
  assert.equal(readRelaxLocal('acct').volume, 0.6);
});

test('a notice from another tab names only the session, and notices for other accounts or from this tab are ignored', async () => {
  const heard = [];
  const mine = relaxSignals('acct', notice => heard.push(notice));
  const otherTab = new BroadcastChannel('saathi-relax:acct');
  try {
    mine.notify('s1');
    otherTab.postMessage({ account: 'someone-else', kind: 'session', session: 's1' });
    otherTab.postMessage({ account: 'acct', kind: 'session', session: 's2' });
    otherTab.postMessage({ account: 'acct', kind: 'audio' });
    otherTab.postMessage({ account: 'acct', kind: 'session', session: 42 });
    await new Promise(resolve => setTimeout(resolve, 50));
    assert.deepEqual(heard, [{ kind: 'session', session: 's2' }, { kind: 'audio' }, { kind: 'session', session: null }]);
  } finally {
    mine.close();
    otherTab.close();
  }
  const none = relaxSignals('', () => {});
  none.notify('x');
  none.close();
});

test('errors are explained in plain words', () => {
  assert.equal(relaxErrorText({ code: 'session_open' }), 'Another Relax Together session is still open. Resume it or end it first.');
  assert.equal(relaxErrorText({ status: 429 }), 'Too many changes at once. Please wait a moment.');
  assert.match(relaxErrorText(new TypeError('Failed to fetch')), /offline/);
  assert.equal(relaxErrorText({ message: 'Something specific' }), 'Something specific');
});

test('the page’s activities, sounds and languages match the server’s catalogue', () => {
  assert.deepEqual(activities.map(item => item.id), catalog.activities.map(item => item.id));
  assert.deepEqual(sounds.map(item => item.id), catalog.sounds);
  assert.equal(contentLanguage('hindi'), 'hindi');
  assert.equal(contentLanguage('tamil'), 'english');
  assert.equal(inLanguage({ english: 'Hi' }, 'hindi'), null, 'no silent fallback');
  for (const cue of Object.values(catalog.cues)) assert.deepEqual(Object.keys(cue).sort(), ['english', 'hindi', 'hinglish']);
});

const { createAmbientPlayer, forgetLoops, gainFor, loopPoints } = await import('../src/lib/relax/audio.js');
const { deviceVoiceFor } = await import('../src/lib/relax/speech.js');

// Enough of Web Audio to see what the player asks for: sources, loop points, suspend and close.
function fakeAudio({ duration = 45 + 3080 / 44_100 } = {}) {
  const made = [];
  class Context {
    constructor() { Object.assign(this, { state: 'running', currentTime: 0, destination: {}, sources: [], closed: false }); made.push(this); }
    createGain() {
      return { gain: { value: 0, cancelScheduledValues() {}, setValueAtTime(value) { this.value = value; }, linearRampToValueAtTime(value) { this.value = value; } },
        connect() {}, disconnect() {} };
    }
    createBufferSource() {
      const source = { started: null, stopped: false, connected: false, connect() { this.connected = true; }, disconnect() { this.connected = false; },
        start(when, offset) { this.started = offset; }, stop() { this.stopped = true; } };
      this.sources.push(source);
      return source;
    }
    decodeAudioData() { return Promise.resolve({ duration }); }
    resume() { this.state = 'running'; return Promise.resolve(); }
    suspend() { this.state = 'suspended'; return Promise.resolve(); }
    close() { this.closed = true; this.state = 'closed'; return Promise.resolve(); }
  }
  return { Context, made };
}

const rain = sounds.find(sound => sound.id === 'rain');
const ocean = sounds.find(sound => sound.id === 'ocean');

test('a loop plays exactly the sound, whether or not the decoder kept the encoder’s lead-in', () => {
  const lead = 2112 / 44_100;
  assert.deepEqual(loopPoints(45 + 3080 / 44_100, rain), { start: lead, end: lead + 45 });
  assert.deepEqual(loopPoints(45, rain), { start: 0, end: 45 });
  assert.equal(gainFor(0.5, false), 0.25, 'half the slider is about half as loud');
  assert.equal(gainFor(0.8, true), 0);
  assert.equal(gainFor(3, false), 1);
});

test('the ambient player makes no sound until asked, and loads each loop once', async () => {
  forgetLoops();
  const { Context, made } = fakeAudio();
  const loads = [];
  const states = [];
  const player = createAmbientPlayer({ AudioContextClass: Context, load: async file => { loads.push(file); return new ArrayBuffer(8); },
    onChange: ({ state }) => states.push(state) });
  assert.equal(made.length, 0, 'no audio context before Play');
  await player.play(rain);
  const [context] = made;
  const [source] = context.sources;
  assert.equal(player.state, 'playing');
  assert.equal(source.loop, true);
  assert.equal(source.started, source.loopStart);
  assert.ok(Math.abs(source.loopEnd - source.loopStart - 45) < 1e-9);
  await player.play(rain);
  assert.equal(context.sources.length, 1, 'pressing Play again starts nothing new');
  await player.pause();
  assert.equal(context.state, 'suspended');
  await player.play(rain);
  assert.equal(player.state, 'playing');
  assert.equal(context.sources.length, 1, 'resuming continues the same loop');
  await player.play(ocean);
  assert.equal(source.stopped, true, 'switching sounds stops the last one');
  assert.equal(context.sources.length, 2);
  player.stop();
  assert.equal(context.sources[1].stopped, true);
  await player.play(rain);
  assert.deepEqual(loads, ['/audio/relax/rain.m4a', '/audio/relax/ocean.m4a'], 'a loop already decoded is not downloaded again');
  player.destroy();
  assert.equal(context.closed, true);
  assert.deepEqual(states, ['loading', 'playing', 'paused', 'playing', 'loading', 'playing', 'idle', 'loading', 'playing', 'idle']);
});

test('a loop that fails to load reports it, and a sound chosen while another loads wins', async () => {
  forgetLoops();
  const { Context, made } = fakeAudio();
  let release;
  const slow = new Promise(resolve => { release = resolve; });
  const player = createAmbientPlayer({ AudioContextClass: Context,
    load: file => (file.includes('rain') ? slow : file.includes('wind') ? Promise.reject(new Error('404')) : Promise.resolve(new ArrayBuffer(8))) });
  const first = player.play(rain);
  await player.play(ocean);
  release(new ArrayBuffer(8));
  await first;
  assert.equal(player.sound.id, 'ocean');
  assert.equal(made[0].sources.length, 1, 'the slow rain never started');
  await player.play(sounds.find(sound => sound.id === 'wind'));
  assert.equal(player.state, 'error');
  player.destroy();
});

test('the device voice is the one for the language, and Hindi is never read by an English voice', () => {
  const own = voice => ({ ...voice, localService: true });
  const voices = [own({ lang: 'en-US', name: 'US' }), own({ lang: 'en-IN', name: 'India' }), own({ lang: 'fr-FR', name: 'French' })];
  assert.equal(deviceVoiceFor('english', voices).name, 'India');
  assert.equal(deviceVoiceFor('hinglish', voices).name, 'India');
  assert.equal(deviceVoiceFor('hindi', voices), null);
  assert.equal(deviceVoiceFor('hindi', [...voices, own({ lang: 'hi-IN', name: 'Hindi' })]).name, 'Hindi');
  assert.equal(deviceVoiceFor('english', [own({ lang: 'en-GB', name: 'UK' })]).name, 'UK');
  assert.equal(deviceVoiceFor('english', []), null);
});

test('only voices that run on the device are used, never an online voice, even as a fallback', () => {
  const online = { lang: 'en-IN', name: 'Online India', localService: false };
  const device = { lang: 'en-US', name: 'Device US', localService: true };
  assert.equal(deviceVoiceFor('english', [online, device]).name, 'Device US', 'a device voice beats a better-matched online one');
  assert.equal(deviceVoiceFor('english', [online]), null);
  assert.equal(deviceVoiceFor('hindi', [{ lang: 'hi-IN', name: 'Online Hindi', localService: false }, device]), null);
  assert.equal(deviceVoiceFor('english', [{ lang: 'en-IN', name: 'Unknown' }]), null, 'a voice that does not say where it runs is not trusted');
});

test('the page’s sounds are the committed loops, with the lengths and lead-in the manifest records', () => {
  const manifest = JSON.parse(readFileSync(new URL('../public/audio/relax/manifest.json', import.meta.url), 'utf8'));
  assert.deepEqual(sounds.map(sound => [sound.id, sound.seconds, sound.priming, sound.file]),
    manifest.sounds.map(entry => [entry.id, entry.seconds, entry.priming, `/audio/relax/${entry.file}`]));
  for (const entry of manifest.sounds) {
    assert.equal(entry.origin, 'synthesized');
    assert.equal(entry.checks.passed, true);
  }
});

test('a daily allowance explains itself rather than looking like too many clicks', () => {
  assert.equal(relaxErrorText({ status: 429, code: 'usage_limit_reached', message: "You've used today's story allowance." }), "You've used today's story allowance.");
  assert.equal(relaxErrorText({ status: 429, code: 'rate_limited' }), 'Too many changes at once. Please wait a moment.');
});
