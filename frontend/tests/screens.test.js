import { after, before, test } from 'node:test';
import assert from 'node:assert/strict';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { createServer } from 'vite';
import react from '@vitejs/plugin-react';
import { tmpdir } from 'node:os';

let server;
before(async () => { server = await createServer({ configFile: false, cacheDir: `${tmpdir()}/saathi-render-cache-${process.pid}`, plugins: [react()], server: { middlewareMode: true, hmr: false, ws: false } }); });
after(async () => { await server?.close(); });
const noop = () => {};
const personas = ['friend', 'sibling', 'parent', 'counsellor', 'partner'].map(key => ({ key, label: key, adults_only: key === 'partner' }));
async function render(file, props) { const { default: Component } = await server.ssrLoadModule(`/src/${file}`); return renderToStaticMarkup(React.createElement(Component, props)); }

test('landing screen renders the reference content and primary navigation', async () => {
  const html = await render('components/Landing.jsx', { onNavigate: noop, onProfile: noop });
  assert.match(html, /A little company/);
  assert.match(html, /Find your Saathi/);
  assert.match(html, /How it Works/);
  assert.match(html, /saathi-reference.png/);
});
test('companion picker contains five cards and gates partner on adult selection', async () => {
  const props = { personas, onNavigate: noop, onProfile: noop, onPick: noop, onAdultChange: noop };
  const locked = await render('components/PersonaPicker.jsx', { ...props, isAdult: false });
  assert.equal((locked.match(/persona-card-content/g) || []).length, 5);
  assert.match(locked, /disabled="">Locked/);
  const unlocked = await render('components/PersonaPicker.jsx', { ...props, isAdult: true });
  assert.doesNotMatch(unlocked, /disabled="">Locked/);
});
test('chat renders escaped messages, audio controls, and busy submission state', async () => {
  const html = await render('components/ChatWindow.jsx', { persona: personas[0], messages: [{ id: '1', from: 'me', text: '<script>unsafe</script>' }, { id: '2', from: 'bot', text: 'A voice reply', audio: 'dGVzdA==' }], busy: true, typing: true, onSend: noop, onVoice: noop, onInfo: noop });
  assert.match(html, /&lt;script&gt;/);
  assert.match(html, /Play voice note/);
  assert.match(html, /Send message" disabled/);
  assert.match(html, /Your companion is typing/);
});
test('voice screen starts idle and never asks for microphone access during render', async () => {
  const html = await render('components/VoiceRecorder.jsx', { persona: personas[0], onCancel: noop, onRecorded: noop });
  assert.match(html, /Start Recording/);
  assert.match(html, /00:00/);
  assert.match(html, /Back to Chat/);
});
test('preferences render real conversation history and both setting switches', async () => {
  const html = await render('components/Conversations.jsx', { chats: [{ id: '1', personaKey: 'friend', updatedAt: Date.now(), messages: [{ from: 'me', text: 'A hard day' }] }], preferences: { voiceReplies: false, remember: true, speed: '1.15' }, onPreferences: noop, onOpen: noop, onNew: noop, onManage: noop });
  assert.match(html, /A hard day/);
  assert.match(html, /Manage Memory/);
  assert.equal((html.match(/role="switch"/g) || []).length, 2);
  assert.match(html, /value="1.15" selected/);
});
