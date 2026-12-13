import test from 'node:test';
import assert from 'node:assert/strict';
import { averageTime, DEFAULT_QUIZ, letter, optionText, pointsText, QUIZ_CATEGORIES, QUIZ_LENGTHS, quizStatus, quizSummary,
  resultTitle, revealText, secondsLeft, stillThinking, winners } from '../src/lib/games/quiz.js';

const players = [{ seat: 0, key: 'you', name: 'Dev' }, { seat: 1, key: 'aarav', name: 'Aarav' }, { seat: 2, key: 'meera', name: 'Meera' }];
const question = { category: 'movie', category_name: 'Movie Trivia', text: 'Which film?', seconds: 30,
  options: [{ id: 'a', text: 'Sholay' }, { id: 'b', text: 'Lagaan' }, { id: 'c', text: 'Dangal' }, { id: 'd', text: 'Swades' }] };
const seat = (number, points, rank) => ({ seat: number, rank, points, right: points / 100, wrong: 0, missed: 0, streak: 0, best: 0, average_ms: null });

function position(fields = {}) {
  return { category: 'movie', category_name: 'Movie Trivia', length: 10, phase: 'question', number: 3, question,
    seats: [seat(0, 0, 1), seat(1, 0, 1), seat(2, 0, 1)], locked: [false, false, false], my_answer: null,
    deadline_in_ms: 30000, refresh_in_ms: 4000, reveal: null, review: null, ...fields };
}

const match = (fields = {}, place = {}) => ({ status: 'active', position: position(place), ...fields });
const reveal = answers => ({ answer: 'b', answers: answers.map(([option, correct], number) => ({ seat: number, option, correct, points: correct ? 100 : 0, ms: option ? 3000 : null })) });

test('setup offers every category with Surprise Me first, and three lengths with Classic by default', () => {
  assert.deepEqual(QUIZ_CATEGORIES.map(category => category.key), ['mixed', 'movie', 'movie-clue', 'object-guess', 'nostalgia', 'brain-teasers']);
  assert.ok(QUIZ_CATEGORIES.every(category => category.name && category.description));
  assert.deepEqual(QUIZ_LENGTHS.map(length => [length.name, length.value]), [['Quick', 5], ['Classic', 10], ['Extended', 20]]);
  assert.deepEqual(DEFAULT_QUIZ, { category: 'mixed', length: 10 });
});

test('choices read as capital letters with their text', () => {
  assert.equal(letter('c'), 'C');
  assert.equal(optionText(question, 'd'), 'Swades');
  assert.equal(optionText(question, 'e'), '');
  assert.equal(optionText(null, 'a'), '');
});

test('the countdown rounds up to whole seconds and stops at zero', () => {
  assert.equal(secondsLeft(10_000, 0), 10);
  assert.equal(secondsLeft(10_000, 1), 10);
  assert.equal(secondsLeft(10_000, 9_001), 1);
  assert.equal(secondsLeft(10_000, 10_000), 0);
  assert.equal(secondsLeft(10_000, 12_000), 0);
});

test('times and points read naturally', () => {
  assert.equal(averageTime(null), '–');
  assert.equal(averageTime(4250), '4.3 s');
  assert.equal(pointsText(1), '1 point');
  assert.equal(pointsText(300), '300 points');
});

test('while a question is open the status says who is still thinking, never what anyone chose', () => {
  assert.deepEqual(quizStatus(match(), players), { title: 'Choose an answer', detail: 'Question 3 of 10' });
  const locked = match({}, { my_answer: 'a', locked: [true, true, false] });
  assert.deepEqual(stillThinking(locked.position, players).map(player => player.name), ['Meera']);
  assert.deepEqual(quizStatus(locked, players), { title: 'Locked in', detail: 'Waiting for Meera' });
  assert.deepEqual(quizStatus(match({}, { my_answer: 'a', locked: [true, true, true] }), players), { title: 'Locked in', detail: 'Everyone has answered' });
  assert.equal(quizStatus(match({ status: 'paused' }, { phase: 'reveal' }), players).title, 'Paused');
  assert.deepEqual(quizStatus(match({}, { phase: 'ready', number: 0 }), players), { title: 'Ready when you are', detail: '10 questions · Movie Trivia' });
});

test('the reveal names the answer and what each player chose', () => {
  const shown = position({ phase: 'reveal', my_answer: 'b', reveal: reveal([['b', true], ['c', false], [null, false]]) });
  assert.equal(revealText(shown, players), 'The answer was B: Lagaan. You got it right. Aarav chose C. Meera didn’t answer.');
  assert.equal(quizStatus(match({}, shown), players).title, 'Right answer!');
  assert.equal(quizStatus(match({}, { ...shown, reveal: reveal([['a', false], ['b', true], ['b', true]]) }), players).title, 'Not this time');
  assert.equal(quizStatus(match({}, { ...shown, reveal: reveal([[null, false], ['b', true], ['b', true]]) }), players).title, 'Time ran out');
  assert.equal(revealText(position(), players), '');
});

test('first place can be shared, and the title says so', () => {
  const over = seats => match({ status: 'completed' }, { phase: 'over', seats });
  assert.equal(resultTitle(over([seat(0, 500, 1), seat(1, 300, 2), seat(2, 100, 3)]), players), 'You won!');
  assert.equal(resultTitle(over([seat(0, 100, 3), seat(1, 300, 2), seat(2, 500, 1)]), players), 'Meera won');
  assert.equal(resultTitle(over([seat(0, 500, 1), seat(1, 500, 1), seat(2, 100, 3)]), players), 'You tied with Aarav');
  assert.equal(resultTitle(over([seat(0, 100, 3), seat(1, 500, 1), seat(2, 500, 1)]), players), 'Aarav and Meera tied for first');
  assert.deepEqual(winners(over([seat(0, 0, 1), seat(1, 0, 1), seat(2, 0, 1)]).position), [0, 1, 2]);
  assert.equal(resultTitle(match({ status: 'abandoned' }), players), 'Quiz ended early');
});

test('saved and finished quizzes are summed up without any question or answer', () => {
  const nameOf = key => ({ aarav: 'Aarav', meera: 'Meera' })[key];
  const item = (fields, place = {}) => ({ status: 'completed', outcome: 'win', companions: ['aarav', 'meera'],
    position: { category: 'movie', category_name: 'Movie Trivia', length: 10, number: 10, phase: 'over', points: [700, 500, 300], ...place }, ...fields });
  assert.equal(quizSummary(item({ status: 'paused', outcome: null }, { number: 3, phase: 'reveal' }), nameOf), 'Paused · question 3 of 10');
  assert.equal(quizSummary(item({ status: 'active', outcome: null }, { number: 0, phase: 'ready' }), nameOf), 'In progress · not started');
  assert.equal(quizSummary(item({ status: 'abandoned', outcome: null }), nameOf), 'Ended early');
  assert.equal(quizSummary(item({}), nameOf), 'You won · 700 points');
  assert.equal(quizSummary(item({ outcome: 'draw' }, { points: [700, 700, 300] }), nameOf), 'Shared first place · 700 points');
  assert.equal(quizSummary(item({ outcome: 'loss' }, { points: [300, 700, 500] }), nameOf), 'You came 3rd · 300 points');
  assert.equal(quizSummary(item({ outcome: 'loss', companions: ['aarav'] }, { points: [300, 700] }), nameOf), 'Aarav won · 300 points');
});
