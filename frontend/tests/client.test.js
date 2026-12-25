import test from 'node:test';
import assert from 'node:assert/strict';
import { createMemory, forgetAllMemories, getGroupImage, getGroupMessages, getMemorySummary, getPersonas, getUsage, saveProfile, sendGroupMessage,
  sendText, sendVoice, setGroupImage, setMemoryPause, updateGroup, updateMemory } from '../src/api/client.js';

test('text requests retain the character, memory, conversation, and voice preferences', async t => {
  const payload = { persona: 'aditya', message: 'Hello', remember: false, voice_replies: false, conversation_id: 'new-chat' };
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    assert.equal(url, 'http://localhost:8000/chat');
    assert.deepEqual(JSON.parse(options.body), payload);
    assert.equal(options.credentials, 'include');
    assert.equal(options.headers.get('X-Saathi-Account'), 'account');
    return new Response(JSON.stringify({ reply: 'Hello back' }), { headers: { 'Content-Type': 'application/json' } });
  });
  assert.equal((await sendText(payload, 'account')).reply, 'Hello back');
});
test('profile updates use the authenticated account endpoint', async t => {
  const payload = { preferred_name: 'Dev', age: 27, gender: null, preferred_language: 'hinglish', hindi_address: 'neutral' };
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    assert.equal(url, 'http://localhost:8000/profile');
    assert.equal(options.method, 'PUT');
    assert.equal(options.credentials, 'include');
    assert.equal(options.headers.get('X-Saathi-Account'), 'account');
    assert.deepEqual(JSON.parse(options.body), payload);
    return new Response(JSON.stringify(payload));
  });
  assert.deepEqual(await saveProfile('account', payload), payload);
});
test('voice uploads serialize boolean preferences as form fields', async t => {
  t.mock.method(globalThis, 'fetch', async (_url, options) => {
    assert.equal(options.body.get('remember'), 'false');
    assert.equal(options.body.get('voice_replies'), 'true');
    assert.equal(options.body.get('audio').size, 4);
    return new Response(JSON.stringify({ reply: 'Hello', transcript: 'Hi' }));
  });
  assert.equal((await sendVoice(new Blob(['test'], { type: 'audio/webm' }), { remember: false, voice_replies: true })).transcript, 'Hi');
});
test('API errors preserve useful messages and non-JSON errors remain readable', async t => {
  const mock = t.mock.method(globalThis, 'fetch', async () => new Response(JSON.stringify({ detail: 'Adults only' }), { status: 403 }));
  await assert.rejects(getPersonas(), /Adults only/);
  mock.mock.mockImplementation(async () => new Response('Server error', { status: 500 }));
  await assert.rejects(getPersonas(), /request failed \(500\)/);
});
test('API errors expose the server code, request ID and retry delay', async t => {
  t.mock.method(globalThis, 'fetch', async () => new Response(
    JSON.stringify({ detail: "You've reached today's message limit.", code: 'usage_limit_reached', request_id: 'req-123' }),
    { status: 429, headers: { 'Retry-After': '120' } },
  ));
  await assert.rejects(sendText({ persona: 'meera', message: 'Hi' }, 'account'), error => {
    assert.equal(error.message, "You've reached today's message limit.");
    assert.equal(error.status, 429);
    assert.equal(error.code, 'usage_limit_reached');
    assert.equal(error.requestId, 'req-123');
    assert.equal(error.retryAfter, 120);
    return true;
  });
});
test('usage summaries are read for the signed-in account', async t => {
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    assert.equal(url, 'http://localhost:8000/usage');
    assert.equal(options.credentials, 'include');
    assert.equal(options.headers.get('X-Saathi-Account'), 'account');
    return new Response(JSON.stringify({ limits_enabled: true, meters: [] }));
  });
  assert.equal((await getUsage('account')).limits_enabled, true);
});
test('chat requests can be cancelled and voice history is sent as JSON', async t => {
  const controller = new AbortController();
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    assert.equal(options.signal, controller.signal);
    if (url.endsWith('/chat/voice')) {
      assert.deepEqual(JSON.parse(options.body.get('history')), [{ role: 'user', text: 'Earlier' }]);
      assert.equal(options.body.get('turn_id'), 'turn-abcdef');
      assert.equal(options.body.has('voice_mode'), false);
    } else {
      assert.equal(JSON.parse(options.body).turn_id, 'turn-abcdef');
    }
    return new Response(JSON.stringify({ reply: 'ok' }));
  });
  await sendText({ persona: 'aarav', message: 'Hi', turn_id: 'turn-abcdef' }, 'account', controller.signal);
  await sendVoice(new Blob(['x'], { type: 'audio/webm' }),
    { persona: 'aarav', turn_id: 'turn-abcdef', history: [{ role: 'user', text: 'Earlier' }], voice_mode: undefined },
    'account', controller.signal);
});
test('group requests are account-scoped, and a group picture is read as a picture', async t => {
  const seen = [];
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    seen.push([url, options.method ?? 'GET', options.headers.get('X-Saathi-Account'), options.credentials]);
    if (url.endsWith('/image')) return new Response(new Blob(['webp'], { type: 'image/webp' }));
    return new Response(JSON.stringify({ items: [], next_cursor: null, epoch: 1 }));
  });
  const picture = await getGroupImage('account', 'group/1');
  assert.equal(picture.type, 'image/webp');
  await getGroupMessages('account', 'group-1', { cursor: '41', limit: 20 });
  assert.deepEqual(seen, [
    ['http://localhost:8000/groups/group%2F1/image', 'GET', 'account', 'include'],
    ['http://localhost:8000/groups/group-1/messages?limit=20&cursor=41', 'GET', 'account', 'include'],
  ]);
});
test('a group picture is uploaded as a form with the revision it changes', async t => {
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    assert.equal(url, 'http://localhost:8000/groups/group-1/image');
    assert.equal(options.method, 'PUT');
    assert.equal(options.body.get('revision'), '3');
    assert.equal(options.body.get('image').name, 'chai.png');
    return new Response(JSON.stringify({ id: 'group-1', revision: 4 }));
  });
  const file = new File(['png'], 'chai.png', { type: 'image/png' });
  assert.equal((await setGroupImage('account', 'group-1', file, 3)).revision, 4);
});
test('a refused group change or message carries the latest group with its code', async t => {
  const latest = { id: 'group-1', revision: 5, epoch: 2 };
  const mock = t.mock.method(globalThis, 'fetch', async () => new Response(
    JSON.stringify({ detail: 'This group changed in another tab. Here is the latest.', code: 'version_conflict', group: latest }), { status: 409 }));
  await assert.rejects(updateGroup('account', 'group-1', { revision: 4, name: 'Chai' }), error => {
    assert.equal(error.code, 'version_conflict');
    assert.deepEqual(error.group, latest);
    return true;
  });
  mock.mock.mockImplementation(async (_url, options) => {
    assert.deepEqual(JSON.parse(options.body), { text: 'Hi', turn_id: 'turn-12345678', epoch: 1, base_seq: 7 });
    return new Response(JSON.stringify({ detail: 'This conversation was cleared.', code: 'conversation_cleared', group: 'not a group' }), { status: 409 });
  });
  await assert.rejects(sendGroupMessage('account', 'group-1', { text: 'Hi', turn_id: 'turn-12345678', epoch: 1, base_seq: 7 }), error => {
    assert.equal(error.code, 'conversation_cleared');
    assert.equal(error.group, null);
    return true;
  });
});

