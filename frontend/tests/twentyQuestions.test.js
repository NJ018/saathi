import test from 'node:test';
import assert from 'node:assert/strict';
import { ANSWERS, MYSTERY_CATEGORIES, SURPRISE, categoryName, cluesAbout, due, isLegacy, keepWritten, line, lineDelay, mergeEvents, mysterySummary,
  paced, resultFacts, resultTitle, seatNote, secretOf, secretPlaceholder, shownSoFar, talkFailure, thinking, turnStatus }
  from '../src/lib/games/twentyQuestions.js';

const players = [{ seat: 0, key: 'you', name: 'Dev' }, { seat: 1, key: 'arjun', name: 'Arjun' }];
const turn = (fields = {}) => ({ number: 1, seat: 0, phase: 'acting', status: 'waiting', can_retry: false, question: null, guess: null,
  steps: [], serious: false, ...fields });

function match(fields = {}, position = {}) {
  return { status: 'active', ...fields, position: { schema: 2, category: 'animals', setup: { category: 'animals' }, attempts: [0, 0],
    remaining: [20, 20], clues: [0, 0], max_attempts: 20, turn: turn(), owed: null, result: null, log: [], events: [],
    moves: ['question', 'guess', 'say'], ...position } };
}

test('Surprise Me comes first, then the fifteen categories, each with an example for the secret word', () => {
  assert.equal(MYSTERY_CATEGORIES.length, 16);
  assert.deepEqual(MYSTERY_CATEGORIES[0], { key: SURPRISE, name: 'Surprise Me' });
  assert.equal(categoryName('food_drinks'), 'Food & drinks');
  assert.equal(categoryName(SURPRISE), '', 'Surprise Me isn’t a category to show');
  assert.equal(secretPlaceholder('animals'), 'For example, Elephant');
  assert.equal(secretPlaceholder(null), 'Your secret word');
  assert.ok(MYSTERY_CATEGORIES.slice(1).every(option => option.example));
  assert.deepEqual(ANSWERS.map(answer => answer.name), ['Yes', 'No', 'Sometimes', 'Not sure']);
});

test('the page asks the server only while the companion owes something in an active game', () => {
  assert.equal(due(match({}, { owed: { kind: 'action', seat: 1 } })), true);
  assert.equal(due(match()), false);
  assert.equal(due(match({ status: 'paused' }, { owed: { kind: 'action', seat: 1 } })), false);
  assert.equal(due(match({ status: 'completed' }, { owed: { kind: 'line', seat: 1, role: 'react' } })), false);
});

test('the thinking line says what the companion is doing', () => {
  assert.equal(thinking(match({}, { owed: { kind: 'action', seat: 1 } }), players), 'Arjun is thinking of a question…');
  assert.equal(thinking(match({}, { owed: { kind: 'answer', seat: 1 } }), players), 'Arjun is thinking about the answer…');
  assert.equal(thinking(match({}, { owed: { kind: 'line', seat: 1, role: 'react' } }), players), 'Arjun is reacting…');
  assert.equal(thinking(match(), players), '');
});

