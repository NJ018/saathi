import { after, afterEach, before, test } from 'node:test';
import assert from 'node:assert/strict';
import { tmpdir } from 'node:os';
import React from 'react';
import { JSDOM } from 'jsdom';
import { createServer } from 'vite';
import react from '@vitejs/plugin-react';

const dom = new JSDOM('<!doctype html><html><body></body></html>', { url: 'http://localhost:5173' });
for (const key of ['window', 'document', 'navigator', 'HTMLElement', 'HTMLDialogElement', 'localStorage', 'DOMException']) {
  Object.defineProperty(globalThis, key, { configurable: true, value: key === 'window' ? dom.window : dom.window[key] });
}
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
globalThis.requestAnimationFrame = fn => setTimeout(fn, 0);
window.scrollTo = () => {};
HTMLElement.prototype.scrollIntoView = () => {};
HTMLDialogElement.prototype.showModal = function () { this.setAttribute('open', ''); };
HTMLDialogElement.prototype.close = function () { this.removeAttribute('open'); };
const { render, screen, fireEvent, waitFor, cleanup, within } = await import('@testing-library/react');
let server;
let App;
let VoiceRecorder;
let trackStops = 0;
let requests = [];
let permissionDenied = false;
let savedDetails = [];
const testAccount = { id: "supabase:test-account", email: "saathi-test@gmail.com" };
let currentAccount = testAccount;
let codesRequested = [];
const personas = ['friend', 'sibling', 'parent', 'counsellor', 'partner'].map(key => ({ key, label: key, adults_only: key === 'partner' }));

class FakeRecorder {
  state = 'inactive';
  mimeType = 'audio/webm';
  start() { this.state = 'recording'; }
  stop() { this.state = 'inactive'; queueMicrotask(() => { this.ondataavailable?.({ data: new Blob(['recorded-voice'], { type: this.mimeType }) }); this.onstop?.(); }); }
}
globalThis.MediaRecorder = FakeRecorder;
Object.defineProperty(navigator, 'mediaDevices', { configurable: true, value: { async getUserMedia() {
  if (permissionDenied) throw new DOMException('Denied', 'NotAllowedError');
  return { getTracks: () => [{ stop() { trackStops++; } }] };
} } });

before(async () => {
  server = await createServer({ configFile: false, cacheDir: `${tmpdir()}/saathi-interaction-cache-${process.pid}`, plugins: [react()], server: { middlewareMode: true, hmr: false, ws: false } });
  App = (await server.ssrLoadModule('/src/App.jsx')).default;
  VoiceRecorder = (await server.ssrLoadModule('/src/components/VoiceRecorder.jsx')).default;
  globalThis.fetch = async (url, options) => {
    if (url.endsWith('/personas')) return new Response(JSON.stringify(personas));
    if (url.endsWith('/auth/me')) return currentAccount
      ? new Response(JSON.stringify(currentAccount))
      : new Response('{"detail":"Sign in to continue."}', { status: 401 });
    if (url.endsWith('/auth/request-code')) {
      codesRequested.push(JSON.parse(options.body).email);
      return new Response('{"ok":true}');
    }
    if (url.endsWith('/auth/verify-code')) {
      assert.deepEqual(JSON.parse(options.body), { email: testAccount.email, code: '012345' });
      currentAccount = testAccount;
      return new Response(JSON.stringify(currentAccount));
    }
    if (url.endsWith('/auth/logout')) {
      assert.equal(options.headers.get('X-Saathi-Account'), currentAccount.id);
      currentAccount = null;
      return new Response('{"ok":true}');
    }
    if (url.includes('/memories')) {
      if (options?.method === 'DELETE') {
        const id = url.split('/memories/')[1];
        savedDetails = id ? savedDetails.filter(item => item.id !== id) : [];
        return new Response(JSON.stringify({ ok: true }));
      }
      return new Response(JSON.stringify(savedDetails));
    }
    const voice = url.endsWith('/chat/voice');
    requests.push(voice ? Object.fromEntries(options.body) : JSON.parse(options.body));
    return new Response(JSON.stringify({ reply: 'I hear you. Tell me more.', transcript: voice ? 'My recorded thought' : null, audio_b64: null, crisis: false, ai_notice: null }));
  };
});
afterEach(() => { cleanup(); localStorage.clear(); requests = []; savedDetails = []; trackStops = 0; permissionDenied = false; currentAccount = testAccount; codesRequested = []; });
after(async () => { await server?.close(); dom.window.close(); });

