import test from 'node:test';
import assert from 'node:assert/strict';
import { ANSWERS, MODES, MYSTERY_CATEGORIES, categoryName, clueText, due, hostLine, line, lineDelay, mergeEvents, mysterySummary, paced,
  resultFacts, resultTitle, seatNote, talkFailure, thinking, turnStatus } from '../src/lib/games/twentyQuestions.js';

const players = [{ seat: 0, key: 'you', name: 'Dev' }, { seat: 1, key: 'aarav', name: 'Aarav' }, { seat: 2, key: 'meera', name: 'Meera' }];
const turn = (fields = {}) => ({ number: 1, seat: 1, phase: 'acting', status: 'thinking', can_retry: false, question: null, guess: null,
  steps: [], serious: false, ...fields });

function match(fields = {}, position = {}) {
  return { status: 'active', ...fields, position: { host: 0, order: [1, 2], mode: 'companions_guess', category: null, attempts: 0,
    max_attempts: 20, clues: 0, turn: turn(), owed: { kind: 'action', seat: 1 }, result: null, log: [], events: [], moves: ['skip', 'say', 'end'],
    ...position } };
}

test('three ways to play, sixteen categories with Any first, and four answers', () => {
  assert.deepEqual(MODES.map(mode => mode.key), ['companions_guess', 'guess_companion', 'group']);
  assert.equal(MYSTERY_CATEGORIES.length, 16);
  assert.equal(MYSTERY_CATEGORIES[0].key, 'any');
  assert.equal(categoryName('food_drinks'), 'Food & drinks');
  assert.equal(categoryName('any'), '', 'Any isn’t a category to show');
  assert.deepEqual(ANSWERS.map(answer => answer.name), ['Yes', 'No', 'Sometimes', 'Not sure']);
});

test('the page asks the server only while a companion owes something in an active game', () => {
  assert.equal(due(match()), true);
  assert.equal(due(match({}, { owed: null })), false);
  assert.equal(due(match({ status: 'paused' })), false);
  assert.equal(due(match({ status: 'completed' })), false);
});

test('the thinking line says what the companion is doing', () => {
  assert.equal(thinking(match(), players), 'Aarav is thinking of a question…');
  assert.equal(thinking(match({}, { owed: { kind: 'answer', seat: 2 } }), players), 'Meera is thinking about the answer…');
  assert.equal(thinking(match({}, { owed: { kind: 'line', seat: 2, role: 'react' } }), players), 'Meera is reacting…');
  assert.equal(thinking(match({}, { owed: null }), players), '');
});

test('the status says whose turn it is and what the user can do, never the threshold', () => {
  assert.equal(turnStatus(match({}, { turn: turn({ seat: 0, phase: 'secret' }), owed: null }), players).title, 'Choose your secret');
  assert.equal(turnStatus(match(), players).title, 'Aarav’s turn');
  assert.deepEqual(turnStatus(match({}, { turn: turn({ phase: 'answering', question: { text: 'Is it alive?', by: 1 } }), owed: null }), players),
    { title: 'Your answer', detail: 'Answer Yes, No, Sometimes or Not sure.' });
  assert.equal(turnStatus(match({}, { host: 1, order: [0, 2], turn: turn({ phase: 'answering' }), owed: { kind: 'answer', seat: 1 } }), players).title,
    'Aarav is answering');
  assert.match(turnStatus(match({}, { turn: turn({ phase: 'judging', guess: { text: 'Big fridge', by: 2 } }), owed: null }), players).detail,
    /Meera guessed “Big fridge”. Only you can say/);
  const failed = turnStatus(match({}, { turn: turn({ status: 'failed', can_retry: true }), owed: null }), players);
  assert.equal(failed.title, 'Hold on');
  assert.match(failed.detail, /Aarav couldn’t take their turn just now. Try again, or skip this turn. No attempt was used./);
  assert.equal(turnStatus(match({}, { host: 1, order: [0, 2], turn: turn({ seat: 0 }), owed: null }), players).title, 'Your turn');
  assert.equal(turnStatus(match({ status: 'paused' }), players).title, 'Paused');
  for (const status of Object.values(turnStatus(match(), players))) assert.doesNotMatch(status, /threshold|\b1[0-5]\b/);
});

test('a result is told as the team’s, with who solved it', () => {
  assert.deepEqual(resultTitle({ outcome: 'solved', solved_by: 2, attempts: 13 }, players), { title: 'Solved!', detail: 'Meera got it on attempt 13.' });
  assert.equal(resultTitle({ outcome: 'solved', solved_by: 0, attempts: 4 }, players).detail, 'You got it on attempt 4.');
  assert.equal(resultTitle({ outcome: 'unsolved' }, players).title, 'Not solved this time');
  assert.equal(resultTitle({ outcome: 'ended' }, players).title, 'Game ended');
  assert.deepEqual(resultFacts({ attempts: 13, clues: 12, wrong: 1, remaining: 7 }, { max_attempts: 20 }),
    [['Attempts used', '13 of 20'], ['Clue questions', '12'], ['Wrong guesses', '1'], ['Attempts left', '7']]);
});