test('the status says whose turn it is and what the user can do, never the threshold', () => {
  assert.equal(turnStatus(match({}, { turn: turn({ phase: 'secret' }) }), players).title, 'Choose your secret word');
  const mine = turnStatus(match(), players);
  assert.deepEqual(mine, { title: 'Your turn', detail: 'Ask a yes-or-no question about Arjun’s secret, or make a guess.' });
  const theirs = match({}, { turn: turn({ seat: 1, status: 'thinking' }), owed: { kind: 'action', seat: 1 } });
  assert.deepEqual(turnStatus(theirs, players), { title: 'Arjun’s turn', detail: 'Arjun is thinking of a question…' });
  assert.deepEqual(turnStatus(match({}, { turn: turn({ seat: 1, phase: 'answering', question: { text: 'Is it alive?', by: 1 } }) }), players),
    { title: 'Your answer', detail: 'Answer Yes, No, Sometimes or Not sure about your secret word.' });
  assert.equal(turnStatus(match({}, { turn: turn({ phase: 'answering', question: { text: 'Is it big?', by: 0 } }),
    owed: { kind: 'answer', seat: 1 } }), players).title, 'Arjun is answering');
  assert.match(turnStatus(match({}, { turn: turn({ seat: 1, phase: 'judging', guess: { text: 'Big fridge', by: 1 } }) }), players).detail,
    /Arjun guessed “Big fridge”. Only you can say/);
  const failed = turnStatus(match({}, { turn: turn({ seat: 1, status: 'failed', can_retry: true }) }), players);
  assert.equal(failed.title, 'Hold on');
  assert.equal(failed.detail, 'Arjun couldn’t take their turn just now. Try again, or skip it and take yours. No attempt was used.');
  assert.match(turnStatus(match({}, { turn: turn({ phase: 'answering', status: 'failed', question: { text: 'Is it big?', by: 0 } }) }),
    players).detail, /couldn’t answer that just now. Ask something else. No attempt was used./);
  assert.match(turnStatus(match({}, { remaining: [4, 0] }), players).detail, /Arjun has no attempts left, so you play on./);
  assert.equal(turnStatus(match({ status: 'paused' }), players).title, 'Paused');
  for (const status of Object.values(turnStatus(theirs, players))) assert.doesNotMatch(status, /threshold|\b1[0-5]\b/);
});

test('a result is the user’s win, the companion’s, or a draw, told without blame', () => {
  const result = outcome => ({ outcome, winner: outcome === 'win' ? 0 : outcome === 'loss' ? 1 : null, attempts: [9, 13] });
  assert.deepEqual(resultTitle(result('win'), players), { title: 'You win!', detail: 'You guessed Arjun’s secret on attempt 9.' });
  assert.deepEqual(resultTitle(result('loss'), players), { title: 'Arjun wins', detail: 'Arjun guessed your secret on attempt 13.' });
  assert.deepEqual(resultTitle(result('draw'), players), { title: 'It’s a draw', detail: 'Neither secret was guessed in twenty attempts each.' });
  assert.equal(resultTitle(result('ended'), players).title, 'Game ended');
  assert.deepEqual(resultFacts({ attempts: [9, 13], clues: [8, 12], wrong: [1, 0] }), [
    { label: 'Attempts used', values: ['9 of 20', '13 of 20'] },
    { label: 'Clue questions', values: ['8', '12'] },
    { label: 'Wrong guesses', values: ['1', '0'] }]);
});

test('each question, answer and guess says whose secret it is about', () => {
  const asked = line({ seq: 2, turn: 1, speaker: 1, type: 'question', text: 'Hmm, chalo.', question: 'Is it alive?', n: 1 }, players);
  assert.deepEqual([asked.name, asked.tag, asked.prompt, asked.about], ['Arjun', 'Question 1', 'Is it alive?', 'your secret']);
  const mine = line({ seq: 3, turn: 2, speaker: 0, type: 'question', text: '', question: 'Is it big?', n: 1 }, players);
  assert.deepEqual([mine.name, mine.about], ['You', 'Arjun’s secret']);
  const told = line({ seq: 4, turn: 2, speaker: 1, type: 'answer', text: 'Haan!', answer: 'yes', n: 1, by: 0 }, players);
  assert.deepEqual([told.tag, told.text, told.about], ['Yes', 'Haan!', 'Arjun’s secret']);
  const answered = line({ seq: 5, turn: 1, speaker: 0, type: 'answer', text: '', answer: 'unknown', n: 1, by: 1 }, players);
  assert.deepEqual([answered.tag, answered.text, answered.about], ['Not sure', 'Not sure', 'your secret']);
  const guessed = line({ seq: 6, turn: 3, speaker: 0, type: 'guess', text: '', guess: 'Tiger', n: 2 }, players);
  assert.deepEqual([guessed.tag, guessed.prompt, guessed.about], ['Guess', 'Tiger', 'Arjun’s secret']);
  assert.equal(line({ seq: 7, turn: 3, speaker: 0, type: 'verdict', text: '', correct: false, guess: 'Fridge' }, players).text, 'No, it isn’t Fridge.');
  assert.equal(line({ seq: 8, turn: 3, speaker: 1, type: 'reveal', text: '', answers: ['', 'Tiger'] }, players).text, 'My secret word was Tiger.');
  assert.equal(line({ seq: 9, turn: 0, speaker: 0, type: 'locked', text: '' }, players).text, 'I’ve locked my secret word.');
  assert.equal(line({ seq: 10, turn: 3, speaker: 0, type: 'message', text: 'Haha', to: [1] }, players).tag, 'To Arjun');
  assert.equal(line({ seq: 11, turn: 3, speaker: 1, type: 'skipped', text: '', phase: 'answering' }, players).text,
    'Couldn’t answer that one. Ask something else.');
  assert.equal(secretOf(players, 1), 'Arjun’s secret');
});