async function enterChat() {
  fireEvent.click(await screen.findByRole('button', { name: 'Find your Saathi' }));
  await waitFor(() => assert.equal(screen.getAllByRole('button', { name: /Chat Now/ }).length, 4));
  const friend = screen.getByRole('heading', { name: 'Friend', exact: true }).closest('article');
  fireEvent.click(within(friend).getByRole('button', { name: /Chat Now/ }));
  await screen.findByRole('textbox', { name: 'Your message' });
}

test('email code sign-in restores a session after reopening and isolates local history', async () => {
  currentAccount = null;
  const first = render(React.createElement(App));
  fireEvent.click(await screen.findByRole('button', { name: 'Sign in' }));
  fireEvent.change(screen.getByRole('textbox', { name: 'Email address' }), { target: { value: testAccount.email } });
  fireEvent.click(screen.getByRole('button', { name: 'Send code' }));
  const codeInput = await screen.findByRole('textbox', { name: 'Email code' });
  assert.deepEqual(codesRequested, [testAccount.email]);
  fireEvent.change(codeInput, { target: { value: '012345' } });
  fireEvent.click(screen.getByRole('button', { name: 'Verify code' }));
  await screen.findByRole('button', { name: 'Your space' });
  await enterChat();
  fireEvent.change(screen.getByRole('textbox', { name: 'Your message' }), { target: { value: 'A private conversation' } });
  fireEvent.click(screen.getByRole('button', { name: 'Send message' }));
  await screen.findByText('I hear you. Tell me more.');
  first.unmount();
  const reopened = render(React.createElement(App));
  await enterChat();
  assert.ok(screen.getByText('A private conversation'));
  fireEvent.click(screen.getByRole('button', { name: 'Your profile' }));
  fireEvent.click(screen.getByRole('button', { name: 'Sign out' }));
  await screen.findByRole('button', { name: 'Sign in' });
  reopened.unmount();
  currentAccount = { id: 'supabase:another-account', email: 'another@example.com' };
  render(React.createElement(App));
  await enterChat();
  assert.equal(screen.queryByText('A private conversation'), null);
});

test('companion gating, chat, history, preferences, profile, and persistence work together', async () => {
  const first = render(React.createElement(React.StrictMode, null, React.createElement(App)));
  fireEvent.click(await screen.findByRole('button', { name: 'Find your Saathi' }));
  const locked = await screen.findByRole('button', { name: 'Locked' });
  assert.equal(locked.disabled, true);
  fireEvent.click(screen.getByRole('checkbox', { name: /18 years or older/ }));
  assert.equal(screen.getAllByRole('button', { name: /Chat Now/ }).length, 5);
  const friend = screen.getByRole('heading', { name: 'Friend', exact: true }).closest('article');
  fireEvent.click(within(friend).getByRole('button', { name: /Chat Now/ }));
  fireEvent.change(screen.getByRole('textbox', { name: 'Your message' }), { target: { value: 'A thoughtful day' } });
  fireEvent.click(screen.getByRole('button', { name: 'Send message' }));
  await screen.findByText('I hear you. Tell me more.');
  assert.equal(requests[0].message, 'A thoughtful day');
  assert.ok(requests[0].conversation_id);
  fireEvent.click(screen.getByRole('button', { name: 'Conversations', exact: true }));
  assert.ok(screen.getByText('A thoughtful day'));
  fireEvent.change(screen.getByRole('textbox', { name: 'Search conversations' }), { target: { value: 'nothing matches' } });
  assert.ok(screen.getByText('No conversations found'));
  fireEvent.change(screen.getByRole('textbox', { name: 'Search conversations' }), { target: { value: 'thoughtful' } });
  fireEvent.click(screen.getByRole('button', { name: /A thoughtful day/ }));
  assert.ok(screen.getByRole('textbox', { name: 'Your message' }));
  first.unmount();
  render(React.createElement(App));
  await enterChat();
  assert.ok(screen.getByText('A thoughtful day'));
  fireEvent.click(screen.getByRole('button', { name: 'Your profile' }));
  fireEvent.change(screen.getByRole('textbox', { name: /What should we call you/ }), { target: { value: 'Test friend' } });
  fireEvent.click(screen.getByRole('button', { name: /Save my space/ }));
  assert.equal(JSON.parse(localStorage.getItem(`saathi_name:${testAccount.id}`)), 'Test friend');
  fireEvent.click(screen.getByRole('button', { name: 'Preferences', exact: true }));
  fireEvent.click(screen.getByRole('switch', { name: /Voice Replies/ }));
  fireEvent.click(screen.getByRole('switch', { name: /Remember our conversations/ }));
  fireEvent.change(screen.getByRole('combobox'), { target: { value: '1.15' } });
  fireEvent.click(screen.getByRole('button', { name: 'Chat', exact: true }));
  fireEvent.change(screen.getByRole('textbox', { name: 'Your message' }), { target: { value: 'A fresh thought' } });
  fireEvent.click(screen.getByRole('button', { name: 'Send message' }));
  await waitFor(() => assert.equal(requests.length, 2));
  assert.equal(requests[1].remember, false);
  assert.equal(requests[1].voice_replies, false);
  assert.equal(requests[1].user_name, 'Test friend');
  await waitFor(() => assert.equal(screen.getByRole('button', { name: 'Send message' }).disabled, true));
});

