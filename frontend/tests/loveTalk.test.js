import test from 'node:test';
import assert from 'node:assert/strict';
import { existsSync } from 'node:fs';
import { CHOICE_PACE, MODES, countsText, line, loveTalkSummary, modeByKey, modeOf, partnerOf, partnerVote, roundStatus, talkFailure }
  from '../src/lib/games/loveTalk.js';
import { CHOICE_PACE as WYR_PACE } from '../src/lib/games/wouldYouRather.js';

const SERVER_MODES = ['bare_minimum', 'red_flag_green_flag', 'cute_or_cringe', 'romantic_or_overrated', 'sweet_or_too_much', 'love_language'];
const players = [{ seat: 0, name: 'You' }, { seat: 1, name: 'Kiara' }];

// A match as the server shows it, with one scenario in the given state.
function match({ status = 'active', round = {}, events = [], moves = [] } = {}) {
  return { status, position: { mode: 'bare_minimum', moves, events, round: {
    number: 1, question: { text: 'Remembering how someone takes their chai.', options: ['Bare Minimum', 'Special Treatment'] },
    my_choice: null, phase: 'voting', revealed: false, result: null, voters: [{ seat: 1, status: 'thinking', can_retry: false }],
    steps: [], stuck: false, choices: [], ...round } } };
}

test('the six modes keep their pictures and name the server’s six modes, in the same order', () => {
  assert.deepEqual(MODES.map(mode => mode.name), ['Bare Minimum or Special Treatment', 'Red Flag or Green Flag', 'Cute or Cringe',
    'Romantic or Overrated', 'Sweet or Too Much', 'Love Language']);
  assert.deepEqual(MODES.map(mode => mode.mode), SERVER_MODES);
  assert.deepEqual(MODES.map(mode => mode.image), MODES.map(mode => `/images/games/love-talk/${mode.key}.webp`));
  for (const mode of MODES) {
    assert.ok(existsSync(new URL(`../public${mode.image}`, import.meta.url)), `${mode.key} has its picture`);
    assert.ok(mode.description.length > 20, mode.key);
    assert.equal(modeByKey.get(mode.key), mode);
    assert.equal(modeOf(mode.mode), mode);
    assert.equal(mode.options, undefined, 'the options come from each scenario, never from the page');
  }
  assert.equal(modeOf('flags'), null);
});

test('the partner is the Partner companion already in the list, or nobody', () => {
  const kiara = { key: 'kiara', category: { key: 'partner' } };
  const aarav = { key: 'aarav', category: { key: 'friend' } };
  assert.equal(partnerOf([aarav, kiara]), kiara);
  assert.equal(partnerOf([aarav]), null, 'an under-18 list has no partner');
  assert.equal(partnerOf([]), null);
});

test('the partner’s words are paced like Would You Rather’s, 2 to 5 seconds after the line before', () => {
  assert.equal(CHOICE_PACE, WYR_PACE);
  assert.deepEqual(WYR_PACE.gap, [2000, 5000]);
});

test('the headline says who is choosing, waits for the partner’s line, then states both answers without judging them', () => {
  assert.equal(roundStatus(match(), 'Kiara').title, 'Your turn to choose');
  assert.match(roundStatus(match(), 'Kiara').detail, /Neither answer shows until you’ve both chosen/);
  assert.equal(roundStatus(match({ round: { my_choice: 'A' } }), 'Kiara').title, 'Kiara is thinking…');
  const failed = match({ round: { my_choice: 'A', voters: [{ seat: 1, status: 'failed', can_retry: true }] } });
  assert.deepEqual(roundStatus(failed, 'Kiara'), { title: 'Kiara couldn’t answer', detail: 'Try again, or skip this one.' });

  const revealed = { my_choice: 'A', phase: 'open', revealed: true, result: 'done',
    choices: [{ seat: 0, option: 'A' }, { seat: 1, option: 'B', status: 'chose' }] };
  assert.equal(roundStatus(match({ round: revealed }), 'Kiara', false).title, 'Kiara is thinking…', 'until the line is up');
  const shown = roundStatus(match({ round: revealed, moves: ['next', 'say', 'end'] }), 'Kiara');
  assert.equal(shown.title, 'Both answers are in');
  assert.equal(shown.detail, 'You said Bare Minimum, and Kiara said Special Treatment. Talk it over, then move on when you’re ready.');
  const same = roundStatus(match({ round: { ...revealed, choices: [{ seat: 0, option: 'A' }, { seat: 1, option: 'A' }] } }), 'Kiara');
  assert.equal(same.detail, 'You both said Bare Minimum. Move on when you’re ready.');
  for (const text of [shown.detail, same.detail]) assert.doesNotMatch(text, /agree|match|compatib|right|wrong|score/i);
  const sentences = { ...revealed, question: { text: 'Which gesture?', options: ['A note from you about my day.', 'Watching old footage together'] } };
  assert.equal(roundStatus(match({ round: sentences }), 'Kiara').detail,
    'You chose A, and Kiara chose B. Move on when you’re ready.', 'Love Language’s sentences go by letter');
  const safety = { ...revealed, choices: [{ seat: 0, option: 'A' }, { seat: 1, option: null, status: 'safety' }] };
  assert.deepEqual(roundStatus(match({ round: safety, moves: ['next', 'say', 'end'] }), 'Kiara'), { title: 'Your answer is in',
    detail: 'Kiara replied in the conversation instead of choosing. Talk it over, then move on when you’re ready.' });

  assert.equal(roundStatus(match({ round: { result: 'skipped', phase: 'open' } }), 'Kiara').title, 'Skipped');
  assert.equal(roundStatus(match({ status: 'paused' }), 'Kiara').title, 'Paused');
  assert.equal(roundStatus({ status: 'active', position: { round: null, moves: ['next'] } }, 'Kiara').title, 'Ready when you are');
});