test('each line is attributed and tagged, and a question or guess is set apart from what was said with it', () => {
  const asked = line({ seq: 2, turn: 1, speaker: 1, type: 'question', text: 'Hmm, chalo.', question: 'Is it alive?', n: 1 }, players);
  assert.deepEqual([asked.name, asked.tag, asked.text, asked.prompt], ['Aarav', 'Question 1', 'Hmm, chalo.', 'Is it alive?']);
  const mine = line({ seq: 3, turn: 1, speaker: 0, type: 'answer', text: '', answer: 'unknown', n: 1 }, players);
  assert.deepEqual([mine.name, mine.tag, mine.text], ['You', 'Not sure', 'Not sure']);
  const guessed = line({ seq: 4, turn: 2, speaker: 2, type: 'guess', text: 'I think I know!', guess: 'Fridge', n: 2 }, players);
  assert.deepEqual([guessed.tag, guessed.prompt], ['Final guess', 'Fridge']);
  assert.equal(line({ seq: 5, turn: 2, speaker: 0, type: 'verdict', text: '', correct: false, guess: 'Fridge' }, players).text, 'No, it isn’t Fridge.');
  assert.equal(line({ seq: 6, turn: 2, speaker: 1, type: 'reveal', text: '', answer: 'Tiger' }, players).text, 'The answer was Tiger.');
  assert.equal(line({ seq: 7, turn: 0, speaker: 0, type: 'locked', text: '', category: 'animals' }, players).text,
    'I’ve locked my secret. Category: Animals.');
  assert.equal(line({ seq: 8, turn: 3, speaker: 0, type: 'message', text: 'Haha', to: [2] }, players).tag, 'To Meera');
  assert.equal(line({ seq: 9, turn: 3, speaker: 2, type: 'missed', text: '' }, players).text, 'Couldn’t reply just now.');
});

test('a companion’s words wait their turn; the user’s lines and an empty line don’t', () => {
  assert.equal(paced({ seq: 2, speaker: 1, type: 'question', text: '', question: 'Is it alive?' }), true);
  assert.equal(paced({ seq: 3, speaker: 1, type: 'answer', text: 'Nahi.' }), true);
  assert.equal(paced({ seq: 4, speaker: 0, type: 'question', text: '', question: 'Is it big?' }), false);
  assert.equal(paced({ seq: 5, speaker: 2, type: 'missed', text: '' }), false);
  assert.equal(paced({ seq: 6, speaker: 1, type: 'verdict', text: '' }), false);
});

test('the pause before a companion line is 2 to 5 seconds and differs from line to line', () => {
  const delays = Array.from({ length: 40 }, (_, index) => lineDelay(index + 1));
  assert.ok(delays.every(ms => ms >= 2000 && ms <= 5000));
  assert.ok(new Set(delays).size > 30);
  assert.equal(lineDelay(9), lineDelay(9));
});

test('events the page has seen are kept, in order and once each, when newer ones arrive', () => {
  const kept = [{ seq: 1, text: 'a' }, { seq: 2, text: 'b' }];
  assert.deepEqual(mergeEvents(kept, [{ seq: 2, text: 'b' }, { seq: 3, text: 'c' }]).map(event => event.seq), [1, 2, 3]);
  assert.deepEqual(mergeEvents(kept, []).map(event => event.text), ['a', 'b']);
});

test('clues, seats and the host line read plainly', () => {
  assert.deepEqual(clueText({ n: 1, seat: 2, kind: 'question', text: 'Is it alive?', answer: 'no' }, players),
    { who: 'Meera', text: 'Is it alive?', answer: 'No' });
  assert.deepEqual(clueText({ n: 2, seat: 0, kind: 'guess', text: 'Tiger', correct: false }, players),
    { who: 'You', text: 'Final guess: Tiger', answer: 'Not it' });
  const position = match().position;
  assert.deepEqual([0, 1, 2].map(seat => seatNote(position, seat)), ['Host', 'On turn', 'Guesser']);
  assert.equal(hostLine(position, players), 'You host; Aarav and Meera guess.');
  assert.equal(hostLine({ host: 1, order: [0, 2] }, players), 'Aarav hosts; you and Meera guess.');
  assert.equal(hostLine({ host: 1, order: [2] }, players), 'Aarav hosts; Meera guesses.');
});

test('a history row says where the game got to and what came of it', () => {
  const item = (status, fields) => ({ status, position: { phase: 'acting', attempts: 6, max_attempts: 20, result: null, ...fields } });
  assert.deepEqual(mysterySummary(item('active', {})), { status: 'Attempt 7 of 20', played: '6 of 20 attempts used' });
  assert.equal(mysterySummary(item('paused', {})).status, 'Paused at attempt 7');
  assert.equal(mysterySummary(item('active', { phase: 'secret', attempts: 0 })).status, 'Choosing a secret');
  assert.equal(mysterySummary(item('completed', { result: 'solved' })).status, 'Solved');
  assert.equal(mysterySummary(item('completed', { result: 'unsolved' })).status, 'Not solved');
  assert.equal(mysterySummary(item('abandoned', {})).status, 'Ended early');
});

test('failures that explain themselves are shown as the server wrote them', () => {
  const error = Object.assign(new Error('Keep your secret to a short name: a few words at most.'), { code: 'invalid_secret', status: 422 });
  assert.equal(talkFailure(error), error.message);
});