test('voice recording previews and sends a real Blob through the shared chat request', async () => {
  render(React.createElement(App));
  await enterChat();
  fireEvent.click(screen.getByRole('button', { name: 'Open voice recorder' }));
  fireEvent.click(screen.getByRole('button', { name: 'Start Recording' }));
  await screen.findByText('Recording…');
  fireEvent.click(screen.getByRole('button', { name: 'Stop & preview' }));
  await screen.findByText('Ready to send');
  assert.ok(await screen.findByRole('button', { name: 'Play voice note' }));
  assert.equal(trackStops, 1);
  fireEvent.click(screen.getByRole('button', { name: 'Send Recording' }));
  await screen.findByText('My recorded thought');
  await screen.findByText('I hear you. Tell me more.');
  assert.equal(requests[0].audio.size, 'recorded-voice'.length);
});

test('cancelling or navigating away stops the microphone and does not send a message', async () => {
  let cancelled = false;
  const view = render(React.createElement(VoiceRecorder, { persona: personas[0], onCancel: () => { cancelled = true; }, onRecorded: () => assert.fail('Cancelled recordings must not be sent') }));
  fireEvent.click(screen.getByRole('button', { name: 'Start Recording' }));
  await screen.findByText('Recording…');
  fireEvent.click(screen.getByRole('button', { name: 'Cancel', exact: true }));
  assert.equal(cancelled, true);
  assert.ok(trackStops >= 1);
  view.unmount();
});

test('microphone denial is an actionable error and allows retrying', async () => {
  permissionDenied = true;
  render(React.createElement(VoiceRecorder, { persona: personas[0], onCancel() {}, onRecorded() {} }));
  fireEvent.click(screen.getByRole('button', { name: 'Start Recording' }));
  await screen.findByRole('alert');
  assert.match(screen.getByRole('alert').textContent, /Microphone access was denied/);
  assert.equal(screen.getByRole('button', { name: 'Start Recording' }).disabled, false);
});

test('saved details are opt-in and can be reviewed and forgotten', async () => {
  savedDetails = [{ id: 'detail-1', kind: 'event', quote: 'My interview is on Friday' }];
  render(React.createElement(App));
  await enterChat();
  fireEvent.click(screen.getByRole('button', { name: 'Preferences', exact: true }));
  const consent = screen.getByRole('switch', { name: /Save a few details/ });
  assert.equal(consent.checked, false);
  fireEvent.click(consent);
  assert.equal(JSON.parse(localStorage.getItem(`saathi_preferences:${testAccount.id}`)).saveDetails, true);
  fireEvent.click(screen.getByRole('button', { name: 'Manage Memory' }));
  await screen.findByText('My interview is on Friday');
  fireEvent.click(screen.getByRole('button', { name: 'Forget My interview is on Friday' }));
  await screen.findByText('No saved details for this companion.');
  assert.equal(savedDetails.length, 0);
  fireEvent.click(screen.getByRole('button', { name: 'Close dialog' }));
  fireEvent.click(screen.getByRole('switch', { name: /Remember our conversations/ }));
  assert.equal(JSON.parse(localStorage.getItem(`saathi_preferences:${testAccount.id}`)).saveDetails, false);
});