test('a reveal’s lines: the user’s answer, then the partner’s reason with its answer, and the partner’s vote is found', () => {
  const events = [
    { seq: 1, round: 1, speaker: 1, type: 'question', text: 'Remembering how someone takes their chai.', options: ['Bare Minimum', 'Special Treatment'] },
    { seq: 2, round: 1, speaker: 0, type: 'choice', text: '', option: 'A', picked: 'Bare Minimum' },
    { seq: 3, round: 1, speaker: 1, type: 'vote', text: 'Paying attention is special.', option: 'B', picked: 'Special Treatment' },
  ];
  const [question, mine, theirs] = events.map(event => line(event, players));
  assert.equal(question.question, true);
  assert.deepEqual(question.options, ['Bare Minimum', 'Special Treatment']);
  assert.deepEqual([mine.name, mine.tag, mine.text], ['You', 'Your answer', 'A: Bare Minimum']);
  assert.deepEqual([theirs.name, theirs.tag, theirs.text, theirs.picked], ['Kiara', 'Chose B', 'Paying attention is special.', 'Special Treatment']);
  const crisis = line({ seq: 4, round: 1, speaker: 1, type: 'vote', text: 'I’m here with you.', option: null, crisis: true }, players);
  assert.deepEqual([crisis.tag, crisis.crisis], ['', true]);

  const revealed = match({ round: { revealed: true, phase: 'open' }, events });
  assert.equal(partnerVote(revealed), events[2]);
  assert.equal(partnerVote(match({ events })), null, 'nothing before the reveal');
});

test('the summary counts scenarios, never agreement', () => {
  assert.equal(countsText({ rounds: 0, answered: 0, skipped: 0 }), 'no scenarios yet');
  assert.equal(countsText({ rounds: 1, answered: 1, skipped: 0 }), '1 scenario, 1 answered');
  assert.equal(countsText({ rounds: 4, answered: 3, skipped: 1 }), '4 scenarios, 3 answered and 1 skipped');
  const item = { status: 'paused', position: { mode: 'love_language', round: 2, counts: { rounds: 2, answered: 1, skipped: 0 } } };
  assert.deepEqual(loveTalkSummary(item), { status: 'Paused on scenario 2', played: 'Love Language, 2 scenarios, 1 answered' });
  assert.equal(loveTalkSummary({ ...item, status: 'completed' }).status, 'Finished');
  assert.equal(loveTalkSummary({ ...item, status: 'abandoned' }).status, 'Ended early');
});

test('failures that explain themselves are shown as the server wrote them', () => {
  for (const code of ['scenarios_exhausted', 'not_a_partner', 'forbidden', 'turn_budget_spent', 'usage_limit_reached']) {
    assert.equal(talkFailure({ code, status: 422, message: `Server says ${code}` }), `Server says ${code}`);
  }
  assert.equal(talkFailure({ status: null }), 'Couldn’t reach JoySide AI. Check your connection and try again.');
  assert.equal(talkFailure({ name: 'AbortError' }), null);
});