test('saved-detail requests are account-scoped, and a refused one carries its reason, limit or current version', async t => {
  const seen = [];
  const answers = [
    [{ detail: 'This companion already keeps 50 details.', code: 'limit_reached', limit: 'companion', max: 50 }, 409],
    [{ detail: 'Not allowed', code: 'invalid_detail', reason: 'not_allowed' }, 422],
    [{ detail: 'Changed', code: 'version_conflict', current: { id: 'd1', quote: 'Newer', version: 3 } }, 409],
    [{ paused: true, companions: [], limits: {} }, 200], [{ paused: true }, 200], [{ ok: true }, 200],
  ];
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    seen.push([options.method ?? 'GET', url.replace('http://localhost:8000', ''), options.body && JSON.parse(options.body)]);
    assert.equal(options.headers.get('X-Saathi-Account'), 'account');
    const [body, status] = answers.shift();
    return new Response(JSON.stringify(body), { status });
  });
  const full = await createMemory('account', { persona: 'meera', kind: 'goal', quote: 'Learn to swim', shared: false, keep_days: 365 }).catch(error => error);
  assert.deepEqual([full.code, full.max, full.limit], ['limit_reached', 50, null], 'a Memory Lane limit is a name, not the diary’s number');
  assert.equal((await createMemory('account', { persona: 'meera' }).catch(error => error)).reason, 'not_allowed');
  const stale = await updateMemory('account', 'meera', 'd1', { version: 2, quote: 'Mine' }).catch(error => error);
  assert.deepEqual(stale.current, { id: 'd1', quote: 'Newer', version: 3 });
  assert.equal((await getMemorySummary('account')).paused, true);
  await setMemoryPause('account', true);
  await forgetAllMemories('account');
  assert.deepEqual(seen.map(([method, path]) => `${method} ${path}`), ['POST /memories', 'POST /memories', 'PATCH /memories/d1',
    'GET /memories/summary', 'PUT /memories/settings', 'POST /memories/forget-all']);
  assert.deepEqual(seen[2][2], { persona: 'meera', version: 2, quote: 'Mine' });
  assert.deepEqual(seen[4][2], { paused: true });
  assert.deepEqual(seen[5][2], { confirm: 'forget-all' });
});
