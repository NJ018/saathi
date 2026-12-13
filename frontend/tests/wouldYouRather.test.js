import test from 'node:test';
import assert from 'node:assert/strict';
import { CHOICE_CATEGORIES, agreementText, categoryName, choiceSummary, countsText, due, line, lineDelay, paced, playedText, results,
  roundStatus, talkFailure, thinking } from '../src/lib/games/wouldYouRather.js';

const players = [{ seat: 0, key: 'you', name: 'Dev' }, { seat: 1, key: 'papa', name: 'Papa' }, { seat: 2, key: 'maa', name: 'Maa' }];
const counts = (fields = {}) => ({ rounds: 0, answered: 0, skipped: 0, custom: 0, talk: 0, agreed: 0, split: 0, ...fields });
const voter = (seat, status = 'thinking', canRetry = false) => ({ seat, status, can_retry: canRetry });

function match(round, fields = {}) {
  return { status: 'active', position: { round: round && { number: 1, mode: 'everyone', source: 'bank', by: 1, to: null,
    question: { text: 'Tea or coffee?', category: 'lifestyle_everyday', options: ['Tea', 'Coffee'] }, user_votes: true, my_choice: null,
    phase: 'voting', revealed: false, result: null, serious: false, voters: [voter(1), voter(2)], steps: [], stuck: false, tally: null,
    choices: [], ...round }, moves: [], events: [], counts: counts() }, ...fields };
}

test('categories start with Surprise Me and mark the ones only for one companion', () => {
  assert.equal(CHOICE_CATEGORIES[0].key, 'mixed');
  assert.deepEqual(CHOICE_CATEGORIES.filter(category => category.alone).map(category => category.key), ['love_romance', 'impossible_choices']);
  assert.equal(CHOICE_CATEGORIES.length, 15);
  assert.equal(categoryName('family_parents'), 'Family & parents');
  assert.equal(categoryName('nonsense'), '');
});

test('the page asks for choices while any is still to come, and for a line only while one can be tried', () => {
  assert.equal(due(match({})), true);
  assert.equal(due(match({ voters: [voter(1, 'ready'), voter(2, 'failed', true)] })), false, 'a failed choice waits for Try again');
  assert.equal(due(match({}, { status: 'paused' })), false);
  assert.equal(due(match({ phase: 'replies', steps: [{ speaker: 2, role: 'react' }] })), true);
  assert.equal(due(match({ phase: 'replies', steps: [{ speaker: 2, role: 'react' }], stuck: true })), false);
  assert.equal(due(match({ phase: 'open' })), false);
  assert.equal(due(match(null)), false);
});

test('the thinking line names whoever is still choosing, then whoever speaks next', () => {
  assert.equal(thinking(match({}), players), 'Papa and Maa are choosing…');
  assert.equal(thinking(match({ voters: [voter(1, 'ready'), voter(2)] }), players), 'Maa is choosing…');
  assert.equal(thinking(match({ phase: 'replies', steps: [{ speaker: 2, role: 'react' }] }), players), 'Maa is reacting…');
  assert.equal(thinking(match({ phase: 'replies', steps: [{ speaker: 1, role: 'reply' }] }), players), 'Papa is replying…');
});

test('the status says what the user can do, and never who is ahead', () => {
  assert.equal(roundStatus(match(null), players).title, 'Ready when you are');
  assert.deepEqual(roundStatus(match({}), players), { title: 'Your choice', detail: 'Pick one. Nobody’s choice shows until everyone has chosen.' });
  assert.deepEqual(roundStatus(match({ my_choice: 'A' }), players), { title: 'Waiting for everyone', detail: 'Papa and Maa are choosing…' });
  assert.equal(roundStatus(match({ my_choice: 'A', voters: [voter(1, 'ready'), voter(2, 'failed', true)] }), players).detail,
    'Maa couldn’t choose. Try again, or go on without them.');
  assert.equal(roundStatus(match({ mode: 'ask', to: 1, user_votes: false, voters: [voter(1)] }), players).title, 'Papa is choosing');
  assert.equal(roundStatus(match({ phase: 'open', result: 'skipped' }), players).title, 'Skipped');
  assert.match(roundStatus(match({ phase: 'replies', revealed: true, steps: [{ speaker: 1, role: 'react' }], stuck: true }), players).detail,
    /all the replies this round can have/);
  assert.equal(roundStatus(match({}, { status: 'paused' }), players).title, 'Paused');
  assert.equal(roundStatus(match({}, { status: 'completed' }), players).title, 'Game over');
});

