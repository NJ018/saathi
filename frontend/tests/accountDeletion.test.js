import test from 'node:test';
import assert from 'node:assert/strict';
import { forgetStatusToken, keepStatusToken, makeStatusToken, readStatusToken, STATUS_KEY, statusLink, statusPage,
  takeTokenFromFragment, validToken } from '../src/lib/accountDeletion.js';
import { getDeletionStatus, startAccountDeletion } from '../src/api/client.js';

function memory() {
  const data = new Map();
  return { getItem: key => data.get(key) ?? null, setItem: (key, value) => data.set(key, String(value)), removeItem: key => data.delete(key),
    keys: () => [...data.keys()] };
}

test('a status token is 32 random bytes, base64url without padding, and never the same twice', () => {
  const tokens = new Set(Array.from({ length: 200 }, () => makeStatusToken()));
  assert.equal(tokens.size, 200);
  for (const token of tokens) {
    assert.match(token, /^[A-Za-z0-9_-]{43}$/);
    assert.equal(Buffer.from(token, 'base64url').length, 32);
    assert.ok(validToken(token));
  }
  const fixed = makeStatusToken({ getRandomValues: bytes => bytes.fill(255) });
  assert.equal(fixed, '_'.repeat(42) + '8');
  for (const bad of ['', 'short', `${'a'.repeat(43)}=`, 'a'.repeat(44), `${'a'.repeat(42)}+`, null, undefined, 42]) assert.equal(validToken(bad), false);
});

test('the token is kept in this tab only when the browser really kept it, and can be forgotten', () => {
  const storage = memory();
  const token = makeStatusToken();
  assert.equal(keepStatusToken(token, storage), true);
  assert.deepEqual(storage.keys(), [STATUS_KEY]);
  assert.equal(readStatusToken(storage), token);
  forgetStatusToken(storage);
  assert.equal(readStatusToken(storage), null);
  const refusing = { setItem() { throw new Error('QuotaExceededError'); }, getItem: () => null };
  assert.equal(keepStatusToken(token, refusing), false, 'and then no deletion is started');
  const lying = { setItem() {}, getItem: () => null };
  assert.equal(keepStatusToken(token, lying), false);
  storage.setItem(STATUS_KEY, 'not-a-token');
  assert.equal(readStatusToken(storage), null);
});

test('the status page moves a token from the fragment into storage and strips any fragment from the address', () => {
  const token = makeStatusToken();
  const calls = [];
  const history = { replaceState: (...args) => calls.push(args) };
  const storage = memory();
  const at = hash => ({ hash, pathname: '/deletion-status.html', search: '' });
  assert.equal(takeTokenFromFragment(at(`#token=${token}`), history, storage), token);
  assert.deepEqual(calls, [[null, '', '/deletion-status.html']]);
  assert.equal(readStatusToken(storage), token);
  forgetStatusToken(storage);
  assert.equal(takeTokenFromFragment(at('#token=nope'), history, storage), null);
  assert.equal(calls.length, 2, 'a malformed fragment is stripped too');
  assert.equal(readStatusToken(storage), null);
  assert.equal(takeTokenFromFragment(at(''), history, storage), null);
  assert.equal(calls.length, 2, 'no fragment, nothing to change');
  assert.equal(statusPage('/app/'), '/app/deletion-status.html');
  assert.equal(statusLink(token, 'https://saathi.example', '/'), `https://saathi.example/deletion-status.html#token=${token}`);
});

test('starting a deletion sends the words and the token; following it sends only the token, with no cookie or cache', async t => {
  const token = makeStatusToken();
  const seen = [];
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    seen.push({ url, options });
    return new Response(JSON.stringify({ state: 'in_progress', step: 'received', requested_at: '2026-12-26T10:00:00Z' }), { status: 202 });
  });
  await startAccountDeletion('account', 'delete my account', token);
  await getDeletionStatus(token);
  const [start, status] = seen;
  assert.equal(start.url, 'http://localhost:8000/account/deletion');
  assert.equal(start.options.method, 'POST');
  assert.equal(start.options.credentials, 'include');
  assert.deepEqual(JSON.parse(start.options.body), { confirmation: 'delete my account', status_token: token });
  assert.equal(status.url, 'http://localhost:8000/account/deletion/status', 'the token is never in the address');
  assert.equal(status.options.credentials, 'omit');
  assert.equal(status.options.cache, 'no-store');
  assert.equal(status.options.headers.get('X-Saathi-Deletion-Token'), token);
  assert.equal(status.options.headers.get('X-Saathi-Account'), null);
});

test('a conversation conflict carries the server’s current generation', async t => {
  t.mock.method(globalThis, 'fetch', async () => new Response(JSON.stringify({ detail: 'Changed elsewhere.', code: 'conversation_outdated',
    context_generation: 3 }), { status: 409 }));
  const { sendText } = await import('../src/api/client.js');
  await assert.rejects(sendText({ persona: 'aarav', message: 'Hi' }, 'account'),
    error => error.code === 'conversation_outdated' && error.contextGeneration === 3);
});
