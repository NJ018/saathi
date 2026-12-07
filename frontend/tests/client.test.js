import test from 'node:test';
import assert from 'node:assert/strict';
import { getPersonas, sendText, sendVoice } from '../src/api/client.js';

test('text requests retain age, memory, conversation, and voice preferences', async t => {
  const payload = { persona: 'partner', is_adult: true, message: 'Hello', remember: false, voice_replies: false, conversation_id: 'new-chat' };
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    assert.equal(url, 'http://localhost:8000/chat');
    assert.deepEqual(JSON.parse(options.body), payload);
    assert.equal(options.credentials, 'include');
    assert.equal(options.headers.get('X-Saathi-Account'), 'account');
    return new Response(JSON.stringify({ reply: 'Hello back' }), { headers: { 'Content-Type': 'application/json' } });
  });
  assert.equal((await sendText(payload, 'account')).reply, 'Hello back');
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
