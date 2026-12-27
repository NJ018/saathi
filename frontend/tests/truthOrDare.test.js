import test from 'node:test';
import assert from 'node:assert/strict';
import { article, countsText, durationText, kindName, line, lineDue, talkFailure, thinking, truthSummary, turnStatus }
  from '../src/lib/games/truthOrDare.js';

const players = [{ seat: 0, key: 'you', name: 'Dev' }, { seat: 1, key: 'papa', name: 'Papa' }, { seat: 2, key: 'maa', name: 'Maa' }];
const counts = (fields = {}) => ({ turns: 0, truths: 0, dares: 0, skipped: 0, talk: 0, ...fields });

function match(turn, fields = {}) {
  return { status: 'active', position: { turn: turn && { number: 1, active: 1, asker: 0, kind: 'dare', source: 'user', involved: [],
    result: null, phase: 'replies', steps: [], stuck: false, ...turn }, moves: [], events: [], counts: counts() }, ...fields };
}

test('kinds read naturally', () => {
  assert.equal(kindName('truth'), 'Truth');
  assert.equal(kindName(null), '');
  assert.equal(article('dare'), 'a dare');
  assert.equal(article(undefined), 'a challenge');
});

test('a line is asked for only while one is planned and can still be tried', () => {
  const step = { speaker: 1, role: 'perform', optional: false };
  assert.equal(lineDue(match({ steps: [step] })), true);
  assert.equal(lineDue(match({ steps: [step], stuck: true })), false);
  assert.equal(lineDue(match({ steps: [step] }, { status: 'paused' })), false);
  assert.equal(lineDue(match({ steps: [] })), false);
  assert.equal(lineDue(match(null)), false);
});

test('each speaker gets their own thinking line', () => {
  assert.equal(thinking(match({ steps: [{ speaker: 1, role: 'perform' }] }), players), 'Papa is taking the dare…');
  assert.equal(thinking(match({ kind: 'truth', steps: [{ speaker: 1, role: 'perform' }] }), players), 'Papa is answering…');
  assert.equal(thinking(match({ steps: [{ speaker: 2, role: 'react' }] }), players), 'Maa is replying…');
  assert.equal(thinking(match({ steps: [{ speaker: 2, role: 'ask' }] }), players), 'Maa is writing a dare for Papa…');
  assert.equal(thinking(match({ active: 0, steps: [{ speaker: 2, role: 'ask' }] }), players), 'Maa is writing a dare for you…');
});

test('the status says whose turn it is and what can happen, never a score', () => {
  assert.deepEqual(turnStatus(match(null), players).title, 'Ready when you are');
  assert.deepEqual(turnStatus(match({ active: 0, phase: 'choose' }), players), { title: 'Your turn', detail: 'Truth or dare? You can skip without a reason.' });
  assert.equal(turnStatus(match({ phase: 'challenge' }), players).detail, 'Papa picked Dare. Write one, or let someone else ask.');
  assert.equal(turnStatus(match({ active: 0, asker: 2, kind: 'truth', phase: 'respond' }), players).detail, 'Maa asked you a truth. Answer, or skip it.');
  assert.equal(turnStatus(match({ steps: [{ speaker: 1, role: 'perform' }] }), players).detail, 'Papa is taking the dare…');
  assert.match(turnStatus(match({ steps: [{ speaker: 1, role: 'perform' }], stuck: true }), players).detail, /Skip ahead/);
  assert.equal(turnStatus(match({ phase: 'open', result: 'skipped' }), players).title, 'Skipped');
  assert.equal(turnStatus(match({ phase: 'open', result: 'done' }), players).detail, 'Start the next turn when you’re ready.');
  assert.equal(turnStatus(match({}, { status: 'completed' }), players).title, 'Game over');
});

test('conversation lines carry the speaker, a tag, and the prompt apart from its intro', () => {
  const challenge = line({ seq: 4, turn: 2, speaker: 1, type: 'challenge', text: 'What made you laugh today?', kind: 'truth', to: [0],
    intro: 'Chalo, ek Truth.' }, players);
  assert.deepEqual(challenge, { id: 4, speaker: 1, name: 'Papa', you: false, intro: 'Chalo, ek Truth.', text: 'What made you laugh today?',
    tag: 'Truth for you', challenge: true, crisis: false });
  assert.equal(line({ seq: 5, turn: 3, speaker: 0, type: 'turn', text: '' }, players).text, 'Turn 3 · Your turn');
  assert.equal(line({ seq: 6, turn: 3, speaker: 0, type: 'message', text: 'Hi all', to: ['everyone'] }, players).tag, 'To everyone');
  assert.equal(line({ seq: 7, turn: 3, speaker: 2, type: 'reply', text: 'Hello', crisis: true }, players).crisis, true);
});

test('counts and time read as a sentence', () => {
  assert.equal(countsText(counts()), 'no turns played');
  assert.equal(countsText(counts({ truths: 1 })), '1 truth');
  assert.equal(countsText(counts({ truths: 3, dares: 1, skipped: 2 })), '3 truths, 1 dare and 2 skipped');
  assert.equal(durationText(null), '');
  assert.equal(durationText(30), 'under a minute');
  assert.equal(durationText(80), 'about a minute');
  assert.equal(durationText(600), 'about 10 minutes');
});

test('history rows say where the game got to and what was played', () => {
  const item = (status, turn) => ({ status, position: { turn, counts: counts({ truths: 2, dares: 1 }) } });
  assert.deepEqual(truthSummary(item('completed', 3)), { status: 'Finished', played: '2 truths and 1 dare' });
  assert.equal(truthSummary(item('paused', 4)).status, 'Paused on turn 4');
  assert.equal(truthSummary(item('active', 0)).status, 'Not started');
  assert.equal(truthSummary(item('abandoned', 2)).status, 'Ended early');
});

test('failures that explain themselves keep their own words', () => {
  assert.equal(talkFailure({ status: 503, code: 'companion_unavailable', message: 'They couldn’t answer just now.' }), 'They couldn’t answer just now.');
  assert.equal(talkFailure({ status: 500, code: 'internal_error', message: 'x' }), 'JoySide AI couldn’t save that just now. Try again.');
  assert.equal(talkFailure({ name: 'TypeError' }), 'Couldn’t reach JoySide AI. Check your connection and try again.');
});
