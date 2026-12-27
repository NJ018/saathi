import { after, before, test } from 'node:test';
import assert from 'node:assert/strict';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { createServer } from 'vite';
import react from '@vitejs/plugin-react';
import { tmpdir } from 'node:os';
import { buildCompanionList } from '../src/lib/state.js';
import { personas, profile } from './fixtures.js';

let server;
before(async () => { server = await createServer({ configFile: false, cacheDir: `${tmpdir()}/saathi-render-cache-${process.pid}`, plugins: [react()], server: { middlewareMode: true, hmr: false, ws: false } }); });
after(async () => { await server?.close(); });
const noop = () => {};
async function render(file, props) { const { default: Component } = await server.ssrLoadModule(`/src/${file}`); return renderToStaticMarkup(React.createElement(Component, props)); }

test('landing preserves JoySide AI branding and provides a direct sign-in entry', async () => {
  const html = await render('components/Landing.jsx', { onSignIn: noop });
  assert.match(html, /A little company/);
  assert.match(html, /Find your companion/);
  assert.match(html, /How it Works/);
  assert.match(html, /landing-hero.png/);
  assert.match(html, /Sign in/);
  assert.doesNotMatch(html, />Companions</);
});

test('the landing footer links to the privacy policy and terms, which ship as static pages', async () => {
  const { readFileSync } = await import('node:fs');
  const html = await render('components/Landing.jsx', { onSignIn: noop });
  assert.match(html, /<nav class="legal-links" aria-label="Legal"><a href="\/privacy.html">Privacy<\/a><a href="\/terms.html">Terms<\/a><\/nav>/);
  for (const page of ['privacy', 'terms']) {
    const source = readFileSync(new URL(`../public/${page}.html`, import.meta.url), 'utf8');
    assert.match(source, new RegExp(`data-legal-page="${page}"`));
    assert.match(source, /<strong>Draft\.<\/strong>/, 'marked as a draft until reviewed');
    assert.doesNotMatch(source, /<script|<style|style=|https?:\/\/(?!localhost)/, 'no script, inline style or other site: the CSP allows none');
  }
});

test('companion sidebar shows eligible characters and only real message previews', async () => {
  const chats = [{ id: '1', personaKey: 'friend', updatedAt: Date.now(), messages: [{ from: 'me', text: 'Hi Aarav' }] }];
  const { rows } = buildCompanionList(personas, { ...profile, age: 16 }, chats);
  const html = await render('components/ChatDashboard.jsx', { rows, activeKey: 'aarav', openThreadId: '1' });
  assert.match(html, /Your companions/);
  assert.match(html, /Search companions/);
  assert.match(html, /Meera/);
  assert.match(html, /Elder Brother/);
  assert.match(html, /friend.jpg/);
  assert.match(html, /You: Hi Aarav/);
  assert.match(html, /<time [^>]*dateTime=/i);
  assert.match(html, /aria-current="true"/);
  assert.doesNotMatch(html, /Aditya|Kiara|Unread reply|All companions/);
});

test('onboarding renders account-scoped profile fields and enters chat directly', async () => {
  const html = await render('components/Profile.jsx', { email: 'test@example.com', initial: profile, onSave: noop, onSignOut: noop });
  assert.match(html, /Set up your profile/);
  assert.match(html, /Preferred name/);
  assert.match(html, /Conversation language/);
  assert.match(html, /Use neutral wording/);
  assert.match(html, /Continue to chats/);
});

test('chat renders escaped messages, voice controls, mobile back, and busy submission state', async () => {
  const html = await render('components/ChatWindow.jsx', { persona: personas[0].characters[0], messages: [{ id: '1', from: 'me', text: '<script>unsafe</script>' }, { id: '2', from: 'bot', text: 'A voice reply', audio: 'dGVzdA==' }], busy: true, responsePending: "text", mobile: true, voiceReplies: true, onSend: noop, onRecorded: noop, onInfo: noop });
  assert.match(html, /&lt;script&gt;/);
  assert.match(html, /Play voice note/);
  assert.match(html, /Record a voice message/);
  assert.match(html, /aria-label="Occasional voice replies"[^>]*aria-pressed="true"/);
  assert.match(html, /Back to companions/);
  assert.match(html, /Send message" disabled/);
  assert.match(html, /Aarav is typing/);
});

test('inline recorder starts idle and never requests microphone access during render', async () => {
  const html = await render('components/VoiceRecorder.jsx', { onCancel: noop, onRecorded: noop });
  assert.match(html, /Start recording/);
  assert.match(html, /00:00/);
  assert.match(html, /Voice message recorder/);
});

test('settings sections render profile, voice and consent controls, and the adult partner choice', async () => {
  const { partnerOptions, rows } = buildCompanionList(personas, profile, []);
  const props = { profile, email: 'local@example.com', preferences: { voiceReplies: false, remember: true, speed: '1.15' },
    partnerOptions, rows, partnerKey: 'kiara', navigate: noop, onPreferences: noop, onManage: noop };
  const renderSettings = search => render('components/settings/SettingsScreen.jsx', { ...props, search });
  const [personal, voice, companion, history] = await Promise.all(['', '?section=voice', '?section=companions', '?section=history'].map(renderSettings));
  assert.match(personal, /Preferred conversation language/);
  assert.match(voice, /role="switch"/);
  assert.match(voice, /value="1.15" selected/);
  assert.match(companion, /Partner companion/);
  assert.match(companion, /value="kiara" selected/);
  assert.match(history, /Manage Memory/);
  assert.equal((history.match(/role="switch"/g) || []).length, 2);
});

test('chat groups close messages from the same sender and keeps date separators and per-message times', async () => {
  const today = new Date();
  today.setHours(10, 0, 0, 0);
  const yesterday = new Date(today);
  yesterday.setDate(yesterday.getDate() - 1);
  const messages = [
    { id: 'older', from: 'bot', text: 'Yesterday’s message', createdAt: yesterday.getTime() },
    { id: 'start', from: 'bot', text: 'Today’s message', createdAt: today.getTime() },
    { id: 'grouped', from: 'bot', text: 'A quick follow-up', createdAt: today.getTime() + 30000 },
    { id: 'later', from: 'bot', text: 'A little later', createdAt: today.getTime() + 600000 },
  ];
  const html = await render('components/ChatWindow.jsx', { persona: personas[0].characters[0], messages });
  assert.equal((html.match(/class="conversation-date"/g) || []).length, 2);
  assert.equal((html.match(/message-row bot message-grouped/g) || []).length, 1);
  assert.equal((html.match(/class="bubble-time"/g) || []).length, 4);
  assert.doesNotMatch(html, /message-new/);
});