test('the companion’s words wait their turn; the user’s lines and an empty line don’t', () => {
  assert.equal(paced({ seq: 2, speaker: 1, type: 'question', text: '', question: 'Is it alive?' }), true);
  assert.equal(paced({ seq: 3, speaker: 1, type: 'answer', text: 'Nahi.' }), true);
  assert.equal(paced({ seq: 4, speaker: 0, type: 'question', text: '', question: 'Is it big?' }), false);
  assert.equal(paced({ seq: 5, speaker: 1, type: 'missed', text: '' }), false);
  assert.equal(paced({ seq: 6, speaker: 1, type: 'reveal', text: '' }), false);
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

test('the questions and guesses the page was shown stay once ending erases them on the server', () => {
  const log = [{ n: 1, seat: 0, kind: 'question', text: 'Is it big?', answer: 'no' }, { n: 1, seat: 1, kind: 'question', text: 'Is it cold?', answer: 'yes' },
    { n: 2, seat: 0, kind: 'guess', text: 'Lion', correct: false }, { n: 2, seat: 1, kind: 'guess', text: 'Fridge', correct: true }];
  const guesses = [{ seat: 0, text: 'Lion', correct: false }, { seat: 1, text: 'Fridge', correct: true }];
  const shown = { erased: false, log, result: { outcome: 'loss', winner: 1, winning_guess: 'Fridge', guesses } };
  const blank = items => items.map(item => ({ ...item, text: '' }));
  const erased = { erased: true, log: blank(log), result: { outcome: 'loss', winner: 1, winning_guess: null, guesses: blank(guesses) } };

  const kept = keepWritten(erased, shown);
  assert.deepEqual(kept.log, log);
  assert.deepEqual(kept.result, shown.result);
  assert.deepEqual(keepWritten(kept, kept), kept, 'a later erased answer keeps them too');
  assert.equal(keepWritten(erased, { log: [] }), erased, 'a page that never saw them has nothing to put back');
  assert.equal(keepWritten(shown, erased), shown, 'only an erased answer is filled in');
  const early = keepWritten({ ...erased, result: null }, shown);
  assert.deepEqual(early.log.map(entry => entry.text), ['Is it big?', 'Is it cold?', 'Lion', 'Fridge']);
  const legacy = { legacy: true, erased: true, log: [], result: { outcome: 'solved' } };
  assert.equal(keepWritten(legacy, shown), legacy);
});

test('the counters and clues wait for the answer that announces them, each player’s on its own', () => {
  const log = [{ n: 1, seat: 0, kind: 'question', text: 'Is it big?', answer: 'yes' },
    { n: 1, seat: 1, kind: 'question', text: 'Is it alive?', answer: 'no' },
    { n: 2, seat: 0, kind: 'guess', text: 'Tiger', correct: false }];
  const position = { attempts: [2, 1], log };
  const all = shownSoFar(position, []);
  assert.deepEqual(all.used, [2, 1]);
  const held = shownSoFar(position, [{ seq: 9, type: 'verdict', by: 0, n: 2 }, { seq: 10, type: 'reaction', speaker: 1 }]);
  assert.deepEqual(held.used, [1, 1], 'the wrong guess isn’t counted before its verdict is up');
  assert.deepEqual(held.log.map(entry => [entry.seat, entry.n]), [[0, 1], [1, 1]]);
  assert.deepEqual(cluesAbout(log, 1, players), [{ n: 1, text: 'Is it big?', answer: 'Yes', mark: 'yes' },
    { n: 2, text: 'Guess: Tiger', answer: 'Not it', mark: 'wrong', who: 'You' }], 'the user’s questions are about the companion’s secret');
  assert.deepEqual(cluesAbout(log, 0, players).map(item => item.text), ['Is it alive?']);
});

test('each player’s card says whose turn it is, who won, or who has run out', () => {
  const position = match().position;
  assert.deepEqual([0, 1].map(seat => seatNote(position, seat, players)), ['Your turn', '']);
  assert.deepEqual([0, 1].map(seat => seatNote({ ...position, turn: turn({ seat: 1 }) }, seat, players)), ['', 'Arjun’s turn']);
  assert.deepEqual([0, 1].map(seat => seatNote({ ...position, turn: turn({ seat: 1, phase: 'answering' }) }, seat, players)),
    ['Your answer', 'Arjun’s turn']);
  assert.equal(seatNote({ ...position, remaining: [3, 0] }, 1, players), 'No attempts left');
  assert.deepEqual([0, 1].map(seat => seatNote({ ...position, result: { outcome: 'loss', winner: 1 } }, seat, players)), ['', 'Won']);
  assert.deepEqual([0, 1].map(seat => seatNote({ ...position, result: { outcome: 'draw', winner: null } }, seat, players)), ['Draw', 'Draw']);
});

test('a history row says who won, or where the game got to', () => {
  const nameOf = key => ({ arjun: 'Arjun' })[key];
  const item = (status, fields) => ({ status, companions: ['arjun'], position: { schema: 2, phase: 'acting', attempts: [6, 5], max_attempts: 20,
    result: null, ...fields } });
  assert.deepEqual(mysterySummary(item('active', {}), nameOf), { status: 'In progress', played: 'Attempts: you 6, Arjun 5 of 20' });
  assert.equal(mysterySummary(item('paused', {}), nameOf).status, 'Paused');
  assert.equal(mysterySummary(item('active', { phase: 'secret', attempts: [0, 0] }), nameOf).status, 'Choosing a secret');
  assert.equal(mysterySummary(item('completed', { result: 'win' }), nameOf).status, 'You won');
  assert.equal(mysterySummary(item('completed', { result: 'loss' }), nameOf).status, 'Arjun won');
  assert.equal(mysterySummary(item('completed', { result: 'draw' }), nameOf).status, 'Draw');
  assert.equal(mysterySummary(item('abandoned', { result: 'ended' }), nameOf).status, 'Ended early');
});

test('a match saved under the old rules is listed as it was, and only offered an end', () => {
  const old = (status, result) => ({ status, companions: ['arjun', 'meera'], position: { schema: 1, legacy: true, phase: 'legacy', attempts: 3,
    max_attempts: 20, result } });
  assert.equal(isLegacy(old('active', null).position), true);
  assert.deepEqual(mysterySummary(old('active', null)), { status: 'Old rules: end it to play again', played: '3 of 20 attempts used' });
  assert.equal(mysterySummary(old('completed', 'solved')).status, 'Solved');
  assert.equal(mysterySummary(old('completed', 'ended')).status, 'Ended early');
  assert.equal(turnStatus({ status: 'active', position: old('active', null).position }, players).title, 'Saved under the old rules');
});

test('failures that explain themselves are shown as the server wrote them', () => {
  for (const code of ['invalid_secret', 'old_rules', 'invalid_players']) {
    const error = Object.assign(new Error('The server’s own words.'), { code, status: 422 });
    assert.equal(talkFailure(error), error.message);
  }
});