test('each line is attributed and tagged, and a choice says which side it took', () => {
  const question = line({ seq: 1, round: 1, speaker: 1, type: 'question', text: 'Tea or coffee?', options: ['Tea', 'Coffee'],
    category: 'lifestyle_everyday', source: 'bank', mode: 'everyone', to: ['everyone'] }, players);
  assert.deepEqual([question.name, question.question, question.tag, question.options], ['Papa', true, 'Lifestyle & everyday', ['Tea', 'Coffee']]);
  const asked = line({ seq: 2, round: 2, speaker: 0, type: 'question', text: 'Chai or coffee?', options: ['Chai', 'Coffee'],
    source: 'custom', mode: 'ask', to: [2] }, players);
  assert.deepEqual([asked.name, asked.tag], ['You', 'Asked Maa']);
  const mine = line({ seq: 3, round: 1, speaker: 0, type: 'choice', text: '', option: 'B', picked: 'Coffee' }, players);
  assert.deepEqual([mine.text, mine.tag], ['B: Coffee', 'Chose B']);
  const papa = line({ seq: 4, round: 1, speaker: 1, type: 'vote', text: 'Chai, always.', option: 'A', picked: 'Tea' }, players);
  assert.deepEqual([papa.text, papa.tag, papa.picked], ['Chai, always.', 'Chose A', 'Tea']);
  assert.deepEqual(line({ seq: 5, round: 1, speaker: 2, type: 'vote', text: '', option: null, unavailable: true }, players).tag, 'Couldn’t choose');
  assert.deepEqual(line({ seq: 6, round: 1, speaker: 0, type: 'choice', text: '', option: null }, players).text, 'Passed on this one.');
  assert.equal(line({ seq: 7, round: 1, speaker: 0, type: 'message', text: 'Really?', to: ['everyone'] }, players).tag, 'To everyone');
  assert.equal(line({ seq: 8, round: 1, speaker: 2, type: 'reaction', text: 'Haan ji.', to: [0] }, players).tag, '');
});

test('results show the shares as they are, with who chose each side, only after the reveal', () => {
  assert.deepEqual(results(match({}).position.round), []);
  const revealed = match({ revealed: true, phase: 'open', tally: { A: 2, B: 1, total: 3, percent: { A: 67, B: 33 } },
    choices: [{ seat: 0, option: 'B' }, { seat: 1, option: 'A', status: 'chose' }, { seat: 2, option: 'A', status: 'chose' }] });
  assert.deepEqual(results(revealed.position.round), [
    { letter: 'A', text: 'Tea', count: 2, percent: 67, seats: [1, 2] },
    { letter: 'B', text: 'Coffee', count: 1, percent: 33, seats: [0] }]);
});

test('counts and agreement read as plain game statistics', () => {
  assert.equal(countsText(counts()), 'no questions played');
  assert.equal(countsText(counts({ rounds: 3, answered: 2, skipped: 1 })), '3 questions, 2 answered and 1 skipped');
  assert.equal(playedText(counts({ rounds: 1 })), 'none answered');
  assert.equal(agreementText(counts()), '');
  assert.equal(agreementText(counts({ agreed: 1, split: 2 })), 'Everyone chose the same side once and the table split 2 times.');
  assert.equal(agreementText(counts({ split: 1 })), 'The table split once.');
});

test('a history row says where the game got to', () => {
  const item = (status, round, fields = {}) => ({ status, position: { round, counts: counts(fields) } });
  assert.deepEqual(choiceSummary(item('active', 0)), { status: 'Not started', played: 'no questions played' });
  assert.deepEqual(choiceSummary(item('paused', 4, { rounds: 4, answered: 3 })), { status: 'Paused on question 4', played: '4 questions, 3 answered' });
  assert.equal(choiceSummary(item('completed', 2)).status, 'Finished');
  assert.equal(choiceSummary(item('abandoned', 2)).status, 'Ended early');
});

test('failures that explain themselves are shown as the server wrote them', () => {
  const error = Object.assign(new Error('There are no questions in that category for this table. Choose another one.'), { code: 'no_questions' });
  assert.equal(talkFailure(error), error.message);
});

test('a companion’s words wait their turn; questions, the user’s lines and a companion with nothing to say don’t', () => {
  assert.equal(paced({ seq: 3, speaker: 1, type: 'vote', text: 'Papa picks A.' }), true);
  assert.equal(paced({ seq: 6, speaker: 2, type: 'reaction', text: 'Haha, pata tha!' }), true);
  assert.equal(paced({ seq: 1, speaker: 1, type: 'question', text: 'Chai or coffee?' }), false);
  assert.equal(paced({ seq: 2, speaker: 0, type: 'choice', text: '' }), false);
  assert.equal(paced({ seq: 7, speaker: 0, type: 'message', text: 'Sach mein?' }), false);
  assert.equal(paced({ seq: 4, speaker: 2, type: 'vote', text: '', unavailable: true }), false);
});

test('the pause before a companion line is 2 to 5 seconds and differs from line to line', () => {
  const delays = Array.from({ length: 40 }, (_, index) => lineDelay(index + 1));
  assert.ok(delays.every(ms => ms >= 2000 && ms <= 5000));
  assert.ok(new Set(delays).size > 30);
  assert.ok(Math.min(...delays) < 2300 && Math.max(...delays) > 4700, 'spread across the range');
  assert.equal(lineDelay(7), lineDelay(7), 'the same line always waits the same');
});
