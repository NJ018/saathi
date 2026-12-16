import test from 'node:test';
import assert from 'node:assert/strict';
import { existsSync } from 'node:fs';
import { LOVE_LANGUAGES, MODES, opener, partnerOf, scenario } from '../src/lib/games/loveTalk.js';

const PARTNERS = ['kiara', 'aditya'];

test('the six modes each have their own picture, two to five answers, and samples for both partners', () => {
  assert.deepEqual(MODES.map(mode => mode.name), ['Bare Minimum or Special Treatment', 'Red Flag or Green Flag', 'Cute or Cringe',
    'Romantic or Overrated', 'Sweet or Too Much', 'Love Language']);
  assert.equal(new Set(MODES.map(mode => mode.key)).size, 6);
  assert.deepEqual(MODES.map(mode => mode.image), MODES.map(mode => `/images/games/love-talk/${mode.key}.webp`));
  for (const mode of MODES) assert.ok(existsSync(new URL(`../public${mode.image}`, import.meta.url)), `${mode.key} has its picture`);
  for (const mode of MODES) {
    assert.ok(mode.description.length > 20, mode.key);
    assert.equal(mode.options.length, mode.key === 'love-language' ? 5 : 2, mode.key);
    assert.ok(mode.samples.length >= 2, `${mode.key} has a next question to show`);
    for (const sample of mode.samples) {
      for (const partner of PARTNERS) {
        assert.ok(Number.isInteger(sample.pick[partner]) && mode.options[sample.pick[partner]], `${mode.key}: ${partner}'s pick is an answer`);
        assert.ok(sample.lines[partner]?.length > 10, `${mode.key}: ${partner} has a line`);
      }
    }
  }
  assert.deepEqual(MODES.at(-1).options, LOVE_LANGUAGES);
});

test('samples repeat in order, and the user’s own question gets the mode’s answers and an illustrative line', () => {
  const [mode] = MODES;
  assert.equal(scenario(mode, 1).text, mode.samples[0].text);
  assert.equal(scenario(mode, 2).text, mode.samples[1].text);
  assert.equal(scenario(mode, mode.samples.length + 1).text, mode.samples[0].text);
  assert.equal(scenario(mode, 1).line('aditya'), mode.samples[0].lines.aditya);
  const own = scenario(mode, 4, 'Flowers on a first date?');
  assert.equal(own.text, 'Flowers on a first date?');
  assert.equal(own.own, true);
  assert.equal(mode.options[own.pick('kiara')], 'Bare minimum');
  assert.match(own.line('kiara'), /Bare minimum/);
  assert.notEqual(opener('kiara'), opener('aditya'));
});

test('the partner is the Partner companion already in the list, or nobody', () => {
  const kiara = { key: 'kiara', category: { key: 'partner' } };
  const aarav = { key: 'aarav', category: { key: 'friend' } };
  assert.equal(partnerOf([aarav, kiara]), kiara);
  assert.equal(partnerOf([aarav]), null, 'an under-18 list has no partner');
  assert.equal(partnerOf([]), null);
});
