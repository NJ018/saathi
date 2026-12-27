import { after, afterEach, before, test } from 'node:test';
import assert from 'node:assert/strict';
import { tmpdir } from 'node:os';
import React from 'react';
import { JSDOM } from 'jsdom';
import { createServer } from 'vite';
import react from '@vitejs/plugin-react';
import { personas, profile } from './fixtures.js';
import { createGameServer } from './fakeGames.js';
import { createGroupServer } from './fakeGroups.js';
import { createRelaxServer } from './fakeRelax.js';
import { createDiaryServer } from './fakeDiary.js';
import { createMoodServer } from './fakeMoods.js';
import * as fakeQuiz from './fakeQuiz.js';

const dom = new JSDOM('<!doctype html><html><body></body></html>', { url: 'http://localhost:5173' });
for (const key of ['window', 'document', 'navigator', 'HTMLElement', 'HTMLDialogElement', 'localStorage', 'sessionStorage', 'DOMException']) {
  Object.defineProperty(globalThis, key, { configurable: true, value: key === 'window' ? dom.window : dom.window[key] });
}
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
globalThis.requestAnimationFrame = fn => setTimeout(fn, 0);
window.scrollTo = () => {};
HTMLElement.prototype.scrollIntoView = () => {};
HTMLDialogElement.prototype.showModal = function () { this.setAttribute('open', ''); };
HTMLDialogElement.prototype.close = function () { this.removeAttribute('open'); };
const { act, configure, getConfig, render, screen, fireEvent, waitFor, cleanup, within } = await import('@testing-library/react');
// For slow machines. React runs effects, such as moving focus or saving, a little after the update that a
// `find` or `waitFor` was waiting for, so let it finish what it has queued before the test goes on.
const { asyncWrapper } = getConfig();
configure({
  asyncUtilTimeout: 5000,
  asyncWrapper: callback => asyncWrapper(async () => {
    const result = await callback();
    for (let turn = 0; turn < 10; turn += 1) await new Promise(setImmediate);
    return result;
  }),
});
let server;
let App;
let VoiceRecorder;
let features;
let ludoSpeeds;
let choicePaceSettings;
let cluePaceSettings;
let groupPaceSettings;
let localDay;
let gameCatalogue;
// Removing an account's data from this browser reloads the page; here it is counted instead.
let deviceData;
let reloads = 0;
// Account deletion leaves for its status page with a full page load; here the destinations are listed.
let accountDeletion;
let left = [];
let logoutFails = false;
const gameIdByName = name => gameCatalogue.find(game => game.name === name)?.id;
let autosavePause;
let trackStops = 0;
let requests = [];
let permissionDenied = false;
let holdReply;
let loungeAudio;
// The server's answer when spoken replies are switched off (TTS_ENABLED=false).
let speechOff = false;
let microphoneTrack;
let mobile = false;
let systemReduceMotion = false;
let systemDark = false;
// Set to try one screen width; otherwise every width query follows `mobile`.
let viewportWidth;
const fitsWidth = query => viewportWidth <= Number(/max-width:\s*(\d+)px/.exec(query)?.[1] ?? Infinity);
window.matchMedia = query => ({ matches: query.includes('prefers-reduced-motion') ? systemReduceMotion : query.includes('prefers-color-scheme') ? systemDark
  : viewportWidth ? fitsWidth(query) : mobile,
  addEventListener() {}, removeEventListener() {} });
let savedDetails = [];
let memoryRequests = [];
let memoryBodies = [];
let memoryPaused = false;
let failedMemoryScopes = new Set();
let failedMemoryActions = new Set();
const testAccount = { id: "supabase:test-account", email: "saathi-test@gmail.com" };
let currentAccount = testAccount;
let codesRequested = [];
// The account's sign-in sessions and any recent email-code confirmation (S11, S12).
const newAuthSessions = () => ({ grant: null, codes: [], list: [
  { id: 'current-session', current: true, client: 'Chrome on macOS', created_at: '2026-12-20T10:00:00Z', last_seen_at: '2026-12-26T09:00:00Z', expires_at: '2027-01-19T10:00:00Z' },
  { id: 'phone-session', current: false, client: 'Safari on iPhone', created_at: '2026-12-21T08:00:00Z', last_seen_at: '2026-12-25T20:00:00Z', expires_at: '2027-01-20T08:00:00Z' },
  { id: 'old-session', current: false, client: null, created_at: null, last_seen_at: null, expires_at: '2027-01-02T08:00:00Z' },
] });
let authSessions = newAuthSessions();
// The account's server export (S16): categories that fail, and every export request seen.
let exportFailures = new Set();
let exportRequests = [];
let profiles = new Map([[testAccount.id, profile]]);
// Conversation context the server keeps, by companion, and what was deleted or started fresh.
const newContext = () => ({ companions: { aarav: 2, maa: 1 }, deletes: [], restarts: [], generation: 1 });
let context = newContext();
// Account deletion: whether the server can, what it accepted, and whether the answer is lost on the way back.
const newDeletion = () => ({ available: false, accepted: null, requests: [], lookups: [], loseAnswer: false, refuse: null });
let deletion = newDeletion();
// Scripted chat failures ('network' or { status, body, headers }) and extra reply fields.
let chatFailures = [];
let replyExtras = {};
let online = true;
let games = createGameServer();
const newGroupServer = () => createGroupServer(personas, { adult: () => (profiles.get(currentAccount?.id)?.age ?? 0) >= 18 });
let groups = newGroupServer();
const newRelaxServer = () => createRelaxServer({ adult: () => (profiles.get(currentAccount?.id)?.age ?? 0) >= 18 });
let relax = newRelaxServer();
const newDiaryServer = () => createDiaryServer({ adult: () => (profiles.get(currentAccount?.id)?.age ?? 0) >= 18 });
let diary = newDiaryServer();
const newMoodServer = () => createMoodServer({ adult: () => (profiles.get(currentAccount?.id)?.age ?? 0) >= 18 });
let moodCloud = newMoodServer();
let relaxAudio = [];
Object.defineProperty(navigator, 'onLine', { configurable: true, get: () => online });

class FakeRecorder {
  state = 'inactive';
  mimeType = 'audio/webm';
  start() { this.state = 'recording'; }
  stop() { this.state = 'inactive'; queueMicrotask(() => { this.ondataavailable?.({ data: new Blob(['recorded-voice'], { type: this.mimeType }) }); this.onstop?.(); }); }
}
globalThis.MediaRecorder = FakeRecorder;
Object.defineProperty(navigator, 'mediaDevices', { configurable: true, value: { async getUserMedia() {
  if (permissionDenied) throw new DOMException('Denied', 'NotAllowedError');
  microphoneTrack = { enabled: true, stop() { trackStops++; } };
  return { getTracks: () => [microphoneTrack] };
} } });

before(async () => {
  server = await createServer({ configFile: false, cacheDir: `${tmpdir()}/saathi-interaction-cache-${process.pid}`, plugins: [react()], server: { middlewareMode: true, hmr: false, ws: false } });
  App = (await server.ssrLoadModule('/src/App.jsx')).default;
  VoiceRecorder = (await server.ssrLoadModule('/src/components/VoiceRecorder.jsx')).default;
  // The same module App reads, so a test can switch the deferred Voice Lounge back on.
  features = (await server.ssrLoadModule('/src/lib/features.js')).features;
  features.voiceLounge = false;
  ludoSpeeds = (await server.ssrLoadModule('/src/lib/games/ludoPace.js')).SPEEDS;
  // Autosave is off unless a test turns it on; when one does, it shouldn't wait seconds.
  autosavePause = (await server.ssrLoadModule('/src/components/diary/DiaryEditor.jsx')).AUTOSAVE_PAUSE;
  Object.assign(autosavePause, { device: 30, cloud: 30 });
  choicePaceSettings = (await server.ssrLoadModule('/src/lib/games/wouldYouRather.js')).CHOICE_PACE;
  choicePace([0, 0]);
  cluePaceSettings = (await server.ssrLoadModule('/src/lib/games/twentyQuestions.js')).CLUE_PACE;
  cluePace([0, 0]);
  groupPaceSettings = (await server.ssrLoadModule('/src/lib/groups.js')).GROUP_PACE;
  localDay = (await server.ssrLoadModule('/src/lib/dates.js')).localDay;
  gameCatalogue = (await server.ssrLoadModule('/src/lib/games.js')).games;
  deviceData = await server.ssrLoadModule('/src/lib/deviceData.js');
  deviceData.page.reload = () => { reloads += 1; };
  accountDeletion = await server.ssrLoadModule('/src/lib/accountDeletion.js');
  accountDeletion.leave.to = href => { left.push(href); };
  groupPace([0, 0]);
  globalThis.fetch = async (url, options) => {
    if (url.startsWith('/audio/relax/')) { relaxAudio.push(url); return new Response(new ArrayBuffer(8)); }
    if (url.endsWith('/personas')) return new Response(JSON.stringify(speechOff ? personas.map(group => ({ ...group,
      characters: group.characters.map(character => ({ ...character, voice_enabled: false, lounge_voices: [] })) })) : personas));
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
    if (new URL(url).pathname.startsWith('/auth/recent/') || new URL(url).pathname.startsWith('/auth/sessions') || url.endsWith('/auth/logout-all')) {
      assert.equal(options?.headers?.get('X-Saathi-Account'), currentAccount.id);
      const path = new URL(url).pathname;
      const body = options.body ? JSON.parse(options.body) : {};
      const needs = () => authSessions.grant === 'sessions' ? null
        : new Response(JSON.stringify({ detail: 'Confirm it’s you with a code from your email first.', code: 'recent_auth_required', purpose: 'sessions' }), { status: 403 });
      if (path === '/auth/recent/request') { authSessions.codes.push(body.purpose); return new Response('{"ok":true}'); }
      if (path === '/auth/recent/verify') {
        if (body.code !== '012345') return new Response('{"detail":"That code is invalid or expired. Check it or request a new one."}', { status: 400 });
        authSessions.grant = body.purpose;
        return new Response(JSON.stringify({ purpose: body.purpose, valid_for: 600 }));
      }
      if (path === '/auth/sessions') return new Response(JSON.stringify({ sessions: authSessions.list }));
      const refused = needs();
      if (refused) return refused;
      if (path === '/auth/sessions/revoke-others') {
        const revoked = authSessions.list.filter(item => !item.current).length;
        authSessions.list = authSessions.list.filter(item => item.current);
        return new Response(JSON.stringify({ revoked }));
      }
      if (path === '/auth/logout-all') { currentAccount = null; return new Response(JSON.stringify({ revoked: authSessions.list.length })); }
      authSessions.list = authSessions.list.filter(item => item.id !== decodeURIComponent(path.split('/')[3]));
      return new Response('{"ok":true}');
    }
    if (new URL(url).pathname.startsWith('/account/export')) {
      assert.equal(options.headers.get('X-Saathi-Account'), currentAccount.id);
      const { pathname, searchParams } = new URL(url);
      exportRequests.push(`${pathname}${searchParams.size ? `?${searchParams}` : ''}`);
      // Export requests only read: nothing kept in the browser is sent.
      assert.equal(options.method ?? 'GET', 'GET');
      assert.equal(options.body, undefined);
      if (authSessions.grant !== 'export') {
        return new Response(JSON.stringify({ detail: 'Confirm it’s you with a code from your email first.', code: 'recent_auth_required', purpose: 'export' }), { status: 403 });
      }
      if (pathname === '/account/export') {
        return new Response(JSON.stringify({ format: 'saathi-server-export', version: 1, generated_at: '2026-12-26T10:00:00Z',
          account: { id: currentAccount.id, email: currentAccount.email },
          categories: [{ name: 'account', description: 'Profile', paged: false }, { name: 'diary', description: 'Cloud diary', paged: true },
            { name: 'conversations', description: 'Conversation context', paged: true }],
          excluded: ['Sign-in tokens, their hashes and email codes'], limitations: ['Latest snapshot only'] }));
      }
      const name = pathname.split('/').at(-1);
      if (exportFailures.has(name)) return new Response('{"detail":"Something went wrong on our side."}', { status: 500 });
      const pages = { account: [[{ profile: { preferred_name: 'Asha' } }]], diary: [[{ id: 'cloud-1', body: 'Cloud entry one' }], [{ id: 'cloud-2', body: 'Cloud entry two' }]],
        conversations: [[{ persona: 'aarav', messages: [{ role: 'user', text: 'Server context line' }] }]] };
      const index = Number(searchParams.get('cursor') ?? 0);
      return new Response(JSON.stringify({ category: name, items: pages[name][index],
        next_cursor: index + 1 < pages[name].length ? String(index + 1) : null, not_included: [] }));
    }
    if (url.endsWith('/auth/logout')) {
      assert.equal(options.headers.get('X-Saathi-Account'), currentAccount.id);
      if (logoutFails) return new Response('{"detail":"JoySide AI couldn’t be reached."}', { status: 503 });
      currentAccount = null;
      return new Response('{"ok":true}');
    }
    if (url.endsWith('/profile')) {
      assert.equal(options.headers.get('X-Saathi-Account'), currentAccount.id);
      if (options.method === 'PUT') {
        // Like the server: a save that names the version it read is refused if the profile changed since.
        const { expected, ...saved } = JSON.parse(options.body);
        const current = profiles.get(currentAccount.id) || null;
        if (expected && JSON.stringify(expected) !== JSON.stringify(current && { preferred_name: current.preferred_name,
          age: current.age, gender: current.gender ?? null, preferred_language: current.preferred_language ?? 'english',
          hindi_address: current.hindi_address ?? 'neutral' })) {
          return new Response(JSON.stringify({ detail: 'Your profile was changed somewhere else. Review the latest version, then save again.',
            code: 'profile_changed', current }), { status: 409 });
        }
        profiles.set(currentAccount.id, saved);
      }
      return new Response(JSON.stringify(profiles.get(currentAccount.id) || null));
    }
    if (new URL(url).pathname.startsWith('/chat/conversations')) {
      assert.equal(options.headers.get('X-Saathi-Account'), currentAccount.id);
      const path = new URL(url).pathname;
      const body = options.body ? JSON.parse(options.body) : {};
      const total = () => Object.values(context.companions).reduce((sum, count) => sum + count, 0);
      if (path === '/chat/conversations') return new Response(JSON.stringify({ companions: context.companions, total: total() }));
      if (path === '/chat/conversations/delete') {
        // Like the server: deleting server context needs a recent code for "conversations" on this session.
        if (authSessions.grant !== 'conversations') {
          return new Response(JSON.stringify({ detail: 'Confirm it’s you with a code from your email first.', code: 'recent_auth_required', purpose: 'conversations' }), { status: 403 });
        }
        context.deletes.push(body);
        const deleted = body.scope === 'all' ? total() : context.companions[body.persona] ?? 0;
        context.companions = body.scope === 'all' ? {} : Object.fromEntries(Object.entries(context.companions).filter(([key]) => key !== body.persona));
        return new Response(JSON.stringify({ deleted, pending: 0 }));
      }
      context.restarts.push(body);
      context.generation += 1;
      return new Response(JSON.stringify({ context_generation: context.generation }));
    }
    if (new URL(url).pathname.startsWith('/account/deletion')) {
      const path = new URL(url).pathname;
      const json = (value, status = 200) => new Response(JSON.stringify(value), { status });
      const status = () => ({ state: 'in_progress', step: 'received', requested_at: deletion.accepted.at, completed_at: null, available_until: null });
      if (path === '/account/deletion/status') {
        // Followed without a session: no cookie, no account header, the token in its own header.
        assert.equal(options.credentials, 'omit');
        assert.equal(options.headers.get('X-Saathi-Account'), null);
        const token = options.headers.get('X-Saathi-Deletion-Token');
        deletion.lookups.push(token);
        return token && token === deletion.accepted?.token ? json(status())
          : json({ detail: 'This deletion status link isn’t valid, or has expired.', code: 'not_found' }, 404);
      }
      assert.equal(options.headers.get('X-Saathi-Account'), currentAccount.id);
      if ((options.method ?? 'GET') === 'GET') return json({ available: deletion.available, confirmation: 'delete my account' });
      const body = JSON.parse(options.body);
      deletion.requests.push(body);
      if (deletion.refuse) return json(deletion.refuse.body, deletion.refuse.status);
      if (authSessions.grant !== 'delete_account') {
        return json({ detail: 'Confirm it’s you with a code from your email first.', code: 'recent_auth_required', purpose: 'delete_account' }, 403);
      }
      assert.match(body.status_token, /^[A-Za-z0-9_-]{43}$/);
      if (deletion.dropRequest) throw new TypeError('Failed to fetch');           // never reached the server
      // Like the server: spaces and case don't matter.
      if (body.confirmation.split(/\s+/).filter(Boolean).join(' ').toLowerCase() !== 'delete my account') return json({ detail: 'Type "delete my account" to confirm.', code: 'confirmation_required' }, 422);
      // Accepted: the confirmation is used up and every session ends.
      authSessions.grant = null;
      deletion.accepted = { token: body.status_token, at: '2026-12-26T10:00:00Z' };
      currentAccount = null;
      if (deletion.loseAnswer) throw new TypeError('Failed to fetch');
      return json({ ...status(), replayed: false }, 202);
    }
    if (new URL(url).pathname.startsWith('/memories')) {
      const path = new URL(url);
      const body = options.body ? JSON.parse(options.body) : {};
      const persona = path.searchParams.get('persona') ?? body.persona;
      const id = path.pathname.split('/')[2];
      const method = options.method ?? 'GET';
      assert.equal(options.headers.get('X-Saathi-Account'), currentAccount.id);
      memoryRequests.push({ method, persona, id });
      memoryBodies.push(body);
      const inScope = item => (item.persona ?? 'aarav') === persona;
      const json = (value, status = 200) => new Response(JSON.stringify(value), { status });
      const later = days => new Date(Date.now() + days * 86_400_000).toISOString();
      if (failedMemoryActions.has(method)) return new Response('{"detail":"The change could not be saved"}', { status: 503 });
      if (id === 'summary') {
        const counts = new Map();
        for (const item of savedDetails) counts.set(item.persona ?? 'aarav', (counts.get(item.persona ?? 'aarav') ?? 0) + 1);
        const adult = (profiles.get(currentAccount.id)?.age ?? 0) >= 18;
        return json({ paused: memoryPaused, companions: [...counts].map(([key, count]) => ({ persona: key, count, kept: 0,
          accessible: adult || !['kiara', 'aditya'].includes(key), known: true })), limits: { keep_days: [30, 90, 365] } });
      }
      if (id === 'settings') {
        if (method === 'PUT') memoryPaused = body.paused;
        return json({ paused: memoryPaused });
      }
      if (id === 'export') return json({ format: 'saathi-saved-details', version: 1, details: savedDetails, not_included: [] });
      if (id === 'forget-all') { savedDetails = []; return json({ ok: true }); }
      if (method === 'POST') {
        if (/medicine/i.test(body.quote)) return json({ detail: 'This looks like something companions shouldn’t keep.', code: 'invalid_detail', reason: 'not_allowed' }, 422);
        const same = savedDetails.find(item => inScope(item) && item.quote.toLowerCase() === body.quote.toLowerCase());
        if (same) return json(same);
        const created = { id: `written-${savedDetails.length + 1}`, persona, kind: body.kind, quote: body.quote, shared: body.shared, kept: true,
          origin: 'manual', version: 1, created_at: new Date().toISOString(), expires_at: later(body.keep_days), edited_at: null };
        savedDetails = [...savedDetails, created];
        return json(created, 201);
      }
      if (method === 'PATCH') {
        const item = savedDetails.find(entry => entry.id === id && inScope(entry));
        if (!item) return json({ detail: 'saved detail not found' }, 404);
        if (body.version !== (item.version ?? 1)) return json({ detail: 'This detail changed.', code: 'version_conflict', current: item }, 409);
        const edited = body.quote !== undefined || body.kind !== undefined;
        const next = { ...item, ...(body.quote !== undefined ? { quote: body.quote } : {}), ...(body.kind !== undefined ? { kind: body.kind } : {}),
          version: (item.version ?? 1) + 1, kept: item.kept || edited || body.keep_days !== undefined,
          ...(edited ? { edited_at: new Date().toISOString() } : {}), ...(body.keep_days ? { expires_at: later(body.keep_days) } : {}) };
        savedDetails = savedDetails.map(entry => entry === item ? next : entry);
        return json(next);
      }
      if (method === 'PUT') {
        savedDetails = savedDetails.map(item => item.id === id && inScope(item) ? { ...item, shared: body.shared, version: (item.version ?? 1) + 1 } : item);
        const changed = savedDetails.find(item => item.id === id && inScope(item));
        return new Response(JSON.stringify({ shared: body.shared, ...(changed ? { version: changed.version } : {}) }));
      }
      if (method === 'DELETE') {
        savedDetails = savedDetails.filter(item => !inScope(item) || (id && item.id !== id));
        return new Response(JSON.stringify({ ok: true }));
      }
      if (failedMemoryScopes.has(persona)) return new Response('{"detail":"Temporarily unavailable"}', { status: 503 });
      return new Response(JSON.stringify(savedDetails.filter(inScope)));
    }
    // Like a browser, a cancelled request is rejected (and never sent if cancelled straight away).
    await null;
    options?.signal?.throwIfAborted();
    const game = await games.handle(url, options);
    options?.signal?.throwIfAborted();
    if (game) return game;
    const room = await groups.handle(url, options);
    options?.signal?.throwIfAborted();
    if (room) return room;
    const calm = await relax.handle(url, options);
    if (calm) return calm;
    const journal = await diary.handle(url, options);
    if (journal) return journal;
    const mood = await moodCloud.handle(url, options);
    if (mood) return mood;
    const voice = url.endsWith('/chat/voice');
    requests.push(voice ? Object.fromEntries(options.body) : JSON.parse(options.body));
    if (chatFailures.length) {
      const failure = chatFailures.shift();
      if (failure === 'network') throw new TypeError('Failed to fetch');
      return new Response(JSON.stringify(failure.body), { status: failure.status, headers: failure.headers });
    }
    if (holdReply && requests.at(-1).persona === holdReply.persona) await holdReply.promise;
    return new Response(JSON.stringify({ reply: 'I hear you. Tell me more.', transcript: voice ? 'My recorded thought' : null, audio_b64: voice ? loungeAudio ?? null : null, crisis: false, ai_notice: null, ...replyExtras }));
  };
});
afterEach(() => { cleanup(); window.history.replaceState(null, '', '/'); localStorage.clear(); sessionStorage.clear(); context = newContext(); deletion = newDeletion(); left = []; requests = []; savedDetails = []; memoryRequests = []; memoryBodies = []; memoryPaused = false; failedMemoryScopes.clear(); failedMemoryActions.clear(); trackStops = 0; permissionDenied = false; holdReply = undefined; loungeAudio = undefined; speechOff = false; features.voiceLounge = false; microphoneTrack = undefined; mobile = false; viewportWidth = undefined; systemReduceMotion = false; systemDark = false; currentAccount = testAccount; codesRequested = []; authSessions = newAuthSessions(); exportFailures = new Set(); exportRequests = []; reloads = 0; logoutFails = false; profiles = new Map([[testAccount.id, profile]]); chatFailures = []; replyExtras = {}; online = true; games = createGameServer(); groups = newGroupServer(); relax = newRelaxServer(); diary = newDiaryServer(); moodCloud = newMoodServer(); ludoPace(1); choicePace([0, 0]); cluePace([0, 0]); groupPace([0, 0]); });
after(async () => { await server?.close(); dom.window.close(); });

function mainNavigation() {
  return within(screen.getByRole('navigation', { name: 'Main navigation' }));
}

function visit(name) {
  fireEvent.click(mainNavigation().getByRole('link', { name, exact: true }));
}

function visitSetting(name) {
  fireEvent.click(within(screen.getByRole('navigation', { name: 'Settings sections' })).getByRole('link', { name, exact: true }));
}

function companions() {
  return within(screen.getByRole('navigation', { name: 'Your companions' }));
}

async function enterChat(name = 'Aarav') {
  await screen.findByRole('navigation', { name: 'Your companions' });
  fireEvent.click(await companions().findByRole('button', { name: new RegExp(`^${name} `) }));
  await screen.findByRole('heading', { name, exact: true });
  await screen.findByRole('textbox', { name: 'Your message' });
}

function messages() {
  return within(screen.getByRole('log', { name: 'Conversation messages' }));
}

function send(text) {
  fireEvent.change(screen.getByRole('textbox', { name: 'Your message' }), { target: { value: text } });
  fireEvent.click(screen.getByRole('button', { name: 'Send message' }));
}

function seedChats(chats) {
  localStorage.setItem(`saathi_chats:${testAccount.id}`, JSON.stringify(chats));
}

function savedChat(id, personaKey, text, updatedAt = Date.now()) {
  return { id, personaKey, updatedAt, messages: [{ id: `${id}-message`, from: 'me', text, createdAt: updatedAt }] };
}

test('email code sign-in restores a session after reopening and isolates local history', async () => {
  currentAccount = null;
  window.history.replaceState(null, '', '/my-diary');
  profiles.clear();
  localStorage.setItem(`saathi_name:${testAccount.id}`, JSON.stringify('Previously saved name'));
  const first = render(React.createElement(App));
  fireEvent.click(await screen.findByRole('button', { name: 'Sign in' }));
  fireEvent.change(screen.getByRole('textbox', { name: 'Email address' }), { target: { value: testAccount.email } });
  fireEvent.click(screen.getByRole('button', { name: 'Send code' }));
  const codeInput = await screen.findByRole('textbox', { name: 'Email code' });
  assert.deepEqual(codesRequested, [testAccount.email]);
  // The same words whether or not the address has an account, so invite-only sign-in reveals nothing.
  assert.ok(screen.getByText(`If ${testAccount.email} can sign in to JoySide AI, a one-time code is on its way. It can take a minute to arrive.`));
  fireEvent.change(codeInput, { target: { value: '012345' } });
  fireEvent.click(screen.getByRole('button', { name: 'Verify code' }));
  const preferredName = await screen.findByRole('textbox', { name: 'Preferred name' });
  assert.equal(preferredName.value, 'Previously saved name');
  fireEvent.change(preferredName, { target: { value: 'Dev' } });
  fireEvent.change(screen.getByRole('spinbutton', { name: 'Age' }), { target: { value: '27' } });
  fireEvent.change(screen.getByRole('combobox', { name: 'Conversation language' }), { target: { value: 'hinglish' } });
  fireEvent.click(screen.getByRole('button', { name: 'Continue to chats' }));
  await screen.findByRole('heading', { name: 'Welcome, Dev' });
  assert.equal(window.location.pathname, '/chats');
  assert.equal(requests.length, 0);
  await enterChat();
  assert.ok(screen.getByText('Namaste from Aarav'));
  assert.equal(profiles.get(testAccount.id).gender, null);
  fireEvent.change(screen.getByRole('textbox', { name: 'Your message' }), { target: { value: 'A private conversation' } });
  fireEvent.click(screen.getByRole('button', { name: 'Send message' }));
  await messages().findByText('I hear you. Tell me more.');
  first.unmount();
  const reopened = render(React.createElement(App));
  await screen.findByRole('heading', { name: 'Aarav', exact: true });
  assert.ok(messages().getByText('A private conversation'));
  fireEvent.click(screen.getByRole('button', { name: 'Your profile' }));
  fireEvent.click(screen.getByRole('button', { name: 'Sign out' }));
  await screen.findByRole('button', { name: 'Sign in' });
  reopened.unmount();
  currentAccount = { id: 'supabase:another-account', email: 'another@example.com' };
  profiles.set(currentAccount.id, profile);
  render(React.createElement(App));
  await enterChat();
  assert.ok(!screen.queryByText('A private conversation'));
});

test('the sidebar shows eligible companions, searches by role, and keeps real conversations first', async () => {
  profiles.set(testAccount.id, { ...profile, age: 17 });
  seedChats([savedChat('past-partner', 'partner', 'Age restricted', Date.now()),
    savedChat('maa-thread', 'maa', 'A little update', Date.now() - 60_000)]);
  render(React.createElement(React.StrictMode, null, React.createElement(App)));
  await screen.findByRole('heading', { name: 'Maa', exact: true });
  assert.equal(companions().getAllByRole('button').length, 7);
  assert.ok(companions().getAllByRole('button')[0].textContent.includes('Maa'));
  assert.equal(companions().getAllByRole('button')[0].getAttribute('aria-current'), 'true');
  assert.equal(companions().queryByRole('button', { name: /^(Aditya|Kiara) / }), null);
  assert.equal(screen.queryByText('Age restricted'), null);
  const search = screen.getByRole('searchbox', { name: 'Search companions' });
  fireEvent.change(search, { target: { value: 'elder brother' } });
  assert.equal(companions().getAllByRole('button').length, 1);
  assert.ok(companions().getByRole('button', { name: /^Arjun Bhaiya / }));
  fireEvent.change(search, { target: { value: 'nothing matches' } });
  assert.ok(screen.getByText('No companions match your search.'));
  fireEvent.change(search, { target: { value: '' } });
  await enterChat();
  assert.equal(JSON.parse(localStorage.getItem(`saathi_chats:${testAccount.id}`)).length, 2, 'opening a companion must not allocate a thread');
  send('A thoughtful day');
  await messages().findByText('I hear you. Tell me more.');
  assert.equal(requests[0].message, 'A thoughtful day');
  assert.equal(requests[0].persona, 'aarav');
  assert.ok(requests[0].conversation_id);
  assert.ok(companions().getAllByRole('button')[0].textContent.includes('Aarav'));
  assert.ok(companions().getByText('I hear you. Tell me more.'));
  assert.equal(companions().queryByText('Unread reply'), null);
});

test('profile and voice preferences still update the existing chat request fields', async () => {
  render(React.createElement(App));
  await enterChat();
  fireEvent.click(screen.getByRole('button', { name: 'Your profile' }));
  fireEvent.change(screen.getByRole('textbox', { name: 'Preferred name' }), { target: { value: 'Test friend' } });
  fireEvent.click(screen.getByRole('button', { name: 'Save preferences' }));
  await waitFor(() => assert.ok(!screen.queryByRole('dialog'), 'Profile editor should close after saving'));
  assert.equal(profiles.get(testAccount.id).preferred_name, 'Test friend');
  const voiceToggle = screen.getByRole('button', { name: 'Occasional voice replies' });
  fireEvent.click(voiceToggle);
  assert.equal(voiceToggle.getAttribute('aria-pressed'), 'false');
  visit('Settings');
  visitSetting('Voice');
  assert.equal(screen.getByRole('switch', { name: /Voice Replies/ }).checked, false);
  fireEvent.change(screen.getByRole('combobox', { name: 'Playback speed' }), { target: { value: '1.15' } });
  visitSetting('History and memory');
  fireEvent.click(screen.getByRole('switch', { name: /Remember our conversations/ }));
  visit('Chats');
  send('A fresh thought');
  await messages().findByText('I hear you. Tell me more.');
  assert.equal(requests[0].remember, false);
  assert.equal(requests[0].voice_replies, false);
  assert.equal(requests[0].user_name, undefined);
  assert.equal(requests[0].is_adult, undefined);
  assert.deepEqual(JSON.parse(localStorage.getItem(`saathi_chats:${testAccount.id}`)), []);
});

test('only the preferred adult partner appears and switching preserves both partner histories', async () => {
  profiles.set(testAccount.id, { ...profile, age: 18, gender: 'woman' });
  const first = render(React.createElement(App));
  await enterChat('Aditya');
  assert.equal(companions().queryByRole('button', { name: /^Kiara / }), null);
  send('Only for Aditya');
  await messages().findByText('I hear you. Tell me more.');
  visit('Settings');
  visitSetting('Companions');
  fireEvent.change(screen.getByRole('combobox', { name: /Partner companion/ }), { target: { value: 'kiara' } });
  visit('Chats');
  await enterChat('Kiara');
  assert.equal(companions().queryByRole('button', { name: /^Aditya / }), null);
  assert.equal(messages().queryByText('Only for Aditya'), null);
  send('Only for Kiara');
  await messages().findByText('I hear you. Tell me more.');
  assert.notEqual(requests[0].conversation_id, requests[1].conversation_id);
  first.unmount();
  render(React.createElement(App));
  await screen.findByRole('heading', { name: 'Kiara', exact: true });
  assert.ok(messages().getByText('Only for Kiara'));
  visit('Settings');
  visitSetting('Companions');
  fireEvent.change(screen.getByRole('combobox', { name: /Partner companion/ }), { target: { value: 'aditya' } });
  visit('Chats');
  await enterChat('Aditya');
  assert.ok(messages().getByText('Only for Aditya'));
  assert.equal(messages().queryByText('Only for Kiara'), null);
});

test('legacy and earlier threads remain accessible in their own companion chat', async () => {
  seedChats([savedChat('legacy', 'friend', 'An older thought'),
    savedChat('earlier', 'aarav', 'First Aarav thread', Date.now() - 60_000),
    savedChat('for-meera', 'meera', 'Meera’s own thread', Date.now() - 120_000)]);
  render(React.createElement(App));
  await screen.findByRole('heading', { name: 'Aarav', exact: true });
  assert.ok(messages().getByText('An older thought'));
  send('Aarav again');
  await messages().findByText('I hear you. Tell me more.');
  assert.equal(requests[0].conversation_id, 'legacy');
  fireEvent.change(screen.getByRole('combobox', { name: 'Conversation' }), { target: { value: 'earlier' } });
  assert.ok(messages().getByText('First Aarav thread'));
  send('In the earlier thread');
  await messages().findByText('I hear you. Tell me more.');
  assert.equal(requests[1].conversation_id, 'earlier');
  await enterChat('Meera');
  assert.ok(messages().getByText('Meera’s own thread'));
  assert.equal(messages().queryByText('An older thought'), null);
  await enterChat();
  assert.ok(messages().getByText('In the earlier thread'));
  assert.equal(JSON.parse(localStorage.getItem(`saathi_chats:${testAccount.id}`)).length, 3);
});

test('a reply becomes unread only if it arrives while another companion is open', async () => {
  let reply;
  holdReply = { persona: 'aarav', promise: new Promise(resolve => { reply = resolve; }) };
  render(React.createElement(App));
  await enterChat();
  send('Reply after I switch');
  await messages().findByRole('status', { name: 'Aarav is typing…' });
  await enterChat('Meera');
  assert.equal(companions().queryByText('Unread reply'), null);
  send('A separate request for Meera');
  await messages().findByText('I hear you. Tell me more.');
  assert.equal(companions().queryByText('Unread reply'), null);
  reply();
  await within(companions().getByRole('button', { name: /^Aarav / })).findByText('Unread reply');
  await enterChat();
  assert.ok(messages().getByText('I hear you. Tell me more.'));
  assert.equal(companions().queryByText('Unread reply'), null);
});

test('mobile starts on the list, opens a full-screen conversation and returns to the list', async () => {
  mobile = true;
  seedChats([savedChat('most-recent', 'maa', 'Previously with Maa')]);
  const { container } = render(React.createElement(App));
  await screen.findByRole('navigation', { name: 'Your companions' });
  await companions().findByRole('button', { name: /^Maa / });
  assert.equal(screen.queryByRole('textbox', { name: 'Your message' }), null);
  assert.equal(container.querySelector('.workspace-chat-open'), null);
  await enterChat('Maa');
  assert.ok(container.querySelector('.workspace-chat-open'));
  assert.ok(messages().getByText('Previously with Maa'));
  fireEvent.click(screen.getByRole('button', { name: 'Back to companions' }));
  assert.equal(screen.queryByRole('textbox', { name: 'Your message' }), null);
  assert.equal(container.querySelector('.workspace-chat-open'), null);
  assert.equal(document.activeElement.id, 'companion-heading');
});

test('voice recording previews, uploads, and replays the sent note for the current visit', async () => {
  let reply;
  holdReply = { persona: 'aarav', promise: new Promise(resolve => { reply = resolve; }) };
  const view = render(React.createElement(App));
  await enterChat();
  fireEvent.click(screen.getByRole('button', { name: 'Record a voice message' }));
  fireEvent.click(screen.getByRole('button', { name: 'Start recording' }));
  await screen.findByText('Recording…');
  fireEvent.click(screen.getByRole('button', { name: 'Stop & preview' }));
  await screen.findByText('Ready to send');
  assert.ok(await screen.findByRole('button', { name: 'Play voice note' }));
  assert.equal(trackStops, 1);
  fireEvent.click(screen.getByRole('button', { name: 'Send recording' }));
  await messages().findByRole('status', { name: 'Working on your voice note…' });
  reply();
  await messages().findByText('I hear you. Tell me more.');
  assert.ok(messages().getByRole('button', { name: 'Play voice note' }));
  assert.equal(requests[0].audio.size, 'recorded-voice'.length);
  assert.doesNotMatch(localStorage.getItem(`saathi_chats:${testAccount.id}`), /blob:|recorded-voice/);
  view.unmount();
  render(React.createElement(App));
  await screen.findByRole('log', { name: 'Conversation messages' });
  assert.ok(messages().getByText('My recorded thought'));
  assert.equal(messages().queryByRole('button', { name: 'Play voice note' }), null);
});

test('cancelling a recording stops the microphone and does not send a message', async () => {
  let cancelled = false;
  const view = render(React.createElement(VoiceRecorder, { onCancel: () => { cancelled = true; }, onRecorded: () => assert.fail('Cancelled recordings must not be sent') }));
  fireEvent.click(screen.getByRole('button', { name: 'Start recording' }));
  await screen.findByText('Recording…');
  fireEvent.click(screen.getByRole('button', { name: 'Cancel', exact: true }));
  assert.equal(cancelled, true);
  assert.ok(trackStops >= 1);
  view.unmount();
});

test('leaving an open mobile chat releases the microphone without sending', async () => {
  mobile = true;
  render(React.createElement(App));
  await enterChat();
  fireEvent.click(screen.getByRole('button', { name: 'Record a voice message' }));
  fireEvent.click(screen.getByRole('button', { name: 'Start recording' }));
  await screen.findByText('Recording…');
  fireEvent.click(screen.getByRole('button', { name: 'Back to companions' }));
  assert.equal(trackStops, 1);
  assert.equal(requests.length, 0);
  await enterChat();
  assert.ok(!screen.queryByRole('region', { name: 'Voice message recorder' }));
});

test('microphone denial is an actionable error and allows retrying', async () => {
  permissionDenied = true;
  render(React.createElement(VoiceRecorder, { onCancel() {}, onRecorded() {} }));
  fireEvent.click(screen.getByRole('button', { name: 'Start recording' }));
  await screen.findByRole('alert');
  assert.match(screen.getByRole('alert').textContent, /Microphone access was denied/);
  assert.equal(screen.getByRole('button', { name: 'Start recording' }).disabled, false);
});

test('saved details are opt-in and can be reviewed and forgotten', async () => {
  savedDetails = [{ id: 'detail-1', kind: 'event', quote: 'My interview is on Friday' }];
  render(React.createElement(App));
  await enterChat();
  visit('Settings');
  visitSetting('History and memory');
  const consent = screen.getByRole('switch', { name: /Save a few details/ });
  assert.equal(consent.checked, false);
  fireEvent.click(consent);
  assert.equal(JSON.parse(localStorage.getItem(`saathi_preferences:${testAccount.id}`)).saveDetails, true);
  fireEvent.click(screen.getByRole('button', { name: 'Manage Memory' }));
  await screen.findByText('My interview is on Friday');
  fireEvent.click(screen.getByRole('button', { name: 'Share My interview is on Friday' }));
  await screen.findByText('Shared with companions');
  fireEvent.click(screen.getByRole('button', { name: 'Make private My interview is on Friday' }));
  await screen.findByText('Private to this companion');
  fireEvent.click(screen.getByRole('button', { name: 'Forget My interview is on Friday' }));
  await screen.findByText('No saved details for this companion.');
  assert.equal(savedDetails.length, 0);
  fireEvent.click(screen.getByRole('button', { name: 'Close dialog' }));
  fireEvent.click(screen.getByRole('switch', { name: /Remember our conversations/ }));
  assert.equal(JSON.parse(localStorage.getItem(`saathi_preferences:${testAccount.id}`)).saveDetails, false);
});

test('Settings saves profile and language with the existing account API and updates partner eligibility', async () => {
  window.history.replaceState(null, '', '/settings');
  seedChats([savedChat('saved', 'aarav', 'An earlier chat')]);
  render(React.createElement(App));
  await screen.findByRole('heading', { name: 'Personal profile' });
  assert.ok(screen.getByRole('heading', { name: 'Preferred conversation language' }));
  const save = screen.getByRole('button', { name: 'Save profile and language' });
  assert.equal(save.disabled, true);
  fireEvent.change(screen.getByRole('textbox', { name: 'Preferred name' }), { target: { value: 'Asha' } });
  fireEvent.change(screen.getByRole('spinbutton', { name: 'Age' }), { target: { value: '17' } });
  fireEvent.change(screen.getByRole('combobox', { name: /Gender/ }), { target: { value: 'nonbinary' } });
  fireEvent.change(screen.getByRole('combobox', { name: 'Conversation language' }), { target: { value: 'hinglish' } });
  fireEvent.click(save);
  await screen.findByText('Profile and language saved to your account.');
  assert.deepEqual(profiles.get(testAccount.id), { ...profile, preferred_name: 'Asha', age: 17, gender: 'nonbinary', preferred_language: 'hinglish' });
  visitSetting('Companions');
  assert.equal(window.location.search, '?section=companions');
  assert.ok(screen.getByText(/Your saved age is below 18/));
  assert.equal(screen.queryByRole('combobox', { name: 'Partner companion' }), null);
  assert.equal(screen.queryByRole('button', { name: /Open (Kiara|Aditya) chat/ }), null);
  assert.deepEqual(JSON.parse(localStorage.getItem(`saathi_chats:${testAccount.id}`)).map(chat => chat.id), ['saved']);
});

test('Settings leaves saved chats intact during temporary use and requires confirmation to clear them', async () => {
  window.history.replaceState(null, '', '/settings?section=history');
  const key = `saathi_chats:${testAccount.id}`;
  seedChats([savedChat('local-copy', 'aarav', 'A saved conversation')]);
  render(React.createElement(App));
  const remember = await screen.findByRole('switch', { name: 'Remember our conversations' });
  fireEvent.click(remember);
  assert.equal(screen.getByRole('switch', { name: 'Save a few details across chats' }).disabled, true);
  assert.equal(JSON.parse(localStorage.getItem(key))[0].id, 'local-copy');
  visit('Chats');
  await enterChat();
  assert.equal(messages().queryByText('A saved conversation'), null);
  send('Temporary chat text');
  await messages().findByText('I hear you. Tell me more.');
  assert.equal(requests.at(-1).remember, false);
  assert.doesNotMatch(localStorage.getItem(key), /Temporary chat text/);
  visit('Settings');
  visitSetting('History and memory');
  fireEvent.click(screen.getByRole('switch', { name: 'Remember our conversations' }));
  visit('Chats');
  assert.ok(await messages().findByText('A saved conversation'));
  assert.equal(messages().queryByText('Temporary chat text'), null);
  visit('Settings');
  visitSetting('History and memory');
  fireEvent.click(screen.getByRole('button', { name: 'Clear saved chats' }));
  let confirmation = within(screen.getByRole('dialog', { name: 'Clear saved chats?' }));
  fireEvent.click(confirmation.getByRole('button', { name: 'Cancel' }));
  assert.equal(JSON.parse(localStorage.getItem(key)).length, 1);
  fireEvent.click(screen.getByRole('button', { name: 'Clear saved chats' }));
  confirmation = within(screen.getByRole('dialog', { name: 'Clear saved chats?' }));
  fireEvent.click(confirmation.getByRole('button', { name: 'Clear chats from this browser' }));
  assert.ok(screen.getByText('Saved chats cleared from this browser.'));
  assert.deepEqual(JSON.parse(localStorage.getItem(key)), []);
});

// Cross-tab safety for consent and saved chats (docs/SETTINGS_PRIVACY.md#cross-tab-preferences-and-chats-s1-s2).
// "Another tab" writes straight to storage; a tab that missed it gets no storage event, like one that was asleep.
const chatsKeyOf = (account = testAccount) => `saathi_chats:${account.id}`;
const deletionsKeyOf = (account = testAccount) => `saathi_chats_deleted:${account.id}`;
const storedChats = (account = testAccount) => JSON.parse(localStorage.getItem(chatsKeyOf(account)) ?? '[]');
const clearedElsewhere = (clearedAt = Date.now(), generation = 1) => {
  localStorage.setItem(deletionsKeyOf(), JSON.stringify({ generation, clearedAt, chats: {}, messages: {} }));
  localStorage.setItem(chatsKeyOf(), '[]');
};
const settingsChanged = /Remember our conversations” was changed in another tab, so this message wasn’t sent/;

test('a tab that missed another tab turning remembering off follows it instead of sending under the old choice', async () => {
  const key = `saathi_preferences:${testAccount.id}`;
  localStorage.setItem(key, JSON.stringify({ remember: true, saveDetails: true }));
  render(React.createElement(App));
  await enterChat();
  send('Remembered thought');
  await messages().findByText('I hear you. Tell me more.');
  assert.deepEqual([requests[0].remember, requests[0].save_details], [true, true]);

  // Another tab turns saved details off: the next request already leaves them off.
  localStorage.setItem(key, JSON.stringify({ ...JSON.parse(localStorage.getItem(key)), saveDetails: false }));
  send('Second thought');
  await waitFor(() => assert.equal(requests.length, 2));
  assert.deepEqual([requests[1].remember, requests[1].save_details], [true, false]);
  await waitFor(() => assert.equal(messages().getAllByText('I hear you. Tell me more.').length, 2));

  // Another tab turns remembering off. Nothing is sent under the old choice, and the text stays.
  localStorage.setItem(key, JSON.stringify({ ...JSON.parse(localStorage.getItem(key)), remember: false }));
  send('Not to be remembered');
  assert.ok(await screen.findByText(settingsChanged));
  assert.equal(screen.getByRole('textbox', { name: 'Your message' }).value, 'Not to be remembered');
  await waitFor(() => assert.ok(!messages().queryByText('Remembered thought')), 'the tab now shows a temporary chat');
  assert.equal(requests.length, 2);
  assert.equal(JSON.parse(localStorage.getItem(key)).remember, false, 'the old choice isn’t written back');

  fireEvent.click(screen.getByRole('button', { name: 'Send message' }));
  await messages().findByText('I hear you. Tell me more.');
  assert.deepEqual([requests[2].remember, requests[2].save_details], [false, false]);
  assert.ok(Array.isArray(requests[2].history));
  assert.doesNotMatch(localStorage.getItem(chatsKeyOf()), /Not to be remembered/);
  assert.ok(!screen.queryByText(settingsChanged));
});

test('a stale tab follows preference changes when it is shown again and never writes an old choice back', async () => {
  const key = `saathi_preferences:${testAccount.id}`;
  window.history.replaceState(null, '', '/settings?section=history');
  render(React.createElement(App));
  const remember = await screen.findByRole('switch', { name: 'Remember our conversations' });
  assert.equal(remember.checked, true);
  localStorage.setItem(key, JSON.stringify({ ...JSON.parse(localStorage.getItem(key)), remember: false, theme: 'dark' }));
  // This tab changes something else before it hears about it.
  visitSetting('Voice');
  fireEvent.change(screen.getByRole('combobox', { name: 'Playback speed' }), { target: { value: '1.15' } });
  assert.deepEqual([JSON.parse(localStorage.getItem(key)).remember, JSON.parse(localStorage.getItem(key)).speed], [false, '1.15']);
  visitSetting('History and memory');
  await waitFor(() => assert.equal(screen.getByRole('switch', { name: 'Remember our conversations' }).checked, false));

  // Turned back on in another tab while this one was hidden: it follows when shown.
  localStorage.setItem(key, JSON.stringify({ ...JSON.parse(localStorage.getItem(key)), remember: true }));
  await act(async () => { window.dispatchEvent(new window.Event('pageshow')); });
  assert.equal(screen.getByRole('switch', { name: 'Remember our conversations' }).checked, true);
  assert.equal(document.documentElement.dataset.theme, 'dark');
});

test('chats cleared in another tab can’t be stored again by a tab that missed it', async () => {
  const other = { id: 'supabase:another-account' };
  const old = Date.now() - 60_000;
  seedChats([savedChat('old', 'aarav', 'An old thought', old)]);
  localStorage.setItem(chatsKeyOf(other), JSON.stringify([savedChat('theirs', 'aarav', 'Another account’s thought', old)]));
  render(React.createElement(App));
  await enterChat();
  assert.ok(messages().getByText('An old thought'));
  clearedElsewhere(Date.now() - 1_000);

  // Still showing the old conversation, this tab sends in it.
  send('Written after the clear');
  await messages().findByText('I hear you. Tell me more.');
  await waitFor(() => assert.ok(!messages().queryByText('An old thought')));
  assert.doesNotMatch(localStorage.getItem(chatsKeyOf()), /An old thought/);
  assert.match(localStorage.getItem(chatsKeyOf()), /Written after the clear/, 'what was written after the clear stays');
  assert.match(localStorage.getItem(chatsKeyOf(other)), /Another account’s thought/, 'other accounts’ chats are untouched');

  // Cleared again, and this time the tab hears about it.
  clearedElsewhere(Date.now(), 2);
  await act(async () => { window.dispatchEvent(new window.StorageEvent('storage', { key: deletionsKeyOf() })); });
  await waitFor(() => assert.ok(!screen.queryByText('Written after the clear')));
  assert.deepEqual(storedChats(), []);
});

test('a reply that arrives after another tab cleared the saved chats is dropped', async () => {
  let reply;
  holdReply = { persona: 'aarav', promise: new Promise(resolve => { reply = resolve; }) };
  render(React.createElement(App));
  await enterChat();
  send('Waiting on this');
  await messages().findByRole('status', { name: 'Aarav is typing…' });
  await waitFor(() => assert.match(localStorage.getItem(chatsKeyOf()), /Waiting on this/));
  clearedElsewhere(Date.now() + 1);
  reply();
  await waitFor(() => assert.ok(!messages().queryByRole('status', { name: 'Aarav is typing…' })));
  assert.ok(!messages().queryByText('I hear you. Tell me more.'));
  assert.deepEqual(storedChats(), [], 'the late reply brings nothing back');
  await act(async () => { window.dispatchEvent(new window.StorageEvent('storage', { key: chatsKeyOf() })); });
  await waitFor(() => assert.ok(!screen.queryByText('Waiting on this')));
  assert.deepEqual(storedChats(), []);
});

test('a tab open before this account’s data was removed in another tab can’t save it again, and reloads', async () => {
  let reply;
  holdReply = { persona: 'aarav', promise: new Promise(resolve => { reply = resolve; }) };
  render(React.createElement(App));
  await enterChat();
  send('Waiting on this');
  await messages().findByRole('status', { name: 'Aarav is typing…' });
  await waitFor(() => assert.match(localStorage.getItem(chatsKeyOf()), /Waiting on this/));
  // Another tab removes this account's data; this one, asleep, hears nothing yet.
  deviceData.removeDeviceData(testAccount.id, localStorage, Date.now() + 1);
  reply();
  await waitFor(() => assert.ok(!messages().queryByRole('status', { name: 'Aarav is typing…' })));
  await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Occasional voice replies' })); });
  assert.equal(localStorage.getItem(chatsKeyOf()), null, 'the late reply brings nothing back');
  assert.equal(localStorage.getItem(`saathi_preferences:${testAccount.id}`), null, 'nor does a changed setting');
  assert.equal(reloads, 0);
  await act(async () => { window.dispatchEvent(new window.Event('pageshow')); });
  assert.equal(reloads, 1, 'it reloads once it is shown again');
  await act(async () => { window.dispatchEvent(new window.StorageEvent('storage', { key: deviceData.removedKey(testAccount.id) })); });
  assert.equal(reloads, 2, 'or as soon as it hears of the removal');
});

test('two tabs writing saved chats at once keep both conversations', async () => {
  render(React.createElement(App));
  await enterChat();
  send('From this tab');
  await messages().findByText('I hear you. Tell me more.');
  // Another tab, working from the list before this tab's message, stores its own conversation last.
  localStorage.setItem(chatsKeyOf(), JSON.stringify([savedChat('elsewhere', 'meera', 'From the other tab')]));
  await act(async () => { window.dispatchEvent(new window.StorageEvent('storage', { key: chatsKeyOf() })); });
  await waitFor(() => assert.deepEqual(storedChats().map(chat => chat.personaKey).sort(), ['aarav', 'meera']));
  assert.match(localStorage.getItem(chatsKeyOf()), /From this tab/);
  assert.ok(await companions().findByText('You: From the other tab'));
});

test('a profile form opened before a change elsewhere shows the newer profile instead of saving over it', async () => {
  window.history.replaceState(null, '', '/settings?section=profile');
  profiles.set(testAccount.id, { ...profile, hindi_address: 'neutral' });
  render(React.createElement(App));
  const name = await screen.findByRole('textbox', { name: 'Preferred name' });
  // Another tab or device saves a new name and language.
  profiles.set(testAccount.id, { ...profiles.get(testAccount.id), preferred_name: 'Changed elsewhere', preferred_language: 'hinglish' });
  fireEvent.change(screen.getByRole('spinbutton', { name: 'Age' }), { target: { value: '30' } });
  fireEvent.click(screen.getByRole('button', { name: /Save profile and language/ }));
  assert.ok(await screen.findByText('Your profile was changed somewhere else. Review the latest version, then save again.'));
  assert.equal(profiles.get(testAccount.id).preferred_name, 'Changed elsewhere', 'nothing was saved over the newer profile');
  assert.equal(name.value, 'Changed elsewhere');
  assert.equal(screen.getByRole('combobox', { name: 'Conversation language' }).value, 'hinglish');
  // Saving again starts from the version now shown.
  fireEvent.change(screen.getByRole('spinbutton', { name: 'Age' }), { target: { value: '30' } });
  fireEvent.click(screen.getByRole('button', { name: /Save profile and language/ }));
  await screen.findByText('Profile and language saved to your account.');
  assert.deepEqual([profiles.get(testAccount.id).preferred_name, profiles.get(testAccount.id).age], ['Changed elsewhere', 30]);
  assert.equal(profiles.get(testAccount.id).expected, undefined);
});

test('Settings lists where the account is signed in and ends other sessions only after an email code', async () => {
  window.history.replaceState(null, '', '/settings?section=account');
  render(React.createElement(App));
  const panel = within(await screen.findByRole('region', { name: 'Where you’re signed in' }));
  await panel.findByText(/This browser · Chrome on macOS/);
  assert.ok(panel.getByText('Safari on iPhone'));
  assert.ok(panel.getByText('Signed in: unknown · Last active: unknown'), 'older sessions say what isn’t known');

  fireEvent.click(panel.getByRole('button', { name: /^Sign out Safari on iPhone/ }));
  const confirm = within(await screen.findByRole('dialog', { name: 'Confirm it’s you' }));
  assert.ok(confirm.getByText(`To sign out that session, we’ll email a one-time code to ${testAccount.email}.`));
  assert.equal(authSessions.list.length, 3, 'nothing changes before the code');
  fireEvent.click(confirm.getByRole('button', { name: 'Send code' }));
  fireEvent.change(await confirm.findByRole('textbox', { name: 'Email code' }), { target: { value: '111111' } });
  fireEvent.click(confirm.getByRole('button', { name: 'Confirm' }));
  assert.ok(await confirm.findByText('That code is invalid or expired. Check it or request a new one.'));
  fireEvent.change(confirm.getByRole('textbox', { name: 'Email code' }), { target: { value: '012345' } });
  fireEvent.click(confirm.getByRole('button', { name: 'Confirm' }));
  assert.ok(await panel.findByText('That session was signed out.'));
  assert.ok(!screen.queryByRole('dialog', { name: 'Confirm it’s you' }));
  assert.deepEqual(authSessions.list.map(item => item.id), ['current-session', 'old-session']);
  assert.deepEqual(authSessions.codes, ['sessions']);

  // Still confirmed: the next action needs no new code.
  fireEvent.click(panel.getByRole('button', { name: 'Sign out other sessions' }));
  assert.ok(await panel.findByText('1 other session was signed out.'));
  assert.equal(panel.getByRole('button', { name: 'Sign out other sessions' }).disabled, true);
  fireEvent.click(panel.getByRole('button', { name: 'Sign out everywhere' }));
  await screen.findByRole('button', { name: 'Sign in', exact: true });
  assert.equal(currentAccount, null);
});

test('Settings downloads this browser’s copy at once and the account’s data after an email code', async () => {
  const otherAccount = 'supabase:someone-else';
  localStorage.setItem(`saathi_chats:${testAccount.id}`, JSON.stringify([{ id: 'local-chat', personaKey: 'aarav', updatedAt: 1,
    messages: [{ id: 'local-1', from: 'me', text: 'Only in this browser', createdAt: 1 }] }]));
  localStorage.setItem(`saathi_chats:${otherAccount}`, JSON.stringify([{ id: 'theirs', personaKey: 'aarav', updatedAt: 1,
    messages: [{ id: 'theirs-1', from: 'me', text: 'Someone else’s chat', createdAt: 1 }] }]));
  const files = [];
  const { createObjectURL, revokeObjectURL } = URL;
  Object.assign(URL, { createObjectURL: blob => { files.push({ blob }); return 'blob:export'; }, revokeObjectURL() {} });
  const click = window.HTMLAnchorElement.prototype.click;
  window.HTMLAnchorElement.prototype.click = function () { files.at(-1).name = this.download; };
  const read = async index => JSON.parse(await files[index].blob.text());
  try {
    window.history.replaceState(null, '', '/settings?section=privacy');
    render(React.createElement(App));
    const panel = within(await screen.findByRole('region', { name: 'Download your data' }));
    const [device, everything] = panel.getAllByRole('button', { name: 'Download' });

    fireEvent.click(device);
    assert.ok(await panel.findByText('This browser’s copy was downloaded.'));
    assert.match(files[0].name, /^joyside-ai-device-export-\d{4}-\d{2}-\d{2}\.json$/);
    const local = await read(0);
    assert.equal(local.format, 'saathi-device-export');
    assert.equal(local.data.chats[0].messages[0].text, 'Only in this browser');
    assert.ok(!JSON.stringify(local).includes('Someone else’s chat'));
    assert.deepEqual(exportRequests, [], 'this browser’s copy needs no server request');

    exportFailures.add('conversations');
    fireEvent.click(everything);
    const confirm = within(await screen.findByRole('dialog', { name: 'Confirm it’s you' }));
    assert.ok(confirm.getByText(`To download your account data, we’ll email a one-time code to ${testAccount.email}.`));
    fireEvent.click(confirm.getByRole('button', { name: 'Send code' }));
    fireEvent.change(await confirm.findByRole('textbox', { name: 'Email code' }), { target: { value: '012345' } });
    fireEvent.click(confirm.getByRole('button', { name: 'Confirm' }));
    assert.ok(await panel.findByText('Your account data was downloaded. Some parts couldn’t be read and are marked in the file as incomplete: conversation context.'));
    assert.deepEqual(authSessions.codes, ['export']);
    assert.deepEqual(exportRequests, ['/account/export', '/account/export', '/account/export/account', '/account/export/diary',
      '/account/export/diary?cursor=1', '/account/export/conversations']);
    assert.match(files[1].name, /^joyside-ai-account-export-\d{4}-\d{2}-\d{2}\.json$/);
    const combined = await read(1);
    assert.equal(combined.format, 'saathi-account-export');
    assert.deepEqual(combined.account_data.diary.map(entry => entry.id), ['cloud-1', 'cloud-2']);
    assert.equal(combined.this_browser.chats[0].messages[0].text, 'Only in this browser');
    assert.deepEqual(combined.manifest.partial_failures, [{ category: 'conversations', source: 'account', reason: 'Something went wrong on our side.' }]);
    assert.equal(combined.manifest.categories.find(item => item.name === 'conversations').complete, false);
    assert.ok(!JSON.stringify(combined).includes('Someone else’s chat'));
  } finally {
    window.HTMLAnchorElement.prototype.click = click;
    Object.assign(URL, { createObjectURL, revokeObjectURL });
  }
});

test('Settings removes only this account’s data from this browser and then signs out', async () => {
  const otherAccount = 'supabase:someone-else';
  localStorage.setItem(`saathi_diary:${testAccount.id}`, JSON.stringify([{ id: 'local-entry' }]));
  localStorage.setItem(`saathi_moods:${testAccount.id}`, JSON.stringify({ version: 1, checkins: [] }));
  localStorage.setItem(`saathi_chats:${otherAccount}`, '[]');
  localStorage.setItem(`saathi_diary:${otherAccount}`, '[]');
  localStorage.setItem('saathi_navigation_collapsed', 'true');
  window.history.replaceState(null, '', '/settings?section=privacy');
  render(React.createElement(App));
  const panel = within(await screen.findByRole('region', { name: 'This browser' }));
  fireEvent.click(panel.getByRole('button', { name: 'Remove' }));
  let dialog = within(await screen.findByRole('dialog', { name: 'Remove this account’s data from this browser?' }));
  assert.ok(dialog.getByText(/doesn’t remove what JoySide AI’s server keeps for your account, copies in other browsers or on devices that are offline, files you’ve downloaded/));
  fireEvent.click(dialog.getByRole('button', { name: 'Cancel' }));
  assert.ok(localStorage.getItem(`saathi_diary:${testAccount.id}`), 'cancelling removes nothing');

  logoutFails = true;
  fireEvent.click(panel.getByRole('button', { name: 'Remove' }));
  dialog = within(await screen.findByRole('dialog', { name: 'Remove this account’s data from this browser?' }));
  fireEvent.click(dialog.getByRole('button', { name: 'Remove and sign out' }));
  assert.ok(await dialog.findByText('This account’s data was removed from this browser, but signing out didn’t finish: JoySide AI couldn’t be reached. Try again, or sign out from Account.'));
  const mine = () => Object.keys(localStorage).filter(key => key.endsWith(`:${testAccount.id}`));
  assert.deepEqual(mine(), [deviceData.removedKey(testAccount.id)]);
  assert.equal(reloads, 0);

  logoutFails = false;
  fireEvent.click(dialog.getByRole('button', { name: 'Sign out again' }));
  await screen.findByRole('button', { name: 'Sign in', exact: true });
  assert.equal(currentAccount, null);
  assert.equal(reloads, 1, 'the page reloads to drop what it still held');
  assert.deepEqual(mine(), [deviceData.removedKey(testAccount.id)], 'nothing was written back on the way out');
  assert.equal(localStorage.getItem(`saathi_chats:${otherAccount}`), '[]');
  assert.equal(localStorage.getItem(`saathi_diary:${otherAccount}`), '[]');
  assert.equal(localStorage.getItem('saathi_navigation_collapsed'), 'true');
});

// Server conversation context and account deletion (docs/SETTINGS_PRIVACY.md#conversation-generations,
// docs/SETTINGS_PRIVACY.md#account-deletion).
test('Settings deletes the server context of one companion’s or every conversation after confirming, and keeps this browser’s chats', async () => {
  seedChats([savedChat('local-copy', 'aarav', 'A saved conversation')]);
  window.history.replaceState(null, '', '/settings?section=history');
  render(React.createElement(App));
  const panel = within(await screen.findByRole('region', { name: 'Conversation context on JoySide AI’s server' }));
  assert.ok(await panel.findByText('Aarav'));
  assert.ok(panel.getByText('2 conversations') && panel.getByText('Maa') && panel.getByText('1 conversation'));
  fireEvent.click(panel.getByRole('button', { name: 'Delete conversation context with Aarav' }));
  let dialog = within(await screen.findByRole('dialog', { name: 'Delete conversation context with Aarav?' }));
  assert.ok(dialog.getByText(/Chats saved in this browser stay until you clear them/));
  fireEvent.click(dialog.getByRole('button', { name: 'Cancel' }));
  assert.deepEqual(context.deletes, [], 'cancelling deletes nothing');
  fireEvent.click(panel.getByRole('button', { name: 'Delete conversation context with Aarav' }));
  dialog = within(await screen.findByRole('dialog', { name: 'Delete conversation context with Aarav?' }));
  fireEvent.click(dialog.getByRole('button', { name: 'Delete' }));
  // The server asks for a fresh code first; closing that dialog deletes nothing.
  let code = within(await screen.findByRole('dialog', { name: 'Confirm it’s you' }));
  fireEvent.click(code.getByRole('button', { name: 'Cancel' }));
  await waitFor(() => assert.equal(Boolean(screen.queryByRole('dialog', { name: 'Confirm it’s you' })), false));
  assert.deepEqual(context.deletes, [], 'no code, nothing deleted');
  fireEvent.click(dialog.getByRole('button', { name: 'Delete' }));
  code = within(await screen.findByRole('dialog', { name: 'Confirm it’s you' }));
  fireEvent.click(code.getByRole('button', { name: 'Send code' }));
  fireEvent.change(await code.findByRole('textbox', { name: 'Email code' }), { target: { value: '012345' } });
  fireEvent.click(code.getByRole('button', { name: 'Confirm' }));
  assert.ok(await panel.findByText('Deleted the server context of 2 conversations with Aarav.'));
  assert.equal(panel.queryByText('Aarav'), null);
  fireEvent.click(panel.getByRole('button', { name: 'Delete all conversation context' }));
  dialog = within(await screen.findByRole('dialog', { name: 'Delete all conversation context?' }));
  fireEvent.click(dialog.getByRole('button', { name: 'Delete' }));
  assert.ok(await panel.findByText('JoySide AI’s server keeps no conversation context for your account.'));
  assert.deepEqual(context.deletes, [{ scope: 'companion', persona: 'aarav' }, { scope: 'all', confirm: 'delete-all' }]);
  assert.deepEqual(authSessions.codes, ['conversations'], 'one code covers both deletions in its ten minutes');
  assert.equal(storedChats()[0].messages[0].text, 'A saved conversation', 'this browser’s copy is separate');
});

test('a chat whose server context was deleted starts fresh only when the user chooses, in a new generation', async () => {
  seedChats([savedChat('kept-chat', 'aarav', 'Before the deletion')]);
  render(React.createElement(App));
  await enterChat();
  chatFailures = [{ status: 409, body: { detail: 'This conversation’s saved context was deleted. Start again to keep talking.',
    code: 'conversation_deleted', context_generation: 1 } }];
  send('Are you there?');
  assert.ok(await messages().findByText(/This chat’s context on JoySide AI’s server was deleted/));
  const refused = requests.at(-1);
  assert.equal(refused.context_generation, 1);
  assert.equal(refused.history, undefined, 'a remembered chat never sends this browser’s copy');
  assert.deepEqual(context.restarts, [], 'nothing starts again on its own');
  fireEvent.click(messages().getByRole('button', { name: 'Start fresh' }));
  assert.ok(await messages().findByText('I hear you. Tell me more.'));
  assert.deepEqual(context.restarts, [{ persona: 'aarav', conversation_id: 'kept-chat' }]);
  const resent = requests.at(-1);
  assert.equal(resent.context_generation, 2);
  assert.equal(resent.turn_id, refused.turn_id, 'the same turn, sent into the new generation');
  assert.ok(messages().getByText(/This chat started fresh: its earlier context on JoySide AI’s server was deleted/));
  assert.ok(messages().getByText('Before the deletion'), 'this browser’s copy stays');
  await waitFor(() => assert.equal(storedChats()[0].contextGeneration, 2));

  // Another tab or device started it fresh again: this one hears the generation and carries on there.
  chatFailures = [{ status: 409, body: { detail: 'This conversation changed in another tab or on another device.',
    code: 'conversation_outdated', context_generation: 4 } }];
  send('Still here');
  assert.ok(await messages().findByText(/started fresh in another tab or on another device/));
  fireEvent.click(messages().getByRole('button', { name: 'Retry' }));
  await waitFor(() => assert.equal(requests.at(-1).context_generation, 4));
  await waitFor(() => assert.equal(storedChats()[0].contextGeneration, 4));
});

test('account deletion says plainly when this server can’t delete accounts and offers no button', async () => {
  window.history.replaceState(null, '', '/settings?section=privacy');
  render(React.createElement(App));
  const panel = within(await screen.findByRole('region', { name: 'Delete your account' }));
  assert.ok(await panel.findByText(/Deleting accounts isn’t switched on for this JoySide AI server yet/));
  assert.equal(panel.queryByRole('button'), null);
  assert.deepEqual(deletion.requests, []);
});

test('deleting the account needs the typed words and a fresh email code, then leaves this browser for the status page', async () => {
  deletion.available = true;
  localStorage.setItem(`saathi_diary:${testAccount.id}`, JSON.stringify([{ id: 'local-entry' }]));
  localStorage.setItem('saathi_chats:supabase:someone-else', '[]');
  window.history.replaceState(null, '', '/settings?section=privacy');
  render(React.createElement(App));
  const panel = within(await screen.findByRole('region', { name: 'Delete your account' }));
  fireEvent.click(await panel.findByRole('button', { name: 'Delete account' }));
  const dialog = within(await screen.findByRole('dialog', { name: 'Delete your account?' }));
  assert.ok(dialog.getByText(/Other browsers can’t sign in to remove their copies afterwards/));
  const words = dialog.getByRole('textbox', { name: 'Type “delete my account” to confirm' });
  const submit = dialog.getByRole('button', { name: 'Delete my account' });
  fireEvent.change(words, { target: { value: 'delete account' } });
  assert.equal(submit.disabled, true);
  fireEvent.change(words, { target: { value: ' Delete  my account ' } });
  assert.equal(submit.disabled, false);
  fireEvent.click(submit);
  const code = within(await screen.findByRole('dialog', { name: 'Confirm it’s you' }));
  fireEvent.click(code.getByRole('button', { name: 'Send code' }));
  fireEvent.change(await code.findByRole('textbox', { name: 'Email code' }), { target: { value: '012345' } });
  fireEvent.click(code.getByRole('button', { name: 'Confirm' }));
  await waitFor(() => assert.deepEqual(left, ['/deletion-status.html']));
  assert.deepEqual(authSessions.codes, ['delete_account']);
  const [first, second] = deletion.requests;
  assert.equal(first.status_token, second.status_token, 'one token, made before the first request');
  assert.equal(sessionStorage.getItem(accountDeletion.STATUS_KEY), second.status_token, 'kept in this tab to follow it');
  assert.equal(localStorage.getItem(`saathi_diary:${testAccount.id}`), null, 'this account’s data left this browser');
  assert.equal(localStorage.getItem('saathi_chats:supabase:someone-else'), '[]', 'and nobody else’s');
  assert.equal(currentAccount, null);
});

test('a deletion whose answer was lost is looked up by its token: followed if it arrived, retried if it didn’t', async () => {
  deletion.available = true;
  authSessions.grant = 'delete_account';
  deletion.dropRequest = true;
  window.history.replaceState(null, '', '/settings?section=privacy');
  render(React.createElement(App));
  const panel = within(await screen.findByRole('region', { name: 'Delete your account' }));
  fireEvent.click(await panel.findByRole('button', { name: 'Delete account' }));
  let dialog = within(await screen.findByRole('dialog', { name: 'Delete your account?' }));
  fireEvent.change(dialog.getByRole('textbox', { name: 'Type “delete my account” to confirm' }), { target: { value: 'delete my account' } });
  fireEvent.click(dialog.getByRole('button', { name: 'Delete my account' }));
  assert.ok(await dialog.findByText('JoySide AI didn’t get your request, so nothing was deleted. Check your connection and try again.'));
  assert.equal(deletion.lookups.length, 1);
  assert.equal(sessionStorage.getItem(accountDeletion.STATUS_KEY), null);
  assert.deepEqual(left, []);

  deletion.dropRequest = false;
  deletion.loseAnswer = true;
  fireEvent.click(dialog.getByRole('button', { name: 'Delete my account' }));
  await waitFor(() => assert.deepEqual(left, ['/deletion-status.html']));
  assert.equal(deletion.lookups.at(-1), deletion.accepted.token, 'found by the token made before asking');
});

test('a signed-out tab that asked for a deletion points to its status', async () => {
  currentAccount = null;
  sessionStorage.setItem('saathi_deletion_status', accountDeletion.makeStatusToken());
  render(React.createElement(App));
  const notice = await screen.findByText(/An account deletion was asked for in this tab/);
  assert.equal(within(notice).getByRole('link', { name: 'See how it’s going' }).getAttribute('href'), '/deletion-status.html');
});

test('the status page takes its token off the address, follows the deletion without a session and can forget it', async () => {
  const { default: DeletionStatus } = await server.ssrLoadModule('/src/deletion/DeletionStatus.jsx');
  const token = accountDeletion.makeStatusToken();
  deletion.accepted = { token, at: '2026-12-26T10:00:00Z' };
  window.history.replaceState(null, '', `/deletion-status.html#token=${token}`);
  render(React.createElement(DeletionStatus));
  assert.equal(window.location.hash, '', 'the fragment is gone from the address and this history entry');
  assert.equal(sessionStorage.getItem(accountDeletion.STATUS_KEY), token);
  assert.ok(await screen.findByText(/We’ve received your request/));
  assert.deepEqual(deletion.lookups, [token]);
  assert.equal(screen.getByRole('textbox', { name: /Save this link to check later/ }).value,
    `http://localhost:5173/deletion-status.html#token=${token}`);
  fireEvent.click(screen.getByRole('button', { name: 'Forget this status in this tab' }));
  assert.equal(sessionStorage.getItem(accountDeletion.STATUS_KEY), null);
  assert.ok(screen.getByText(/There’s no account deletion to follow in this tab/));
  cleanup();

  window.history.replaceState(null, '', `/deletion-status.html#token=${accountDeletion.makeStatusToken()}`);
  render(React.createElement(DeletionStatus));
  assert.ok(await screen.findByText('This status link isn’t valid, or has expired.'));
  cleanup();
  sessionStorage.clear();
  window.history.replaceState(null, '', '/deletion-status.html#something-else');
  render(React.createElement(DeletionStatus));
  assert.equal(window.location.hash, '', 'any fragment is removed');
  assert.equal(sessionStorage.getItem(accountDeletion.STATUS_KEY), null, 'and only a well-formed token is kept');
  assert.ok(screen.getByText(/There’s no account deletion to follow in this tab/));
});

test('Settings applies and persists account-scoped themes across workspace routes', async () => {
  window.history.replaceState(null, '', '/settings?section=appearance');
  const key = `saathi_preferences:${testAccount.id}`;
  localStorage.setItem(key, JSON.stringify({ voiceReplies: false, speed: '0.85' }));
  let view = render(React.createElement(App));
  const dark = await screen.findByRole('radio', { name: 'Dark mode' });
  fireEvent.click(dark);
  assert.equal(document.documentElement.dataset.theme, 'dark');
  visit('Home');
  assert.equal(document.documentElement.dataset.theme, 'dark');
  assert.equal(JSON.parse(localStorage.getItem(key)).speed, '0.85');
  assert.equal(JSON.parse(localStorage.getItem(key)).voiceReplies, false);
  window.history.replaceState(null, '', '/settings?section=appearance');
  view.unmount();
  view = render(React.createElement(App));
  assert.equal((await screen.findByRole('radio', { name: 'Dark mode' })).checked, true);
  fireEvent.click(screen.getByRole('radio', { name: 'System theme' }));
  assert.equal(document.documentElement.dataset.theme, 'light');
  view.unmount();
  systemDark = true;
  render(React.createElement(App));
  assert.equal((await screen.findByRole('radio', { name: 'System theme' })).checked, true);
  assert.equal(document.documentElement.dataset.theme, 'dark');
});

test('mobile Settings separates planned options from live controls and signs out through the account API', async () => {
  mobile = true;
  window.history.replaceState(null, '', '/settings?section=notifications');
  render(React.createElement(App));
  const section = await screen.findByRole('combobox', { name: 'Settings section' });
  assert.equal(section.value, 'notifications');
  assert.ok(screen.getByRole('heading', { name: 'Notification preferences' }));
  assert.equal(screen.getAllByText('Planned').length, 1);
  assert.ok(!screen.queryByText('Companion updates'), 'no engagement notifications are offered');
  assert.equal(screen.queryByRole('switch'), null);
  fireEvent.change(section, { target: { value: 'privacy' } });
  assert.equal(window.location.search, '?section=privacy');
  assert.ok(screen.getByRole('heading', { name: 'Download your data' }));
  assert.ok(screen.getByText('Delete your account'));
  assert.equal(screen.queryByRole('button', { name: 'Delete your account' }), null);
  assert.ok(screen.getByRole('link', { name: 'Memory Lane' }));
  fireEvent.change(section, { target: { value: 'about' } });
  assert.ok(screen.getByRole('heading', { name: 'Help and support' }));
  fireEvent.change(section, { target: { value: 'account' } });
  assert.ok(within(screen.getByRole('region', { name: 'Account management' })).getByText(testAccount.email));
  fireEvent.click(screen.getByRole('button', { name: 'Sign out', exact: true }));
  await screen.findByRole('button', { name: 'Sign in', exact: true });
  assert.equal(currentAccount, null);
  assert.equal(document.documentElement.dataset.theme, undefined);
});

test('Memory Lane loads real scopes, sorts and filters cards, and applies confirmed controls to the saving companion', async () => {
  profiles.set(testAccount.id, { ...profile, age: 16 });
  savedDetails = [
    { id: 'goal', persona: 'meera', kind: 'goal', quote: 'I want to learn pottery.', created_at: '2026-11-17T13:00:00', shared: false },
    { id: 'event', persona: 'aarav', kind: 'event', quote: 'I have a course on Friday.', created_at: '2026-12-02T12:00:00+00:00', shared: false },
    { id: 'pref', persona: 'aarav', kind: 'preference', quote: 'I like tea without sugar.', created_at: '2026-12-04T12:00:00+00:00', shared: false },
    { id: 'partner', persona: 'kiara', kind: 'preference', quote: 'A partner-only detail.', created_at: '2026-11-03T12:00:00+00:00', shared: false },
  ];
  window.history.replaceState(null, '', '/memory-lane');
  render(React.createElement(App));
  const lane = within(await screen.findByRole('region', { name: 'Saved details' }));
  await lane.findByText('I want to learn pottery.');
  const allCards = lane.getAllByRole('article');
  assert.deepEqual(allCards.map(card => card.querySelector('blockquote').textContent), ['I like tea without sugar.', 'I have a course on Friday.', 'I want to learn pottery.']);
  assert.equal(allCards[0].querySelector('time').dateTime, '2026-12-04T12:00:00.000Z');
  assert.ok(allCards[2].querySelector('img').getAttribute('src').endsWith('/meera.webp'));
  assert.equal(memoryRequests.some(request => ['kiara', 'aditya'].includes(request.persona)), false);
  fireEvent.change(lane.getByRole('searchbox', { name: 'Search memories' }), { target: { value: 'POTTERY' } });
  fireEvent.change(lane.getByRole('combobox', { name: 'Filter by companion' }), { target: { value: 'aarav' } });
  assert.ok(lane.getByRole('heading', { name: 'No matching details' }));
  fireEvent.click(lane.getByRole('button', { name: 'Reset filters' }));
  fireEvent.change(lane.getByRole('combobox', { name: 'Filter by category' }), { target: { value: 'goal' } });
  const card = within(lane.getByRole('article'));
  assert.ok(card.getByText('I want to learn pottery.'));
  fireEvent.click(card.getByRole('button', { name: 'Edit' }));
  let dialog = within(screen.getByRole('dialog', { name: 'Edit saved detail' }));
  fireEvent.change(dialog.getByRole('textbox', { name: 'New wording' }), { target: { value: 'I want to learn wheel pottery.' } });
  fireEvent.click(dialog.getByRole('button', { name: 'Cancel' }));
  assert.ok(card.getByText('I want to learn pottery.'));
  assert.ok(memoryRequests.every(request => request.method === 'GET'), 'nothing is written until an edit is saved');
  fireEvent.click(card.getByRole('button', { name: 'Share' }));
  dialog = within(screen.getByRole('dialog', { name: 'Share this detail?' }));
  assert.equal(memoryRequests.filter(request => request.method === 'PUT').length, 0);
  fireEvent.click(dialog.getByRole('button', { name: 'Share with companions' }));
  await card.findByText('Shared with companions');
  assert.deepEqual(memoryRequests.at(-1), { method: 'PUT', persona: 'meera', id: 'goal' });
  fireEvent.click(card.getByRole('button', { name: 'Make private' }));
  await card.findByText('Private to this companion');
  fireEvent.click(card.getByRole('button', { name: 'Delete' }));
  dialog = within(screen.getByRole('dialog', { name: 'Delete this saved detail?' }));
  failedMemoryActions.add('DELETE');
  fireEvent.click(dialog.getByRole('button', { name: 'Delete saved detail' }));
  assert.ok(await dialog.findByRole('alert'));
  assert.equal(savedDetails.some(memory => memory.id === 'goal'), true);
  failedMemoryActions.delete('DELETE');
  fireEvent.click(dialog.getByRole('button', { name: 'Delete saved detail' }));
  await lane.findByText('Saved detail deleted.');
  assert.deepEqual(memoryRequests.at(-1), { method: 'DELETE', persona: 'meera', id: 'goal' });
  assert.equal(savedDetails.some(memory => memory.id === 'goal'), false);
});

test('Memory Lane retries failed scopes, reuses consent, and shows an empty scrapbook with no fictional examples', async () => {
  failedMemoryScopes.add('meera');
  savedDetails = [{ id: 'pref', persona: 'aarav', kind: 'preference', quote: 'I prefer quiet rooms.', created_at: '2026-12-02T12:00:00+00:00' }];
  window.history.replaceState(null, '', '/memory-lane');
  render(React.createElement(App));
  assert.ok(await screen.findByText('I prefer quiet rooms.'));
  assert.ok(await screen.findByText('Couldn’t load saved details for Meera.'));
  assert.ok(memoryRequests.some(request => request.persona === 'aditya'));
  failedMemoryScopes.clear();
  memoryRequests = [];
  fireEvent.click(screen.getByRole('button', { name: 'Retry failed companions' }));
  await waitFor(() => assert.equal(screen.queryByText('Couldn’t load saved details for Meera.'), null));
  assert.deepEqual(memoryRequests.map(request => request.persona), ['meera']);
  fireEvent.click(screen.getByRole('button', { name: 'Privacy settings' }));
  let dialog = within(screen.getByRole('dialog', { name: 'Memory privacy' }));
  const consent = dialog.getByRole('switch');
  assert.equal(consent.checked, false);
  fireEvent.click(consent);
  fireEvent.click(dialog.getByRole('button', { name: 'Done' }));
  assert.ok(screen.getByText('Saving and reuse on'));
  assert.equal(JSON.parse(localStorage.getItem(`saathi_preferences:${testAccount.id}`)).saveDetails, true);
  const scrapbook = within(screen.getByRole('region', { name: 'Your scrapbook' }));
  assert.ok(scrapbook.getByText('Messages you choose to keep from your saved chats will appear here, as copies on this device.'));
  assert.equal(scrapbook.queryAllByRole('article').length, 0);
  assert.equal(screen.queryByText(/Fictional/), null);
  assert.equal(within(screen.getByRole('region', { name: 'Saved details' })).getAllByRole('article').length, 1);
  assert.ok(memoryRequests.every(request => request.method === 'GET'));
});

const scrapbookKey = (account = testAccount) => `saathi_scrapbook:${account.id}`;
const scrapbookRecords = () => JSON.parse(localStorage.getItem(scrapbookKey())).records;

function inDays(days) {
  const date = new Date();
  date.setDate(date.getDate() + days);
  return localDay(date);
}

async function openScrapbook() {
  window.history.replaceState(null, '', '/memory-lane');
  render(React.createElement(App));
  await screen.findByText('No saved details yet');
  return within(screen.getByRole('region', { name: 'Your scrapbook' }));
}

async function countRequests(work) {
  const sent = [];
  const original = globalThis.fetch;
  globalThis.fetch = (url, options) => { sent.push(url); return original(url, options); };
  try { await work(); } finally { globalThis.fetch = original; }
  return sent;
}

function addRecord(book, type, fields) {
  fireEvent.click(book.getByRole('button', { name: `New ${type}` }));
  const dialog = within(screen.getByRole('dialog', { name: `New ${type}` }));
  for (const [name, value] of Object.entries(fields)) fireEvent.change(dialog.getByLabelText(name), { target: { value } });
  fireEvent.click(dialog.getByRole('button', { name: 'Save on this device' }));
  return dialog;
}

test('Memory Lane’s scrapbook keeps events, goals and achievements on this device only, and records one achievement per goal', async () => {
  const book = await openScrapbook();
  const sent = await countRequests(async () => {
    let dialog = addRecord(book, 'event', {});
    assert.equal(dialog.getByRole('alert').textContent, 'Give it a title.');
    assert.equal(localStorage.getItem(scrapbookKey()), null, 'a refused save writes nothing');
    fireEvent.change(dialog.getByLabelText('Title'), { target: { value: 'Pottery class' } });
    fireEvent.change(dialog.getByLabelText('Date'), { target: { value: inDays(3) } });
    fireEvent.change(dialog.getByLabelText('Kind of event'), { target: { value: 'exam' } });
    fireEvent.click(dialog.getByRole('button', { name: 'Save on this device' }));
    await book.findByText('Event saved on this device.');
    const event = within(book.getByRole('article', { name: 'Pottery class' }));
    assert.ok(event.getByText('In 3 days'));
    assert.ok(event.getByText('Exam'));
    assert.deepEqual(['title', 'date', 'category', 'status', 'time', 'timeZone'].map(key => scrapbookRecords()[0][key]),
      ['Pottery class', inDays(3), 'exam', 'upcoming', null, null]);

    addRecord(book, 'event', { Title: 'Old exam', Date: inDays(-2) });
    const passed = within(await book.findByRole('region', { name: 'Date passed' }));
    assert.ok(within(passed.getByRole('article', { name: 'Old exam' })).getByText('Date passed'), 'shown as passed, never marked done for the user');
    fireEvent.click(passed.getByRole('button', { name: 'Mark as done?' }));
    const settled = within(await book.findByRole('region', { name: 'Done or cancelled' }));
    assert.ok(settled.getByRole('article', { name: 'Old exam' }));
    assert.equal(scrapbookRecords().find(record => record.title === 'Old exam').status, 'done');

    addRecord(book, 'goal', { Title: 'Run 5 km' });
    const goals = within(await book.findByRole('region', { name: /^Goals/ }));
    fireEvent.click(within(goals.getByRole('article', { name: 'Run 5 km' })).getByRole('button', { name: 'Mark completed' }));
    dialog = within(await screen.findByRole('dialog', { name: 'Record an achievement?' }));
    fireEvent.change(dialog.getByLabelText('Reflection (optional)'), { target: { value: 'Slow, but all the way.' } });
    fireEvent.click(dialog.getByRole('button', { name: 'Record achievement' }));
    await book.findByText('Achievement saved on this device.');
    const goal = scrapbookRecords().find(record => record.type === 'goal');
    const achievement = scrapbookRecords().find(record => record.type === 'achievement');
    assert.deepEqual([goal.status, achievement.id, achievement.goalId, achievement.date, achievement.reflection],
      ['completed', `goal:${goal.id}`, goal.id, inDays(0), 'Slow, but all the way.']);
    const achievements = within(book.getByRole('region', { name: /^Achievements/ }));
    assert.ok(within(achievements.getByRole('article', { name: 'Run 5 km' })).getByText('Goal: Run 5 km'));

    // Reopened and completed again: the same achievement, not a second one.
    fireEvent.click(within(goals.getByRole('article', { name: 'Run 5 km' })).getByRole('button', { name: 'Edit' }));
    dialog = within(screen.getByRole('dialog', { name: 'Edit goal' }));
    fireEvent.change(dialog.getByLabelText('Status'), { target: { value: 'in_progress' } });
    fireEvent.click(dialog.getByRole('button', { name: 'Save on this device' }));
    await book.findByText('Saved on this device.');
    fireEvent.click(within(goals.getByRole('article', { name: 'Run 5 km' })).getByRole('button', { name: 'Mark completed' }));
    fireEvent.click(within(await screen.findByRole('dialog', { name: 'Record an achievement?' })).getByRole('button', { name: 'Record achievement' }));
    await book.findByText('This goal’s achievement is already in your scrapbook.');
    assert.equal(scrapbookRecords().filter(record => record.type === 'achievement').length, 1);

    fireEvent.click(within(book.getByRole('article', { name: 'Pottery class' })).getByRole('button', { name: 'Delete' }));
    fireEvent.click(within(screen.getByRole('dialog', { name: 'Delete this event?' })).getByRole('button', { name: 'Delete' }));
    await book.findByText('Deleted from this device.');
    assert.equal(book.queryByRole('article', { name: 'Pottery class' }), null);
    assert.ok(JSON.parse(localStorage.getItem(scrapbookKey())).removed.length === 1);
  });
  assert.deepEqual(sent, [], 'no scrapbook action makes a request');
  assert.ok(memoryRequests.every(request => request.method === 'GET'), 'and none creates a saved detail');
});

test('Memory Lane’s scrapbook never writes over data it can’t read, and backs up and restores in the browser', async () => {
  localStorage.setItem(scrapbookKey(), '{"broken"');
  window.history.replaceState(null, '', '/memory-lane');
  render(React.createElement(App));
  const alert = within((await screen.findByText('The scrapbook on this device can’t be read')).closest('section'));
  assert.equal(localStorage.getItem(scrapbookKey()), '{"broken"');
  fireEvent.click(alert.getByRole('button', { name: 'Start a new scrapbook' }));
  fireEvent.click(within(screen.getByRole('dialog', { name: 'Start a new scrapbook?' })).getByRole('button', { name: 'Keep a copy and start again' }));
  const book = within(await screen.findByRole('region', { name: 'Your scrapbook' }));
  assert.equal(localStorage.getItem(`saathi_scrapbook_backup:${testAccount.id}`), '{"broken"');
  assert.ok(book.getByText(/A copy of earlier scrapbook data that couldn’t be read is kept in this browser/));
  fireEvent.click(book.getByRole('button', { name: 'Remove it' }));
  assert.equal(localStorage.getItem(`saathi_scrapbook_backup:${testAccount.id}`), null);

  addRecord(book, 'keepsake', { 'What you want to keep': 'The first mango of summer\nfrom Nani’s tree', 'Title (optional)': 'Mango' });
  await book.findByText('Keepsake saved on this device.');
  await withDownloads(async files => {
    fireEvent.click(book.getByRole('button', { name: 'Download a backup (JSON)' }));
    fireEvent.click(book.getByRole('button', { name: 'Download a readable copy' }));
    assert.match(files[0].name, /^joyside-ai-scrapbook-\d{4}-\d{2}-\d{2}\.json$/);
    assert.match(files[1].name, /^joyside-ai-scrapbook-\d{4}-\d{2}-\d{2}\.md$/);
    assert.ok((await files[1].blob.text()).includes('The first mango of summer\nfrom Nani’s tree'));
    const backup = await files[0].blob.text();
    assert.deepEqual(JSON.parse(backup).records, scrapbookRecords());

    fireEvent.click(book.getByRole('button', { name: 'Delete everything in the scrapbook' }));
    fireEvent.click(within(screen.getByRole('dialog', { name: 'Delete everything in your scrapbook?' })).getByRole('button', { name: 'Delete everything' }));
    await book.findByText('The scrapbook on this device is empty.');
    assert.deepEqual(scrapbookRecords(), []);

    const file = () => new window.File([backup], 'backup.json', { type: 'application/json' });
    fireEvent.change(book.getByLabelText('Choose a backup file'), { target: { files: [file()] } });
    let review = within(await screen.findByRole('dialog', { name: 'Restore from a backup' }));
    assert.ok(review.getByText('1 new item to add'));
    fireEvent.click(review.getByRole('button', { name: 'Restore' }));
    await book.findByText('Restored 1 item. 0 were already here.');
    const [restored] = scrapbookRecords();
    assert.equal(restored.text, 'The first mango of summer\nfrom Nani’s tree');
    assert.notEqual(restored.id, JSON.parse(backup).records[0].id, 'an ID deleted here comes back as a new one');

    fireEvent.change(book.getByLabelText('Choose a backup file'), { target: { files: [file()] } });
    review = within(await screen.findByRole('dialog', { name: 'Restore from a backup' }));
    assert.ok(review.getByText('1 item matches something already here and will be skipped'));
    assert.equal(review.getByRole('button', { name: 'Restore' }).disabled, true);
    fireEvent.click(review.getByRole('button', { name: 'Cancel' }));
    fireEvent.change(book.getByLabelText('Choose a backup file'), { target: { files: [new window.File(['{"format":"saathi-diary"}'], 'x.json')] } });
    assert.ok(await book.findByText('This file isn’t a JoySide AI scrapbook backup.'));
  });
  assert.equal(scrapbookRecords().length, 1);
});

test('a scrapbook save the browser refuses is shown as failed and never as saved', async () => {
  const restore = refuseStorage(key => key.startsWith('saathi_scrapbook:'));
  try {
    const book = await openScrapbook();
    const dialog = addRecord(book, 'keepsake', { 'What you want to keep': 'A quiet Sunday' });
    assert.equal(dialog.getByRole('alert').textContent, 'This browser’s storage is full, so this wasn’t saved. Nothing was removed to make room.');
    assert.ok(screen.getByRole('dialog', { name: 'New keepsake' }), 'the words stay in the open form');
    assert.equal(localStorage.getItem(scrapbookKey()), null);
    assert.equal(book.queryByText('Keepsake saved on this device.'), null);
  } finally { restore(); }
});

test('desktop navigation reaches every preview, highlights routes, and remembers collapse', async () => {
  const { container, unmount } = render(React.createElement(App));
  await screen.findByRole('heading', { name: 'Chats', exact: true });
  assert.equal(mainNavigation().getAllByRole('link').length, 9);
  assert.equal(mainNavigation().queryByRole('link', { name: 'Voice Lounge' }), null);
  assert.equal(mainNavigation().getByRole('link', { name: 'Chats' }).getAttribute('aria-current'), 'page');
  fireEvent.click(screen.getByRole('button', { name: 'Collapse navigation' }));
  assert.ok(container.querySelector('.app-frame-collapsed'));
  assert.equal(screen.getByRole('button', { name: 'Expand navigation' }).getAttribute('aria-expanded'), 'false');
  for (const label of ['Play Together', 'Group Chats', 'My Diary', 'Mood Insights', 'Memory Lane', 'Relax Together']) {
    const link = mainNavigation().getByRole('link', { name: label });
    const href = link.getAttribute('href');
    fireEvent.click(link);
    assert.equal(window.location.pathname, href);
    assert.equal(link.getAttribute('aria-current'), 'page');
    assert.ok(screen.getByRole('heading', { name: label, exact: true }));
    assert.ok(screen.getByText(label === 'Play Together' ? 'Unwind with a game and a companion of your choice.'
      : label === 'My Diary' ? 'Saved in this browser.' : label === 'Mood Insights' ? 'Saved on this device only.'
      : label === 'Memory Lane' ? 'Two kinds of memory' : label === 'Relax Together' ? 'Featured' : 'Opening your groups…', { exact: true }));
    if (label !== 'Group Chats') assert.equal(screen.queryByRole('textbox'), null);
  }
  assert.equal(requests.length, 0);
  visit('Home');
  assert.ok(screen.getByRole('heading', { name: 'Your little corner of the world.' }));
  unmount();
  render(React.createElement(App));
  await screen.findByRole('heading', { name: 'Your little corner of the world.' });
  assert.ok(screen.getByRole('button', { name: 'Expand navigation' }));
});

test('switching the Voice Lounge back on restores its link, screen and Settings shortcut', async () => {
  features.voiceLounge = true;
  render(React.createElement(App));
  await screen.findByRole('heading', { name: 'Chats', exact: true });
  assert.equal(mainNavigation().getAllByRole('link').length, 10);
  const lounge = mainNavigation().getByRole('link', { name: 'Voice Lounge' });
  fireEvent.click(lounge);
  assert.equal(window.location.pathname, '/voice-lounge');
  assert.equal(lounge.getAttribute('aria-current'), 'page');
  assert.ok(screen.getByRole('heading', { name: 'Voice Lounge', exact: true }));
  assert.ok(screen.getByText('Voice-message mode', { exact: true }));
  visit('Settings');
  visitSetting('Voice');
  fireEvent.click(screen.getByRole('link', { name: 'Open Voice Lounge' }));
  assert.equal(window.location.pathname, '/voice-lounge');
  assert.ok(screen.getByRole('heading', { name: 'Voice Lounge', exact: true }));
  assert.equal(requests.length, 0);
});

test('with the Voice Lounge switched off, its address and history entries open Chats', async () => {
  window.history.replaceState(null, '', '/voice-lounge');
  render(React.createElement(App));
  await screen.findByRole('heading', { name: 'Chats', exact: true });
  assert.equal(window.location.pathname, '/chats');
  assert.equal(document.title, 'Chats | JoySide AI');
  assert.equal(mainNavigation().getByRole('link', { name: 'Chats' }).getAttribute('aria-current'), 'page');
  assert.equal(screen.queryByRole('heading', { name: 'Voice Lounge' }), null);
  visit('My Diary');
  window.history.pushState(null, '', '/voice-lounge/');
  act(() => { window.dispatchEvent(new window.PopStateEvent('popstate')); });
  await screen.findByRole('heading', { name: 'Chats', exact: true });
  assert.equal(window.location.pathname, '/chats');
  visit('Settings');
  visitSetting('Voice');
  assert.ok(screen.getByRole('switch', { name: /Voice Replies/ }));
  assert.equal(screen.queryByRole('link', { name: 'Open Voice Lounge' }), null);
  assert.equal(screen.queryByText(/Voice Lounge/), null);
  assert.equal(requests.length, 0);
});

test('with spoken replies switched off, voice notes still work in Chats and Settings offers no voice replies', async () => {
  speechOff = true;
  render(React.createElement(App));
  await enterChat();
  assert.equal(screen.queryByRole('button', { name: 'Occasional voice replies' }), null);
  fireEvent.click(screen.getByRole('button', { name: 'About this companion' }));
  assert.ok(screen.getByText('You can send a voice note to Aarav and get a text reply.'));
  fireEvent.click(screen.getByRole('button', { name: 'Close dialog' }));
  fireEvent.click(screen.getByRole('button', { name: 'Record a voice message' }));
  fireEvent.click(screen.getByRole('button', { name: 'Start recording' }));
  await screen.findByText('Recording…');
  fireEvent.click(screen.getByRole('button', { name: 'Stop & preview' }));
  await screen.findByText('Ready to send');
  fireEvent.click(screen.getByRole('button', { name: 'Send recording' }));
  await messages().findByText('I hear you. Tell me more.');
  assert.ok(messages().getByText('My recorded thought'));
  assert.equal(requests.length, 1);
  assert.equal(requests[0].audio.size, 'recorded-voice'.length);
  visit('Settings');
  visitSetting('Voice');
  assert.equal(screen.queryByRole('switch', { name: /Voice Replies/ }), null);
  assert.ok(screen.getByText('Spoken replies aren’t available right now. You can still send voice notes in Chats, and companions reply in text.'));
  assert.ok(screen.getByRole('combobox', { name: 'Playback speed' }));
});

test('signed-in deep links and browser history select the matching screen', async () => {
  window.history.replaceState(null, '', '/mood-insights');
  render(React.createElement(App));
  await screen.findByRole('heading', { name: 'Mood Insights' });
  visit('Settings');
  assert.equal(window.location.pathname, '/settings');
  assert.equal(document.title, 'Settings | JoySide AI');
  window.history.back();
  await screen.findByRole('heading', { name: 'Mood Insights' });
  assert.equal(mainNavigation().getByRole('link', { name: 'Mood Insights' }).getAttribute('aria-current'), 'page');
  window.history.forward();
  await screen.findByRole('heading', { name: 'Settings' });
  assert.equal(window.location.pathname, '/settings');
});

test('mobile navigation opens remaining screens through More and returns to Chats', async () => {
  mobile = true;
  render(React.createElement(App));
  await screen.findByRole('heading', { name: 'Chats', exact: true });
  assert.deepEqual(mainNavigation().getAllByRole('link').map(link => link.getAttribute('aria-label')), ['Home', 'Chats', 'My Diary']);
  assert.equal(screen.queryByRole('button', { name: 'Collapse navigation' }), null);
  const more = mainNavigation().getByRole('button', { name: 'More' });
  fireEvent.click(more);
  const drawer = within(screen.getByRole('dialog', { name: 'More' }));
  assert.equal(drawer.getAllByRole('link').length, 6);
  fireEvent.click(drawer.getByRole('link', { name: 'Group Chats' }));
  assert.ok(screen.getByRole('heading', { name: 'Group Chats' }));
  assert.ok(!screen.queryByRole('dialog'));
  assert.equal(more.getAttribute('data-active'), 'true');
  fireEvent.click(more);
  assert.equal(screen.getByRole('link', { name: 'Group Chats' }).getAttribute('aria-current'), 'page');
  fireEvent.click(screen.getByRole('button', { name: 'Close dialog' }));
  visit('Chats');
  await enterChat();
  assert.equal(screen.queryByRole('navigation', { name: 'Main navigation' }), null);
  fireEvent.click(screen.getByRole('button', { name: 'Back to companions' }));
  assert.equal(mainNavigation().getByRole('link', { name: 'Chats' }).getAttribute('aria-current'), 'page');
});

test('the mobile tab bar shows the Voice Lounge again when it is switched on', async () => {
  mobile = true;
  features.voiceLounge = true;
  render(React.createElement(App));
  await screen.findByRole('heading', { name: 'Chats', exact: true });
  assert.deepEqual(mainNavigation().getAllByRole('link').map(link => link.getAttribute('aria-label')), ['Home', 'Chats', 'Voice Lounge', 'My Diary']);
  fireEvent.click(mainNavigation().getByRole('link', { name: 'Voice Lounge' }));
  assert.ok(screen.getByRole('heading', { name: 'Voice Lounge', exact: true }));
  fireEvent.click(mainNavigation().getByRole('button', { name: 'More' }));
  assert.equal(within(screen.getByRole('dialog', { name: 'More' })).getAllByRole('link').length, 6);
});

function groupPace(gap, recheck = 5) { Object.assign(groupPaceSettings, { gap, recheck }); }

function rooms() {
  return within(screen.getByRole('navigation', { name: 'Group rooms' }));
}

function groupLog() {
  return within(screen.getByRole('log', { name: 'Group conversation' }));
}

function sendToGroup(text) {
  fireEvent.change(screen.getByRole('textbox', { name: 'Group message' }), { target: { value: text } });
  fireEvent.click(screen.getByRole('button', { name: 'Send to group' }));
}

async function openGroups() {
  window.history.replaceState(null, '', '/group-chats');
  render(React.createElement(App));
  await screen.findByRole('log', { name: 'Group conversation' });
  await groupLog().findByText('Say hello');
}

test('group chats open on real rooms, send to everyone and show companions’ replies with mentions', async () => {
  seedChats([savedChat('individual', 'aarav', 'My individual chat')]);
  await openGroups();
  assert.ok(screen.getByRole('heading', { level: 1, name: 'Group Chats' }));
  assert.equal(Boolean(screen.queryByText(/preview|sample conversation/i)), false);
  assert.deepEqual(rooms().getAllByRole('button').filter(button => button.classList.contains('group-row'))
    .map(button => button.querySelector('strong').textContent), ['Family Room', 'Best Friends', 'Career Guidance', 'Weekend Hangout']);
  assert.equal(rooms().getByRole('button', { name: /Family Room/ }).getAttribute('aria-current'), 'true');
  assert.ok(rooms().getByRole('button', { name: 'New group' }));
  const info = within(screen.getByRole('complementary', { name: 'Group info' }));
  assert.deepEqual(info.getAllByRole('listitem').slice(0, 5).map(item => item.querySelector('strong').textContent),
    ['You', 'Maa', 'Papa', 'Arjun Bhaiya', 'Ananya Didi']);
  assert.ok(info.getByText(/keeps the latest 2,000 messages/));
  fireEvent.click(screen.getByRole('button', { name: 'Group info' }));
  assert.equal(Boolean(screen.queryByRole('complementary', { name: 'Group info' })), false, 'the panel folds away');
  fireEvent.click(screen.getByRole('button', { name: 'Group info' }));

  const composer = screen.getByRole('textbox', { name: 'Group message' });
  fireEvent.change(composer, { target: { value: 'Hi @ar' } });
  assert.ok(screen.getByRole('button', { name: 'Mention Arjun Bhaiya' }));
  assert.equal(Boolean(screen.queryByRole('button', { name: 'Mention Aarav' })), false, 'only members can be mentioned');
  fireEvent.keyDown(composer, { key: 'Enter' });
  assert.equal(composer.value, 'Hi @Arjun ');
  fireEvent.change(composer, { target: { value: 'Hi @Arjun how was work?' } });
  fireEvent.keyDown(composer, { key: 'Enter' });
  await groupLog().findByText('Arjun Bhaiya reply 1');
  assert.equal(composer.value, '');
  const [sent] = groups.sends;
  assert.equal(sent.text, 'Hi @Arjun how was work?');
  assert.match(sent.turn_id, /^turn-[\w-]{8,}$/);
  assert.deepEqual([sent.epoch, sent.base_seq], [1, 0]);
  assert.equal(document.querySelector('.group-message-mine mark').textContent, '@Arjun');
  assert.deepEqual(groupLog().getAllByRole('heading').map(heading => heading.textContent), ['You', 'Arjun Bhaiya']);
  await waitFor(() => assert.ok(groups.requests.some(request => request.path.endsWith('/read'))));

  fireEvent.change(screen.getByRole('searchbox', { name: 'Search groups' }), { target: { value: 'kabir' } });
  assert.deepEqual(rooms().getAllByRole('button').filter(button => button.classList.contains('group-row')).length, 1);
  fireEvent.click(rooms().getByRole('button', { name: /Career Guidance/ }));
  await groupLog().findByText('Say hello');
  fireEvent.change(screen.getByRole('searchbox', { name: 'Search groups' }), { target: { value: '' } });
  fireEvent.click(rooms().getByRole('button', { name: /Family Room/ }));
  assert.ok(groupLog().getByText('Arjun Bhaiya reply 1'));
  assert.ok(within(rooms().getByRole('button', { name: /Family Room/ })).getByText('Arjun: Arjun Bhaiya reply 1'));
  assert.equal(requests.length, 0, 'no private chat request');
  visit('Chats');
  assert.ok(within(await screen.findByRole('log', { name: 'Conversation messages' })).getByText('My individual chat'));
});

test('group replies are paced, failures can be retried, extra mentions are reported and a crisis gets JoySide AI support', async () => {
  await openGroups();
  groups.failNext({ status: 502, code: 'reply_failed', failure: 'no_reply' });
  sendToGroup('Hello everyone');
  await groupLog().findByText('The companions couldn’t answer this one.');
  fireEvent.click(groupLog().getByRole('button', { name: 'Retry' }));
  await groupLog().findByText('Maa reply 1');
  assert.equal(groups.sends.length, 2);
  assert.equal(groups.sends[0].turn_id, groups.sends[1].turn_id, 'a retry reuses the turn');
  assert.equal(Boolean(groupLog().queryByText('The companions couldn’t answer this one.')), false);

  sendToGroup('@Maa @Papa @Arjun @Ananya what should we cook?');
  await groupLog().findByText('Arjun Bhaiya reply 1');
  assert.ok(groupLog().getByText('Ananya Didi wasn’t asked this time: up to three companions reply to one message.'));
  assert.deepEqual(groupLog().getAllByText(/ reply \d$/).map(reply => reply.textContent).slice(-3), ['Maa reply 2', 'Papa reply 1', 'Arjun Bhaiya reply 1']);

  groupPace([60_000, 60_000]);
  const release = groups.hold();
  sendToGroup('@Maa @Papa how are you?');
  await groupLog().findByText('Companions are replying…');
  release();
  await groupLog().findByText('Maa is typing…');
  assert.equal(Boolean(groupLog().queryByText('Maa reply 3')), false, 'held back for pacing');
  fireEvent.click(rooms().getByRole('button', { name: /Best Friends/ }));
  fireEvent.click(rooms().getByRole('button', { name: /Family Room/ }));
  assert.ok(groupLog().getByText('Maa reply 3'), 'moving on shows what was waiting');
  assert.ok(groupLog().getByText('Papa reply 2'));
  groupPace([0, 0]);

  sendToGroup('I want to die');
  const support = await groupLog().findByRole('heading', { name: 'JoySide AI support' });
  assert.ok(support.closest('article').dataset.crisis);
  assert.equal(support.closest('article').querySelector('img'), null, 'not shown as a companion');

  groups.failNext({ status: 409, code: 'turn_in_progress', detail: 'busy', stored: false });
  sendToGroup('Still there?');
  await screen.findByText('The companions are still answering your last message.');
  assert.equal(screen.getByRole('textbox', { name: 'Group message' }).value, 'Still there?', 'the message goes back in the box');
});

test('replies written while the page was away are picked up after a reload', async () => {
  await openGroups();
  const release = groups.hold();
  sendToGroup('@Maa are you there?');
  await groupLog().findByText('Companions are replying…');
  cleanup();                                    // like reloading while the server is still writing
  window.history.replaceState(null, '', '/group-chats');
  render(React.createElement(App));
  await screen.findByRole('log', { name: 'Group conversation' });
  await groupLog().findByText('are you there?', { exact: false });
  assert.ok(groupLog().getByText('Companions are replying…'), 'the page knows replies are on their way');
  assert.equal(screen.getByRole('button', { name: 'Send to group' }).disabled, true);
  const checks = groups.requests.filter(request => request.method === 'GET' && /^\/groups\/[^/]+$/.test(request.path)).length;
  release();
  await groupLog().findByText('Maa reply 1');
  assert.ok(groups.requests.filter(request => request.method === 'GET' && /^\/groups\/[^/]+$/.test(request.path)).length > checks);
  await waitFor(() => assert.equal(Boolean(groupLog().queryByText('Companions are replying…')), false));
  assert.equal(groups.sends.length, 1, 'nothing was sent again');
  assert.equal(groupLog().getAllByText('Maa reply 1').length, 1);
});

let otherTabTurns = 0;
// What another tab of the same account would do: send straight to the server.
function sendFromAnotherTab(group, text) {
  otherTabTurns += 1;
  return groups.handle(`http://localhost:8000/groups/${group.id}/messages`, { method: 'POST',
    body: JSON.stringify({ text, turn_id: `turn-other-tab-${otherTabTurns}`, epoch: group.epoch, base_seq: group.last_seq }) });
}

test('a notice from another tab of the same account brings its messages in; any other notice is ignored', async () => {
  await openGroups();
  const family = groups.byTemplate('family');
  const sameAccount = new BroadcastChannel(`saathi-groups:${testAccount.id}`);
  const otherAccount = new BroadcastChannel('saathi-groups:supabase:someone-else');
  try {
    await sendFromAnotherTab(family, 'Hello from the other tab');
    const before = groups.requests.length;
    otherAccount.postMessage({ account: 'supabase:someone-else', group: family.id });
    sameAccount.postMessage({ account: 'supabase:someone-else', group: family.id });
    sameAccount.postMessage('not a notice');
    await new Promise(resolve => setTimeout(resolve, 60));
    assert.equal(groups.requests.length, before, 'nothing is asked for after another account’s notice');
    assert.equal(Boolean(groupLog().queryByText('Hello from the other tab')), false);

    sameAccount.postMessage({ account: testAccount.id, group: family.id });
    await groupLog().findByText('Hello from the other tab');
    await groupLog().findByText('Maa reply 1');
    const asked = groups.requests.slice(before).map(request => `${request.method} ${request.path}`);
    assert.ok(asked.includes('GET /groups') && asked.includes(`GET /groups/${family.id}/messages`), asked.join(', '));
    sameAccount.postMessage({ account: testAccount.id, group: family.id });
    await new Promise(resolve => setTimeout(resolve, 60));
    assert.equal(groupLog().getAllByText('Maa reply 1').length, 1, 'shown once');
    assert.equal(groupLog().getAllByText('Hello from the other tab').length, 1);
    assert.equal(groups.sends.length, 1, 'this page sent nothing');
  } finally {
    sameAccount.close();
    otherAccount.close();
  }
});

test('changes made here tell the account’s other tabs which group to look at, and nothing more', async () => {
  await openGroups();
  const family = groups.byTemplate('family');
  const listener = new BroadcastChannel(`saathi-groups:${testAccount.id}`);
  const notices = [];
  listener.onmessage = ({ data }) => notices.push(data);
  try {
    sendToGroup('A private plan for Sunday');
    await groupLog().findByText('Maa reply 1');
    await waitFor(() => assert.deepEqual(notices, [{ account: testAccount.id, group: family.id }]));
    const info = within(screen.getByRole('complementary', { name: 'Group info' }));
    fireEvent.click(info.getByRole('checkbox', { name: /Colour-code companions/ }));
    await waitFor(() => assert.equal(notices.length, 2));
    assert.ok(notices.every(notice => Object.keys(notice).join() === 'account,group'));
    assert.equal(JSON.stringify(notices).includes('Sunday'), false);
  } finally {
    listener.close();
  }
});

test('showing the page again, going back to the rooms and reopening a room catch up with other tabs', async () => {
  viewportWidth = 820;
  window.history.replaceState(null, '', '/group-chats');
  render(React.createElement(App));
  await screen.findByRole('navigation', { name: 'Group rooms' });
  fireEvent.click(rooms().getByRole('button', { name: /Best Friends/ }));
  await groupLog().findByText('Say hello');
  const friends = groups.byTemplate('friends');
  const family = groups.byTemplate('family');
  try {
    await sendFromAnotherTab(friends, 'Sent while this tab was hidden');
    Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => 'visible' });
    document.dispatchEvent(new window.Event('visibilitychange'));
    await groupLog().findByText('Sent while this tab was hidden');
    await groupLog().findByText('Aarav reply 1');

    await sendFromAnotherTab(family, 'A family plan from the other tab');
    fireEvent.click(screen.getByRole('button', { name: 'Back to groups' }));
    await waitFor(() => assert.match(rooms().getByRole('button', { name: /Family Room/ }).textContent, /Maa: Maa reply 1/));

    await sendFromAnotherTab(friends, 'One more from the other tab');
    fireEvent.click(rooms().getByRole('button', { name: /Best Friends/ }));
    await groupLog().findByText('One more from the other tab');
    await groupLog().findByText('Aarav reply 2');
    assert.equal(groupLog().getAllByText('Aarav reply 1').length, 1);
  } finally {
    delete document.visibilityState;
  }
});

test('a phone shows rooms first, then a full thread, and manages a new group through dialogs', async () => {
  profiles.set(testAccount.id, { ...profile, age: 16 });
  mobile = true;
  window.history.replaceState(null, '', '/group-chats');
  render(React.createElement(App));
  await screen.findByRole('navigation', { name: 'Group rooms' });
  assert.ok(rooms().getByRole('button', { name: /Family Room/ }));
  assert.equal(Boolean(screen.queryByRole('textbox', { name: 'Group message' })), false);
  fireEvent.click(rooms().getByRole('button', { name: 'New group' }));
  const setup = within(screen.getByRole('dialog', { name: 'New group' }));
  assert.equal(Boolean(setup.queryByRole('checkbox', { name: /Kiara|Aditya/ })), false, 'Partner companions need an adult profile');
  const create = setup.getByRole('button', { name: 'Create group' });
  fireEvent.change(setup.getByRole('textbox', { name: 'Group name' }), { target: { value: 'Sunday Chai' } });
  fireEvent.click(setup.getByRole('checkbox', { name: /Maa/ }));
  assert.equal(create.disabled, true);
  fireEvent.click(setup.getByRole('checkbox', { name: /Meera/ }));
  fireEvent.click(create);
  await screen.findByRole('heading', { name: 'Sunday Chai', level: 2 });
  assert.equal(Boolean(screen.queryByRole('navigation', { name: 'Group rooms' })), false);
  await groupLog().findByText('Say hello');
  sendToGroup('Hi both');
  await groupLog().findByText('Maa reply 1');

  fireEvent.click(screen.getByRole('button', { name: 'Group info' }));
  let info = within(screen.getByRole('dialog', { name: 'Group info' }));
  assert.ok(info.getByText('Meera'));
  fireEvent.click(info.getByRole('button', { name: 'Manage members' }));
  const manage = within(screen.getByRole('dialog', { name: 'Manage members' }));
  fireEvent.click(manage.getByRole('checkbox', { name: /^Papa/ }));
  const share = manage.getByRole('checkbox', { name: /Share the earlier conversation with Papa/ });
  assert.equal(share.checked, false, 'new companions see only what comes next unless the user shares');
  fireEvent.click(manage.getByRole('button', { name: 'Save members' }));
  await waitFor(() => assert.equal(Boolean(screen.queryByRole('dialog', { name: 'Manage members' })), false));
  const change = groups.requests.find(request => request.path.endsWith('/members'));
  assert.deepEqual(change.body, { revision: 1, members: ['maa', 'meera', 'papa'], share_history: [] });

  fireEvent.click(screen.getByRole('button', { name: 'Group info' }));
  info = within(screen.getByRole('dialog', { name: 'Group info' }));
  fireEvent.click(info.getByRole('button', { name: 'Clear…' }));
  const clearing = within(screen.getByRole('dialog', { name: 'Clear Sunday Chai' }));
  assert.equal(clearing.getByRole('radio', { name: /^The conversation/ }).checked, true);
  assert.ok(clearing.getByText(/Saved details stay/));
  fireEvent.click(clearing.getByRole('button', { name: 'Clear' }));
  await groupLog().findByText('Say hello');
  assert.deepEqual(groups.requests.find(request => request.path.endsWith('/clear')).body, { conversation: true, memories: false });

  fireEvent.click(screen.getByRole('button', { name: 'Group info' }));
  fireEvent.click(within(screen.getByRole('dialog', { name: 'Group info' })).getByRole('button', { name: 'Delete group' }));
  fireEvent.click(within(screen.getByRole('dialog', { name: 'Delete Sunday Chai?' })).getByRole('button', { name: 'Delete group' }));
  await screen.findByRole('navigation', { name: 'Group rooms' });
  assert.ok(rooms().getByRole('button', { name: /Family Room/ }));
  assert.equal(Boolean(rooms().queryByRole('button', { name: /Sunday Chai/ })), false);
  fireEvent.click(rooms().getByRole('button', { name: /Best Friends/ }));
  await screen.findByRole('heading', { name: 'Best Friends', level: 2 });
  fireEvent.click(screen.getByRole('button', { name: 'Back to groups' }));
  assert.ok(rooms().getByRole('button', { name: /Best Friends/ }));
});

test('a tablet shows rooms, then a full-width thread with Back, and keeps the info panel as a drawer', async () => {
  viewportWidth = 820;
  window.history.replaceState(null, '', '/group-chats');
  render(React.createElement(App));
  await screen.findByRole('navigation', { name: 'Group rooms' });
  assert.ok(document.querySelector('.app-rail') && !document.querySelector('.app-tab-bar'), 'a tablet keeps the side rail');
  assert.equal(Boolean(screen.queryByRole('log', { name: 'Group conversation' })), false, 'no room opens by itself');
  assert.equal(Boolean(screen.queryByText('No group open')), false);
  fireEvent.click(rooms().getByRole('button', { name: /Best Friends/ }));
  const heading = await screen.findByRole('heading', { name: 'Best Friends', level: 2 });
  assert.equal(Boolean(screen.queryByRole('navigation', { name: 'Group rooms' })), false, 'the conversation has the whole width');
  await waitFor(() => assert.equal(document.activeElement, heading));
  await groupLog().findByText('Say hello');
  assert.equal(Boolean(screen.queryByRole('complementary', { name: 'Group info' })), false, 'info starts closed');
  const button = screen.getByRole('button', { name: 'Group info' });
  fireEvent.click(button);
  const drawer = screen.getByRole('complementary', { name: 'Group info' });
  assert.equal(button.getAttribute('aria-expanded'), 'true');
  assert.equal(Boolean(screen.queryByRole('dialog', { name: 'Group info' })), false, 'a drawer, not the phone dialog');
  fireEvent.click(within(drawer).getByRole('button', { name: 'Close group info' }));
  assert.equal(Boolean(screen.queryByRole('complementary', { name: 'Group info' })), false);
  sendToGroup('Hi everyone');
  await groupLog().findByText(/reply 1/);
  fireEvent.click(screen.getByRole('button', { name: 'Back to groups' }));
  await waitFor(() => assert.equal(document.activeElement, screen.getByRole('heading', { name: 'Rooms', level: 2 })));
  assert.equal(rooms().getByRole('button', { name: /Best Friends/ }).getAttribute('aria-current'), null);

  cleanup();
  viewportWidth = 1024;
  render(React.createElement(App));
  await screen.findByRole('log', { name: 'Group conversation' });
  assert.ok(screen.getByRole('navigation', { name: 'Group rooms' }), 'wider screens keep rooms beside the conversation');
  assert.equal(Boolean(screen.queryByRole('button', { name: 'Back to groups' })), false);
});

test('group settings, saved details and an unavailable Partner follow the server', async () => {
  groups.seed();
  const family = groups.byTemplate('family');
  groups.remember(family.id, 'learn the guitar');
  await openGroups();
  const info = () => within(screen.getByRole('complementary', { name: 'Group info' }));
  await info().findByText('learn the guitar');
  fireEvent.click(info().getByRole('checkbox', { name: /Remember details I share here/ }));
  await waitFor(() => assert.equal(info().getByRole('checkbox', { name: /Remember details I share here/ }).checked, true));
  assert.deepEqual(groups.requests.find(request => request.method === 'PATCH').body, { revision: 1, settings: { remember_details: true } });
  fireEvent.click(info().getByRole('button', { name: 'Forget “learn the guitar”' }));
  await waitFor(() => assert.equal(Boolean(info().queryByText('learn the guitar')), false));
  family.revision += 1;     // changed in another tab
  fireEvent.click(info().getByRole('checkbox', { name: /Colour-code companions/ }));
  await info().findByText('This group changed in another tab. Try again.');
  assert.equal(info().getByRole('checkbox', { name: /Colour-code companions/ }).checked, true);
  cleanup();

  groups.seed();
  const friends = groups.byTemplate('friends');
  friends.members.push({ companion: 'kiara', position: 2, sees_from_seq: 0, joined_at: friends.created_at });
  friends.members = friends.members.filter(member => member.companion !== 'aarav');
  profiles.set(testAccount.id, { ...profile, age: 16 });
  await openGroups();
  fireEvent.click(rooms().getByRole('button', { name: /Best Friends/ }));
  assert.ok(await screen.findByText('Unavailable to your profile'));
  assert.equal(screen.getByRole('textbox', { name: 'Group message' }).disabled, true);
  assert.ok(screen.getByText('This group needs at least two companions you can talk to.'));
});

test('an adult is offered their preferred Partner, and a group keeps a Partner they no longer prefer', async () => {
  profiles.set(testAccount.id, { ...profile, age: 18, gender: 'woman' });
  groups.seed();
  const friends = groups.byTemplate('friends');
  friends.members.push({ companion: 'kiara', position: 2, sees_from_seq: 0, joined_at: friends.created_at });
  await openGroups();
  fireEvent.click(rooms().getByRole('button', { name: 'New group' }));
  const setup = within(screen.getByRole('dialog', { name: 'New group' }));
  assert.ok(setup.getByRole('checkbox', { name: /Aditya/ }));
  assert.equal(Boolean(setup.queryByRole('checkbox', { name: /Kiara/ })), false, 'like Chats, only the preferred Partner');
  fireEvent.click(setup.getByRole('button', { name: 'Cancel' }));
  fireEvent.click(rooms().getByRole('button', { name: /Best Friends/ }));
  await screen.findByRole('heading', { name: 'Best Friends', level: 2 });
  fireEvent.click(within(screen.getByRole('complementary', { name: 'Group info' })).getByRole('button', { name: 'Manage members' }));
  const manage = within(screen.getByRole('dialog', { name: 'Manage members' }));
  const kiara = manage.getByRole('checkbox', { name: /Kiara/ });
  assert.deepEqual([kiara.checked, kiara.disabled], [true, false]);
  fireEvent.click(manage.getByRole('checkbox', { name: /Aditya/ }));
  assert.ok(manage.getByText('A group can include one Partner companion.'));
  fireEvent.click(manage.getByRole('checkbox', { name: /Aditya/ }));
  fireEvent.click(kiara);
  fireEvent.click(manage.getByRole('button', { name: 'Save members' }));
  await waitFor(() => assert.equal(Boolean(screen.queryByRole('dialog', { name: 'Manage members' })), false));
  assert.deepEqual(groups.requests.find(request => request.path.endsWith('/members')).body.members, ['aarav', 'meera']);
});

test('diary entries save locally and support calendar browsing, search, filters and gratitude', async () => {
  window.history.replaceState(null, '', '/my-diary');
  let view = render(React.createElement(App));
  await screen.findByRole('heading', { name: 'Every story begins with a page' });
  fireEvent.click(screen.getByRole('button', { name: 'Write about it' }));
  let editor = within(screen.getByRole('dialog', { name: 'New diary entry' }));
  assert.ok(editor.getByRole('blockquote'));
  fireEvent.change(editor.getByRole('textbox', { name: 'Title' }), { target: { value: 'A quiet evening' } });
  fireEvent.change(editor.getByLabelText('Date'), { target: { value: '2024-02-29' } });
  fireEvent.change(editor.getByRole('textbox', { name: 'Your writing' }), { target: { value: 'On the way home I saw the jacaranda in bloom.' } });
  fireEvent.click(editor.getByRole('radio', { name: 'Good' }));
  fireEvent.click(editor.getByRole('checkbox', { name: 'Family' }));
  fireEvent.click(editor.getByRole('button', { name: 'Save entry' }));
  assert.ok(screen.getByText('Entry saved in this browser.'));
  assert.equal(requests.length, 0);
  const calendar = screen.getByRole('region', { name: 'Calendar' });
  const february = new Date(2024, 1, 1).toLocaleDateString(undefined, { month: 'long', year: 'numeric' });
  assert.ok(within(calendar).getByText(february));
  const leapDay = calendar.querySelector('[data-day="2024-02-29"]');
  assert.equal(leapDay.dataset.entries, 'true');
  assert.match(leapDay.getAttribute('aria-label'), /1 entry/);
  fireEvent.click(leapDay);
  assert.equal(leapDay.getAttribute('aria-pressed'), 'true');
  assert.ok(screen.getByRole('button', { name: 'A quiet evening' }));
  fireEvent.click(calendar.querySelector('[data-day="2024-02-28"]'));
  assert.ok(screen.getByRole('heading', { name: 'A blank page for this day' }));
  fireEvent.click(screen.getByRole('button', { name: 'Reset filters' }));
  fireEvent.change(screen.getByRole('searchbox', { name: 'Search entries' }), { target: { value: 'JACARANDA' } });
  fireEvent.change(screen.getByRole('combobox', { name: 'Filter by tag' }), { target: { value: 'family' } });
  assert.ok(screen.getByRole('button', { name: 'A quiet evening' }));
  fireEvent.change(screen.getByRole('combobox', { name: 'Filter by mood' }), { target: { value: 'low' } });
  assert.ok(screen.getByRole('heading', { name: 'No matching entries' }));
  fireEvent.click(screen.getByRole('button', { name: 'Clear filters' }));
  fireEvent.click(screen.getByRole('button', { name: 'Add gratitude' }));
  editor = within(screen.getByRole('dialog', { name: 'New gratitude note' }));
  assert.equal(editor.getByRole('checkbox', { name: 'Gratitude' }).checked, true);
  fireEvent.change(editor.getByRole('textbox', { name: 'Your writing' }), { target: { value: 'Tea with my neighbour.' } });
  fireEvent.click(editor.getByRole('button', { name: 'Save entry' }));
  fireEvent.click(screen.getByRole('button', { name: 'View gratitude entries' }));
  assert.ok(screen.getByRole('button', { name: 'Gratitude note' }));
  assert.equal(screen.queryByRole('button', { name: 'A quiet evening' }), null);
  view.unmount();
  view = render(React.createElement(App));
  assert.ok(await screen.findByRole('button', { name: 'A quiet evening' }));
  assert.ok(screen.getByRole('button', { name: 'Gratitude note' }));
  view.unmount();
  currentAccount = { id: 'other-diary-account', email: 'other@example.device' };
  profiles.set(currentAccount.id, profile);
  render(React.createElement(App));
  assert.ok(await screen.findByRole('heading', { name: 'Every story begins with a page' }));
  assert.equal(screen.queryByText(/jacaranda/), null);
});

function storageSnapshot() {
  return Object.fromEntries(Array.from({ length: localStorage.length }, (_, index) => localStorage.key(index)).sort()
    .map(key => [key, localStorage.getItem(key)]));
}

// Discuss (docs/MY_DIARY.md): nothing leaves the device until the user has chosen the text and the
// companion and confirmed the preview, and then only that text and their message do.
test('discussing part of a diary entry sends only the confirmed text, after a preview, and keeps nothing', async () => {
  profiles.set(testAccount.id, { ...profile, age: 16 });
  seedChats([savedChat('one-to-one', 'aarav', 'An existing chat message')]);
  const writing = 'Morning was fine.\nThe exam result still stings.\nEvening walk helped.';
  localStorage.setItem(`saathi_diary:${testAccount.id}`, JSON.stringify([
    { id: 'private', title: 'For my eyes', body: writing, day: '2024-02-29', mood: 'tense', tags: ['work'], updatedAt: 1 },
    { id: 'other', title: 'Another entry', body: 'Not part of this', day: '2024-02-28', updatedAt: 1 },
  ]));
  window.history.replaceState(null, '', '/my-diary');
  render(React.createElement(App));
  fireEvent.click(await screen.findByRole('button', { name: 'For my eyes' }));
  const editor = within(screen.getByRole('dialog', { name: 'Edit entry' }));
  const body = editor.getByRole('textbox', { name: 'Your writing' });
  const select = () => body.setSelectionRange(writing.indexOf('The exam'), writing.indexOf('\nEvening'));
  const openDiscuss = () => {
    select();
    fireEvent.click(editor.getByRole('button', { name: 'Discuss with a companion' }));
    return within(screen.getByRole('dialog', { name: 'Discuss with a companion' }));
  };
  let discuss = openDiscuss();
  const before = storageSnapshot();
  assert.equal(discuss.getByRole('textbox', { name: 'Your selected text' }).value, 'The exam result still stings.');
  fireEvent.click(discuss.getByRole('button', { name: 'Choose a companion' }));
  assert.equal(discuss.queryByRole('radio', { name: /Kiara|Aditya/ }), null, 'partners are offered to adults only');
  fireEvent.click(discuss.getByRole('radio', { name: /Aarav/ }));
  await pause(20);
  assert.deepEqual(diary.requests, [], 'opening and choosing a companion send nothing');
  fireEvent.click(discuss.getByRole('button', { name: 'Check what will be sent' }));
  assert.equal(discuss.getByRole('figure', { name: 'Text you’re sharing' }).querySelector('blockquote').textContent, 'The exam result still stings.');
  assert.ok(discuss.getByText(/The provider may keep copies for a limited time/));
  fireEvent.click(discuss.getByRole('button', { name: 'Cancel' }));
  assert.equal(screen.queryByRole('dialog', { name: 'Discuss with a companion' }), null);
  await pause(20);
  assert.deepEqual(diary.requests, [], 'cancelling sends nothing');

  discuss = openDiscuss();
  fireEvent.click(discuss.getByRole('button', { name: 'Choose a companion' }));
  fireEvent.click(discuss.getByRole('radio', { name: /Aarav/ }));
  fireEvent.click(discuss.getByRole('button', { name: 'Check what will be sent' }));
  fireEvent.change(discuss.getByRole('textbox', { name: 'Your message to Aarav' }), { target: { value: 'Can we talk about this?' } });
  diary.replies.push('That sounds hard. What stings most?');
  fireEvent.click(discuss.getByRole('button', { name: 'Send to Aarav' }));
  const talk = within(await screen.findByRole('dialog', { name: 'Talking with Aarav' }));
  await talk.findByText('That sounds hard. What stings most?');
  assert.deepEqual(diary.asked(), ['POST /diary/discuss']);
  const [first] = diary.requests;
  assert.deepEqual(Object.keys(first.body).sort(), ['companion', 'excerpt', 'history', 'message', 'turn_id'], 'no other fields are sent');
  assert.deepEqual({ ...first.body, turn_id: null }, { companion: 'aarav', excerpt: 'The exam result still stings.', message: 'Can we talk about this?',
    history: [], turn_id: null });
  assert.match(first.body.turn_id, /^diary-[0-9a-f-]{36}$/);
  assert.doesNotMatch(JSON.stringify(first), /For my eyes|tense|2024-02-29|Morning was fine|Evening walk|Another entry|Not part of this/);

  diary.failNext('network');
  fireEvent.change(talk.getByRole('textbox', { name: 'Message Aarav' }), { target: { value: 'The result itself.' } });
  fireEvent.click(talk.getByRole('button', { name: 'Send' }));
  await talk.findByText('Couldn’t reach JoySide AI. Check your connection and try again.');
  fireEvent.click(talk.getByRole('button', { name: 'Try again' }));
  await talk.findByText('Thank you for sharing that with me.');
  const [, failed, retried] = diary.requests;
  assert.equal(retried.body.turn_id, failed.body.turn_id, 'a retry reuses its turn ID');
  assert.equal(retried.body.excerpt, 'The exam result still stings.');
  assert.deepEqual(retried.body.history, [{ role: 'user', text: 'Can we talk about this?' }, { role: 'assistant', text: 'That sounds hard. What stings most?' }]);

  fireEvent.click(talk.getByRole('button', { name: 'End conversation' }));
  fireEvent.click(within(talk.getByRole('group', { name: 'End the conversation' })).getByRole('button', { name: 'End conversation' }));
  assert.equal(screen.queryByRole('dialog', { name: 'Talking with Aarav' }), null);
  assert.deepEqual(storageSnapshot(), before, 'nothing about the conversation was stored');
  assert.equal(requests.length, 0, 'no chat or voice request');
  assert.equal(memoryRequests.length, 0, 'no saved details were read or written');
  assert.equal(relaxAudio.length, 0);
  assert.equal(body.value, writing);
  openDiscuss();
  assert.equal(screen.queryByText('That sounds hard. What stings most?'), null, 'closing ended the conversation');
});

test('a diary excerpt over the limit is never cut: the user is asked to shorten it, and nothing is sent', async () => {
  localStorage.setItem(`saathi_diary:${testAccount.id}`, JSON.stringify([
    { id: 'long', title: 'Long one', body: `${'🙂'.repeat(1_000)}${'a'.repeat(1_001)}`, day: '2024-03-01', updatedAt: 1 },
  ]));
  window.history.replaceState(null, '', '/my-diary');
  render(React.createElement(App));
  fireEvent.click(await screen.findByRole('button', { name: 'Long one' }));
  fireEvent.click(screen.getByRole('button', { name: 'Discuss with a companion' }));
  const discuss = within(screen.getByRole('dialog', { name: 'Discuss with a companion' }));
  const text = discuss.getByRole('textbox', { name: 'Your entry' });
  assert.equal(text.value.length, 3_001, 'the whole entry, as written');
  assert.ok(discuss.getByText('2,001 of 2,000 characters'));
  assert.match(discuss.getByRole('alert').textContent, /longer than 2,000 characters\. Shorten it to share it\. Nothing is cut for you\./);
  assert.equal(discuss.getByRole('button', { name: 'Choose a companion' }).disabled, true);
  fireEvent.change(text, { target: { value: `${'🙂'.repeat(1_000)}${'a'.repeat(1_000)}` } });
  assert.equal(discuss.queryByRole('alert'), null);
  fireEvent.click(discuss.getByRole('button', { name: 'Choose a companion' }));
  assert.ok(discuss.getByRole('radio', { name: /Kiara|Aditya/ }), 'an adult can choose their partner companion');
  fireEvent.click(discuss.getByRole('button', { name: 'Close dialog' }));
  await pause(20);
  assert.deepEqual(diary.requests, []);
  assert.equal(JSON.parse(localStorage.getItem(`saathi_diary:${testAccount.id}`))[0].body.length, 3_001);
});

test('a diary storage failure keeps the draft open and a later save can succeed', async () => {
  const { setItem } = window.Storage.prototype;
  window.history.replaceState(null, '', '/my-diary');
  render(React.createElement(App));
  fireEvent.click(await screen.findByRole('button', { name: 'New entry' }));
  const editor = within(screen.getByRole('dialog', { name: 'New diary entry' }));
  const body = editor.getByRole('textbox', { name: 'Your writing' });
  fireEvent.change(body, { target: { value: 'Keep this draft here.' } });
  try {
    window.Storage.prototype.setItem = function (key, value) {
      if (key.startsWith('saathi_diary:')) throw new DOMException('Full', 'QuotaExceededError');
      return setItem.call(this, key, value);
    };
    fireEvent.click(editor.getByRole('button', { name: 'Save entry' }));
    assert.match(editor.getByRole('alert').textContent, /couldn’t save the entry/);
    assert.equal(body.value, 'Keep this draft here.');
    assert.equal(screen.queryByText('Entry saved in this browser.'), null);
  } finally {
    window.Storage.prototype.setItem = setItem;
  }
  fireEvent.click(editor.getByRole('button', { name: 'Save entry' }));
  assert.ok(screen.getByText('Entry saved in this browser.'));
  assert.ok(screen.getByText('Keep this draft here.'));
  assert.equal(requests.length, 0);
});

// The next four tests are regressions for the data-loss defects found in the Phase A audit
// (docs/MY_DIARY.md). Each one fails against the previous src/lib/diary.js.
test('editing one diary entry keeps other entries’ unknown fields, moods and tags, and records this version can’t show', async () => {
  const key = `saathi_diary:${testAccount.id}`;
  const future = { id: 'future', title: 'From a newer version', body: 'Kept as it is.', day: '2024-02-28', mood: 'nostalgic',
    tags: ['work', 'Late night'], updatedAt: 5, attachments: [{ kind: 'sketch', ref: 'local-1' }], weather: 'rain' };
  const unsupported = { id: 'voice-1', kind: 'voice-note', seconds: 42 };
  localStorage.setItem(key, JSON.stringify([
    future,
    { id: 'mine', title: 'Edit me', body: 'Before', day: '2024-02-29', mood: 'good', tags: ['family'], updatedAt: 6 },
    unsupported,
  ]));
  window.history.replaceState(null, '', '/my-diary');
  render(React.createElement(App));
  fireEvent.click(await screen.findByRole('button', { name: 'Edit me' }));
  const editor = within(screen.getByRole('dialog', { name: 'Edit entry' }));
  fireEvent.change(editor.getByRole('textbox', { name: 'Your writing' }), { target: { value: 'After' } });
  fireEvent.click(editor.getByRole('button', { name: 'Save entry' }));
  assert.ok(screen.getByText('Entry saved in this browser.'));
  const stored = JSON.parse(localStorage.getItem(key));
  assert.deepEqual(stored[0], future);
  assert.deepEqual(stored[2], unsupported);
  assert.equal(stored[1].body, 'After');
  assert.deepEqual([stored[1].mood, stored[1].tags], ['good', ['family']]);
  assert.ok(screen.getByText(/1 saved record can’t be shown in this version of JoySide AI/));
  assert.ok(screen.getAllByRole('list', { name: 'Entry tags' }).some(list => list.textContent.includes('Late night')));
  assert.equal(requests.length, 0);
});

test('diary data that can’t be read is never written over and can be downloaded before starting again', async () => {
  const key = `saathi_diary:${testAccount.id}`;
  for (const raw of ['[{"id":"cut-off","body":"Half a', '{"entries":[]}']) {
    localStorage.setItem(key, raw);
    window.history.replaceState(null, '', '/my-diary');
    const view = render(React.createElement(App));
    const recovery = within(await screen.findByRole('alert', { name: 'Your diary on this device can’t be read' }));
    assert.equal(screen.getByRole('button', { name: 'New entry' }).disabled, true);
    assert.equal(screen.getByRole('button', { name: 'Add gratitude' }).disabled, true);
    assert.ok(recovery.getByRole('button', { name: 'Download the unreadable data' }));
    assert.equal(localStorage.getItem(key), raw);
    view.unmount();
  }
  window.history.replaceState(null, '', '/relax-together');
  const relax = render(React.createElement(App));
  await screen.findByRole('heading', { name: 'Relax Together', level: 1 });
  assert.equal(localStorage.getItem(key), '{"entries":[]}');
  relax.unmount();
  window.history.replaceState(null, '', '/my-diary');
  render(React.createElement(App));
  fireEvent.click(await screen.findByRole('button', { name: 'Start a new journal…' }));
  const confirm = within(screen.getByRole('dialog', { name: 'Start a new journal?' }));
  fireEvent.click(confirm.getByRole('button', { name: 'Keep a copy and start fresh' }));
  assert.equal(localStorage.getItem(`saathi_diary_backup:${testAccount.id}`), '{"entries":[]}');
  assert.equal(localStorage.getItem(key), '[]');
  assert.ok(await screen.findByRole('heading', { name: 'Every story begins with a page' }));
  assert.equal(screen.getByRole('button', { name: 'New entry' }).disabled, false);
});

test('diary writing is saved exactly as typed, including spaces, line breaks and mixed scripts', async () => {
  const title = '  आज की बात 🌧️ ';
  const body = '\n  Aaj mann shaant tha — café, chai ☕\n\n\tदूसरी पंक्ति  👩🏽‍💻\u0301  \n\n';
  window.history.replaceState(null, '', '/my-diary');
  const view = render(React.createElement(App));
  fireEvent.click(await screen.findByRole('button', { name: 'New entry' }));
  const editor = within(screen.getByRole('dialog', { name: 'New diary entry' }));
  fireEvent.change(editor.getByRole('textbox', { name: 'Title' }), { target: { value: title } });
  fireEvent.change(editor.getByRole('textbox', { name: 'Your writing' }), { target: { value: body } });
  fireEvent.change(editor.getByRole('textbox', { name: 'New tag' }), { target: { value: '  सुबह की सैर ' } });
  fireEvent.click(editor.getByRole('button', { name: 'Add tag' }));
  fireEvent.click(editor.getByRole('button', { name: 'Save entry' }));
  const [stored] = JSON.parse(localStorage.getItem(`saathi_diary:${testAccount.id}`));
  assert.equal(stored.title, title);
  assert.equal(stored.body, body);
  assert.deepEqual(stored.tags, ['सुबह की सैर']);
  view.unmount();
  render(React.createElement(App));
  fireEvent.click(await screen.findByRole('button', { name: title.trim() }));
  assert.equal(screen.getByRole('textbox', { name: 'Your writing' }).value, body);
  assert.equal(screen.getByRole('textbox', { name: 'Title' }).value, title);
});

test('unsaved diary writing comes back after a reload and is removed once saved', async () => {
  const draftsKey = `saathi_diary_drafts:${testAccount.id}`;
  window.history.replaceState(null, '', '/my-diary');
  let view = render(React.createElement(App));
  fireEvent.click(await screen.findByRole('button', { name: 'New entry' }));
  fireEvent.change(screen.getByRole('textbox', { name: 'Your writing' }), { target: { value: 'Half a thought  ' } });
  view.unmount();
  assert.equal(JSON.parse(localStorage.getItem(draftsKey))[0].fields.body, 'Half a thought  ');
  assert.equal(localStorage.getItem(`saathi_diary:${testAccount.id}`), null);
  view = render(React.createElement(App));
  const drafts = within(await screen.findByRole('region', { name: 'Unsaved drafts' }));
  fireEvent.click(drafts.getByRole('button', { name: 'Continue writing' }));
  const editor = within(screen.getByRole('dialog', { name: 'New diary entry' }));
  assert.equal(editor.getByRole('textbox', { name: 'Your writing' }).value, 'Half a thought  ');
  assert.ok(editor.getByText(/Your unsaved draft from .* is back/));
  fireEvent.change(editor.getByRole('textbox', { name: 'Your writing' }), { target: { value: 'Half a thought, finished.' } });
  fireEvent.click(editor.getByRole('button', { name: 'Save entry' }));
  assert.equal(localStorage.getItem(draftsKey), null);
  assert.equal(screen.queryByRole('region', { name: 'Unsaved drafts' }), null);
  fireEvent.click(screen.getByRole('button', { name: 'Untitled entry' }));
  fireEvent.change(screen.getByRole('textbox', { name: 'Your writing' }), { target: { value: 'An edit I forgot to save' } });
  view.unmount();
  render(React.createElement(App));
  fireEvent.click(await screen.findByRole('button', { name: 'Untitled entry' }));
  assert.equal(screen.getByRole('textbox', { name: 'Your writing' }).value, 'An edit I forgot to save');
  assert.ok(screen.getByText(/Your unsaved draft from .* is back/));
  fireEvent.click(screen.getByRole('button', { name: 'Discard draft' }));
  assert.equal(screen.getByRole('textbox', { name: 'Your writing' }).value, 'Half a thought, finished.');
  assert.equal(localStorage.getItem(draftsKey), null);
  assert.equal(requests.length, 0);
});

test('a diary entry changed in another tab is not overwritten, and both versions can be kept', async () => {
  const key = `saathi_diary:${testAccount.id}`;
  localStorage.setItem(key, JSON.stringify([{ id: 'shared', title: 'Two tabs', body: 'Original', day: '2024-02-29', updatedAt: 10 }]));
  window.history.replaceState(null, '', '/my-diary');
  render(React.createElement(App));
  fireEvent.click(await screen.findByRole('button', { name: 'Two tabs' }));
  const editor = within(screen.getByRole('dialog', { name: 'Edit entry' }));
  fireEvent.change(editor.getByRole('textbox', { name: 'Your writing' }), { target: { value: 'Written in this tab' } });
  localStorage.setItem(key, JSON.stringify([{ id: 'shared', title: 'Two tabs', body: 'Written in the other tab', day: '2024-02-29', updatedAt: 11 }]));
  fireEvent.click(editor.getByRole('button', { name: 'Save entry' }));
  const conflict = within(editor.getByRole('alert', { name: 'Two versions of this entry' }));
  assert.ok(conflict.getByText('Written in the other tab'));
  assert.equal(JSON.parse(localStorage.getItem(key))[0].body, 'Written in the other tab');
  fireEvent.click(conflict.getByRole('button', { name: 'Save mine as a new entry' }));
  const stored = JSON.parse(localStorage.getItem(key));
  assert.deepEqual(stored.map(entry => entry.body), ['Written in the other tab', 'Written in this tab']);
  assert.notEqual(stored[1].id, 'shared');
  assert.equal(requests.length, 0);
});

// Every tab writes its preferences back whole, so a tab opened earlier used to switch My Diary's privacy
// choices back on after another tab had turned them off. Only those four choices are protected here.
test('a tab opened earlier can’t switch My Diary’s drafts, autosave or cloud journal back on', async () => {
  const key = `saathi_preferences:${testAccount.id}`;
  diaryPreferences({ diaryDrafts: true, diaryAutosave: true, diaryCloud: true, diaryNewEntries: 'cloud' });
  window.history.replaceState(null, '', '/settings?section=appearance');
  render(React.createElement(App));
  await screen.findByRole('radio', { name: 'Dark mode' });
  const turnedOff = { diaryDrafts: false, diaryAutosave: false, diaryCloud: false, diaryNewEntries: 'device' };
  const choices = () => {
    const stored = JSON.parse(localStorage.getItem(key));
    return Object.fromEntries(Object.keys(turnedOff).map(name => [name, stored[name]]));
  };
  // Another tab turns them off, and this tab writes a change of its own before it hears about it.
  localStorage.setItem(key, JSON.stringify({ ...JSON.parse(localStorage.getItem(key)), ...turnedOff }));
  fireEvent.click(screen.getByRole('radio', { name: 'Dark mode' }));
  assert.equal(JSON.parse(localStorage.getItem(key)).theme, 'dark');
  assert.deepEqual(choices(), turnedOff);
  // When it hears about another tab's change, it follows the diary's choices and writes nothing back.
  localStorage.setItem(key, JSON.stringify({ ...JSON.parse(localStorage.getItem(key)), theme: 'light', diaryAutosave: true }));
  await act(async () => { window.dispatchEvent(new window.StorageEvent('storage', { key })); });
  assert.equal(JSON.parse(localStorage.getItem(key)).theme, 'light', 'this tab’s older theme isn’t written back');
  visitSetting('My Diary');
  const writing = within(await screen.findByRole('region', { name: 'Writing' }));
  assert.equal(writing.getByRole('switch', { name: 'Keep unsaved drafts on this device' }).checked, false);
  assert.equal(writing.getByRole('switch', { name: 'Save entries automatically' }).checked, true);
  // A choice made in this tab is still saved.
  fireEvent.click(writing.getByRole('switch', { name: 'Save entries automatically' }));
  assert.equal(choices().diaryAutosave, false);
  assert.deepEqual(diary.asked(), ['GET /diary/settings'], 'the cloud journal is only read, never changed');
});

test('an open diary editor keeps no draft once another tab has turned drafts off', async () => {
  const key = `saathi_preferences:${testAccount.id}`;
  window.history.replaceState(null, '', '/my-diary');
  const view = render(React.createElement(App));
  fireEvent.click(await screen.findByRole('button', { name: 'New entry' }));
  localStorage.setItem(key, JSON.stringify({ ...JSON.parse(localStorage.getItem(key)), diaryDrafts: false }));
  fireEvent.change(screen.getByRole('textbox', { name: 'Your writing' }), { target: { value: 'Not to be kept here' } });
  view.unmount();      // closing the editor would normally keep a draft
  assert.equal(localStorage.getItem(diaryDraftsKey()), null);
  assert.equal(JSON.parse(localStorage.getItem(key)).diaryDrafts, false);
  assert.equal(requests.length, 0);
});

// Edge cases from the hardening review (docs/MY_DIARY.md): a full browser, a copy that can't be made,
// another account's drafts, deleting while autosave waits, and a draft whose entry was deleted.
function refuseStorage(match) {
  const { setItem } = window.Storage.prototype;
  window.Storage.prototype.setItem = function (key, value) {
    if (match(key)) throw new window.DOMException('Full', 'QuotaExceededError');
    return setItem.call(this, key, value);
  };
  return () => { window.Storage.prototype.setItem = setItem; };
}

test('with no room for a copy, unreadable diary data is replaced only when the user chooses to go without one', async () => {
  localStorage.setItem(diaryKey(), '{"broken"');
  window.history.replaceState(null, '', '/my-diary');
  render(React.createElement(App));
  await screen.findByRole('alert', { name: 'Your diary on this device can’t be read' });
  const restore = refuseStorage(key => key.startsWith('saathi_diary_backup:'));
  try {
    fireEvent.click(screen.getByRole('button', { name: 'Start a new journal…' }));
    const confirm = within(screen.getByRole('dialog', { name: 'Start a new journal?' }));
    fireEvent.click(confirm.getByRole('button', { name: 'Keep a copy and start fresh' }));
    assert.match(confirm.getByRole('alert').textContent, /There isn’t room in this browser to keep a copy/);
    assert.equal(localStorage.getItem(diaryKey()), '{"broken"', 'nothing is replaced when the copy fails');
    assert.equal(localStorage.getItem(`saathi_diary_backup:${testAccount.id}`), null);
    fireEvent.click(confirm.getByRole('button', { name: 'Replace without a copy' }));
  } finally {
    restore();
  }
  assert.ok(await screen.findByRole('heading', { name: 'Every story begins with a page' }));
  assert.equal(localStorage.getItem(diaryKey()), '[]');
});

test('when the browser has no room for a draft, the editor says so and keeps the writing open', async () => {
  window.history.replaceState(null, '', '/my-diary');
  render(React.createElement(App));
  fireEvent.click(await screen.findByRole('button', { name: 'New entry' }));
  const editor = within(screen.getByRole('dialog', { name: 'New diary entry' }));
  const restore = refuseStorage(key => key.startsWith('saathi_diary_drafts:'));
  try {
    fireEvent.change(editor.getByRole('textbox', { name: 'Your writing' }), { target: { value: 'Still here' } });
    assert.ok(await editor.findByText('Draft not kept on this device. Your writing is still here.', {}, { timeout: 2000 }));
    assert.equal(localStorage.getItem(diaryDraftsKey()), null);
    assert.equal(editor.getByRole('textbox', { name: 'Your writing' }).value, 'Still here');
    assert.equal(editor.queryByText(/^Saved/), null);
  } finally {
    restore();
  }
});

test('another account’s unsaved drafts never appear, and stay for that account', async () => {
  const other = { id: 'other-diary-account', email: 'other@example.device' };
  localStorage.setItem(diaryDraftsKey(other), JSON.stringify([{ id: 'theirs', entryId: null, location: 'device', base: null,
    savedAt: 5, fields: { title: 'Their draft', body: 'Not yours', day: '2024-03-03', mood: '', tags: [] } }]));
  window.history.replaceState(null, '', '/my-diary');
  const view = render(React.createElement(App));
  await screen.findByRole('button', { name: 'New entry' });
  assert.equal(screen.queryByRole('region', { name: 'Unsaved drafts' }), null);
  assert.equal(screen.queryByText(/Not yours/), null);
  view.unmount();
  currentAccount = other;
  profiles.set(other.id, profile);
  render(React.createElement(App));
  const drafts = within(await screen.findByRole('region', { name: 'Unsaved drafts' }));
  assert.ok(drafts.getByText('Their draft'));
  assert.equal(localStorage.getItem(diaryDraftsKey()), null);
});

test('deleting an entry while autosave is waiting never saves or sends the writing being thrown away', async () => {
  diary.enable(testAccount.id);
  const page = diary.seed(testAccount.id, { client_id: 'c1', title: 'Cloud page', body: 'First words', day: '2024-03-04' });
  diaryPreferences({ diaryCloud: true, diaryAutosave: true });
  localStorage.setItem(diaryKey(), JSON.stringify([{ id: 'd1', title: 'Device page', body: 'Original', day: '2024-03-03', updatedAt: 1 }]));
  window.history.replaceState(null, '', '/my-diary');
  render(React.createElement(App));
  for (const [name, read] of [['Device page', () => JSON.parse(localStorage.getItem(diaryKey()))], ['Cloud page', () => diary.entries]]) {
    fireEvent.click(await screen.findByRole('button', { name }));
    const editor = within(screen.getByRole('dialog', { name: 'Edit entry' }));
    fireEvent.change(editor.getByRole('textbox', { name: 'Your writing' }), { target: { value: 'About to be deleted' } });
    fireEvent.click(editor.getByRole('button', { name: 'Delete' }));
    await pause(120);                      // four autosave pauses
    assert.equal(read().some(entry => entry.body === 'About to be deleted'), false, `${name}: nothing autosaved while deciding`);
    fireEvent.click(editor.getByRole('button', { name: 'Delete entry' }));
    await screen.findByText(/^Entry deleted from/);
    await pause(120);
    assert.equal(read().some(entry => entry.body === 'About to be deleted' || entry.title === name), false, `${name}: not re-created`);
  }
  assert.deepEqual(diary.requests.filter(request => request.method === 'PUT' || request.method === 'POST').map(request => request.path), []);
  assert.equal(page.deleted, true, 'the cloud entry is a marker, with no writing');
  assert.equal(page.body, null);
  assert.equal(localStorage.getItem(diaryDraftsKey()), null);
});

test('a draft whose entry was deleted comes back as a new entry, and an entry deleted while open is saved again only on request', async () => {
  localStorage.setItem(diaryKey(), JSON.stringify([{ id: 'open', title: 'Open here', body: 'Before', day: '2024-03-05', updatedAt: 3 }]));
  localStorage.setItem(diaryDraftsKey(), JSON.stringify([{ id: 'old-draft', entryId: 'gone', location: 'device', base: 7, savedAt: 5,
    fields: { title: 'Deleted since', body: 'Words from the old draft', day: '2024-03-01', mood: '', tags: [] } }]));
  window.history.replaceState(null, '', '/my-diary');
  render(React.createElement(App));
  const drafts = within(await screen.findByRole('region', { name: 'Unsaved drafts' }));
  fireEvent.click(drafts.getByRole('button', { name: 'Continue writing' }));
  let editor = within(screen.getByRole('dialog', { name: 'New diary entry' }));
  assert.equal(editor.getByRole('textbox', { name: 'Your writing' }).value, 'Words from the old draft');
  fireEvent.click(editor.getByRole('button', { name: 'Save entry' }));
  let stored = JSON.parse(localStorage.getItem(diaryKey()));
  assert.equal(stored.some(entry => entry.id === 'gone'), false, 'the deleted entry is never re-created under its ID');
  assert.equal(stored.find(entry => entry.body === 'Words from the old draft').title, 'Deleted since');
  assert.equal(localStorage.getItem(diaryDraftsKey()), null);

  fireEvent.click(screen.getByRole('button', { name: 'Open here' }));
  editor = within(screen.getByRole('dialog', { name: 'Edit entry' }));
  fireEvent.change(editor.getByRole('textbox', { name: 'Your writing' }), { target: { value: 'Written after it was deleted elsewhere' } });
  localStorage.setItem(diaryKey(), JSON.stringify(JSON.parse(localStorage.getItem(diaryKey())).filter(entry => entry.id !== 'open')));
  fireEvent.click(editor.getByRole('button', { name: 'Save entry' }));
  assert.ok(editor.getByRole('button', { name: 'Save as a new entry' }));
  stored = JSON.parse(localStorage.getItem(diaryKey()));
  assert.equal(stored.some(entry => entry.id === 'open' || entry.body === 'Written after it was deleted elsewhere'), false,
    'an update never re-creates a deleted entry');
  assert.equal(editor.getByRole('textbox', { name: 'Your writing' }).value, 'Written after it was deleted elsewhere');
  fireEvent.click(editor.getByRole('button', { name: 'Save as a new entry' }));
  await screen.findByText('Entry saved in this browser.');
  stored = JSON.parse(localStorage.getItem(diaryKey()));
  const again = stored.find(entry => entry.body === 'Written after it was deleted elsewhere');
  assert.ok(again && again.id !== 'open');
  assert.equal(requests.length, 0);
});

test('My Diary settings export, restore a reviewed backup, turn drafts off and clear this device’s journal only after confirming', async () => {
  const key = `saathi_diary:${testAccount.id}`;
  const draftsKey = `saathi_diary_drafts:${testAccount.id}`;
  localStorage.setItem(key, JSON.stringify([{ id: 'here', title: 'Already here', body: 'Same', day: '2024-03-01', updatedAt: 2, createdAt: 1 },
    { id: 'changed', title: 'Changed here', body: 'This device', day: '2024-03-02', updatedAt: 3 }]));
  localStorage.setItem(draftsKey, JSON.stringify([{ id: 'd1', entryId: 'x', location: 'device', base: null, savedAt: 5,
    fields: { title: '', body: 'Draft words', day: '2024-03-03', mood: '', tags: [] } }]));
  let saved;
  const { createObjectURL, revokeObjectURL } = URL;
  Object.assign(URL, { createObjectURL: blob => { saved = blob; return 'blob:diary'; }, revokeObjectURL() {} });
  const click = window.HTMLAnchorElement.prototype.click;
  let link;
  window.HTMLAnchorElement.prototype.click = function () { link = this; };
  try {
    window.history.replaceState(null, '', '/settings?section=diary');
    render(React.createElement(App));
    const writing = within(await screen.findByRole('region', { name: 'Writing' }));
    assert.equal(writing.getByRole('switch', { name: 'Keep unsaved drafts on this device' }).checked, true);
    assert.equal(writing.getByRole('switch', { name: 'Save entries automatically' }).checked, false);
    const device = within(screen.getByRole('region', { name: 'Journal on this device' }));
    assert.ok(device.getByText('2 entries'));
    fireEvent.click(device.getByRole('button', { name: 'JSON backup' }));
    assert.match(link.download, /^joyside-ai-diary-\d{4}-\d{2}-\d{2}\.json$/);
    const backup = JSON.parse(await saved.text());
    assert.deepEqual(backup.entries.map(entry => entry.id), ['changed', 'here']);
    backup.entries = [
      { ...backup.entries[1] },
      { ...backup.entries[0], body: 'The backup’s version' },
      { id: 'new', title: 'From the backup', body: '  Exactly this  ', day: '2023-12-31', mood: 'calm', tags: ['Old tag'], updatedAt: 9, extra: { kept: true } },
    ];
    const file = new window.File([JSON.stringify(backup)], 'backup.json', { type: 'application/json' });
    fireEvent.change(device.getByLabelText('Choose a backup file'), { target: { files: [file] } });
    const review = within(await screen.findByRole('dialog', { name: 'Restore from a backup' }));
    assert.equal(review.getByRole('checkbox', { name: /Already here/ }).disabled, true);
    assert.match(review.getByRole('status').textContent, /^2 entries selected · Dec 31, 2023 to Mar 2, 2024 · \d+ bytes$/);
    fireEvent.click(review.getByRole('button', { name: 'Select none' }));
    assert.equal(review.getByRole('button', { name: 'Add to this browser' }).disabled, true);
    fireEvent.click(review.getByRole('checkbox', { name: /From the backup/ }));
    fireEvent.click(review.getByRole('checkbox', { name: /Changed here/ }));
    fireEvent.click(review.getByRole('button', { name: 'Add to this browser' }));
    assert.ok(screen.getByText('Added 2 entries to this browser. 1 entry was already here.'));
    const stored = JSON.parse(localStorage.getItem(key));
    assert.deepEqual(stored.slice(0, 2).map(entry => entry.body), ['Same', 'This device']);
    assert.equal(stored.length, 4);
    assert.deepEqual(stored.find(entry => entry.id === 'new'), { id: 'new', title: 'From the backup', body: '  Exactly this  ', day: '2023-12-31',
      mood: 'calm', tags: ['Old tag'], updatedAt: 9, createdAt: 9, extra: { kept: true } });
    assert.ok(stored.some(entry => entry.body === 'The backup’s version' && entry.id !== 'changed'));
    fireEvent.click(writing.getByRole('switch', { name: 'Keep unsaved drafts on this device' }));
    const off = within(screen.getByRole('dialog', { name: 'Turn off drafts?' }));
    assert.ok(off.getByText(/removes 1 unsaved draft/));
    fireEvent.click(off.getByRole('button', { name: 'Cancel' }));
    assert.ok(localStorage.getItem(draftsKey));
    fireEvent.click(writing.getByRole('switch', { name: 'Keep unsaved drafts on this device' }));
    fireEvent.click(within(screen.getByRole('dialog', { name: 'Turn off drafts?' })).getByRole('button', { name: 'Turn off and remove drafts' }));
    assert.equal(localStorage.getItem(draftsKey), null);
    assert.equal(writing.getByRole('switch', { name: 'Keep unsaved drafts on this device' }).checked, false);
    fireEvent.click(device.getByRole('button', { name: 'Clear journal' }));
    const clear = within(screen.getByRole('dialog', { name: 'Clear the journal on this device?' }));
    assert.ok(clear.getByText(/permanently removes 4 entries from this browser/));
    fireEvent.click(clear.getByRole('button', { name: 'Cancel' }));
    assert.equal(JSON.parse(localStorage.getItem(key)).length, 4);
    fireEvent.click(device.getByRole('button', { name: 'Clear journal' }));
    fireEvent.click(within(screen.getByRole('dialog', { name: 'Clear the journal on this device?' })).getByRole('button', { name: 'Clear this device’s journal' }));
    assert.equal(localStorage.getItem(key), null);
    assert.ok(screen.getByText('The journal on this device was cleared.'));
    assert.equal(requests.length, 0);
  } finally {
    Object.assign(URL, { createObjectURL, revokeObjectURL });
    window.HTMLAnchorElement.prototype.click = click;
  }
});

// The cloud journal (docs/MY_DIARY.md). The fake server in fakeDiary.js records every request, so these
// tests check exactly what left the browser and when.
const diaryKey = (account = testAccount) => `saathi_diary:${account.id}`;
const diaryDraftsKey = (account = testAccount) => `saathi_diary_drafts:${account.id}`;
const diaryPreferences = (values, account = testAccount) => localStorage.setItem(`saathi_preferences:${account.id}`, JSON.stringify(values));
// A change made by another of the user's devices, straight to the fake server.
const otherDevice = (method, path, body) => diary.handle(`http://localhost:8000${path}`, { method,
  headers: new Headers({ 'X-Saathi-Account': testAccount.id }), body: body && JSON.stringify(body) });

async function withDownloads(work) {
  const files = [];
  const { createObjectURL, revokeObjectURL } = URL;
  const click = window.HTMLAnchorElement.prototype.click;
  let blob;
  Object.assign(URL, { createObjectURL: value => { blob = value; return 'blob:diary'; }, revokeObjectURL() {} });
  window.HTMLAnchorElement.prototype.click = function () { files.push({ name: this.download, blob }); };
  try { await work(files); } finally {
    Object.assign(URL, { createObjectURL, revokeObjectURL });
    window.HTMLAnchorElement.prototype.click = click;
  }
}

test('the cloud journal is off unless chosen: My Diary asks the server nothing, and Settings says when this server doesn’t offer it', async () => {
  localStorage.setItem(diaryKey(), JSON.stringify([{ id: 'here', title: 'Only here', body: 'Stays on this device', day: '2024-03-01', updatedAt: 1 }]));
  window.history.replaceState(null, '', '/my-diary');
  const view = render(React.createElement(App));
  fireEvent.click(await screen.findByRole('button', { name: 'Only here' }));
  fireEvent.change(screen.getByRole('textbox', { name: 'Your writing' }), { target: { value: 'Edited here' } });
  fireEvent.click(screen.getByRole('button', { name: 'Save entry' }));
  fireEvent.click(screen.getByRole('button', { name: 'New entry' }));
  assert.equal(screen.queryByRole('radio', { name: 'Cloud journal' }), null);
  fireEvent.click(screen.getByRole('button', { name: 'Cancel' }));
  fireEvent.change(screen.getByRole('searchbox', { name: 'Search entries' }), { target: { value: 'edited' } });
  assert.equal(screen.queryByRole('combobox', { name: 'Filter by storage' }), null);
  assert.match(screen.getByText(/^Saved in this browser\.$/).textContent, /browser/);
  await pause(30);
  assert.deepEqual(diary.requests, []);
  view.unmount();
  window.history.replaceState(null, '', '/settings?section=diary');
  render(React.createElement(App));
  const cloud = within(await screen.findByRole('region', { name: 'Cloud journal' }));
  await cloud.findByText(/isn’t available on this server/);
  assert.equal(cloud.queryByRole('button', { name: 'Turn on the cloud journal' }), null);
  assert.deepEqual(diary.asked(), ['GET /diary/settings']);
  assert.equal(requests.length, 0);
});

test('turning on the cloud journal needs consent and uploads nothing, and only chosen entries are saved there, once', async () => {
  diary.available = true;
  const rainy = { id: 'rainy', title: 'Rain', body: '  Puddles everywhere \n', day: '2024-03-02', mood: 'calm', tags: ['nature', 'Late night'],
    updatedAt: 5, createdAt: 4, weather: 'rain' };
  localStorage.setItem(diaryKey(), JSON.stringify([
    { id: 'kept', title: 'Just for here', body: 'Not chosen', day: '2024-03-01', updatedAt: 3 },
    rainy,
    { id: 'long', title: 'Very long', body: 'x'.repeat(50_001), day: '2024-03-03', updatedAt: 6 },
  ]));
  window.history.replaceState(null, '', '/settings?section=diary');
  render(React.createElement(App));
  const cloud = within(await screen.findByRole('region', { name: 'Cloud journal' }));
  const turnOn = await cloud.findByRole('button', { name: 'Turn on the cloud journal' });
  assert.equal(turnOn.disabled, true);
  assert.ok(cloud.getByText(/aren’t end-to-end encrypted/));
  fireEvent.click(cloud.getByRole('checkbox', { name: /I understand/ }));
  fireEvent.click(turnOn);
  await cloud.findByText(/Nothing was uploaded/);
  assert.deepEqual(diary.asked(), ['GET /diary/settings', 'PUT /diary/settings']);
  assert.deepEqual(diary.requests[1].body, { enabled: true, consent: true });
  assert.equal(diary.entries.length, 0);
  assert.equal(JSON.parse(localStorage.getItem(`saathi_preferences:${testAccount.id}`)).diaryCloud, true);

  async function choose(...titles) {
    fireEvent.click(cloud.getByRole('button', { name: 'Choose entries…' }));
    const review = within(screen.getByRole('dialog', { name: 'Save entries to the cloud' }));
    for (const title of titles) fireEvent.click(review.getByRole('checkbox', { name: new RegExp(title) }));
    return review;
  }
  let review = await choose();
  assert.equal(review.getByRole('button', { name: 'Save to the cloud' }).disabled, true, 'nothing is chosen until the user chooses');
  assert.equal(review.getByRole('checkbox', { name: /Very long/ }).disabled, true);
  assert.ok(review.getByText(/longer than 50,000 characters/));
  assert.ok(review.getByText(/some details stay on this device/));
  fireEvent.click(review.getByRole('checkbox', { name: /Rain/ }));
  assert.match(review.getByRole('status').textContent, /^1 entry selected · Mar 2, 2024 · \d+ bytes$/);
  fireEvent.click(review.getByRole('button', { name: 'Save to the cloud' }));
  await cloud.findByText('Saved 1 entry to the cloud journal.');
  const upload = diary.requests.find(request => request.path === '/diary/import');
  assert.deepEqual(upload.body, { generation: 1, revive: [], entries: [{ client_id: 'rainy', title: 'Rain', body: '  Puddles everywhere \n',
    day: '2024-03-02', mood: 'calm', tags: ['nature', 'Late night'], created_ms: 4 }] });
  let stored = JSON.parse(localStorage.getItem(diaryKey()));
  assert.equal(stored.length, 3);
  assert.deepEqual({ ...stored[1], uploadedAt: undefined }, { ...rainy, uploadedAt: undefined });
  assert.ok(stored[1].uploadedAt >= rainy.updatedAt);
  assert.equal(stored[0].uploadedAt, undefined);

  review = await choose('Rain');
  assert.ok(review.getByText(/saved to the cloud before/));
  fireEvent.click(review.getByRole('button', { name: 'Save to the cloud' }));
  await cloud.findByText('Nothing new was saved to the cloud journal.');
  assert.ok(cloud.getByText(/1 entry was already there/));
  assert.equal(diary.entries.length, 1);

  await otherDevice('DELETE', `/diary/entries/${diary.entries[0].id}?version=1&generation=1`);
  review = await choose('Rain');
  fireEvent.click(review.getByRole('button', { name: 'Save to the cloud' }));
  await cloud.findByText(/1 entry was deleted from the cloud journal before, so it wasn’t saved again/);
  assert.equal(diary.settingsFor(testAccount.id).entry_count, 0);
  fireEvent.click(cloud.getByRole('button', { name: 'Save it again' }));
  await cloud.findByText('Saved 1 entry to the cloud journal.');
  assert.deepEqual(diary.requests.at(-1).body.revive, ['rainy']);
  assert.equal(diary.settingsFor(testAccount.id).entry_count, 1);
  stored = JSON.parse(localStorage.getItem(diaryKey()));
  assert.equal(stored.length, 3, 'nothing was removed from this device');
  assert.equal(requests.length, 0);
});

test('My Diary shows cloud and device entries together, searches on the device, and keeps both versions when a cloud entry changed elsewhere', async () => {
  diary.enable(testAccount.id);
  const page = diary.seed(testAccount.id, { client_id: 'c1', title: 'Cloud page', body: 'Written on the phone', day: '2024-03-04', tags: ['work'] });
  diaryPreferences({ diaryCloud: true });
  localStorage.setItem(diaryKey(), JSON.stringify([{ id: 'd1', title: 'Device page', body: 'Written on the laptop', day: '2024-03-03', updatedAt: 1 }]));
  window.history.replaceState(null, '', '/my-diary');
  render(React.createElement(App));
  const cloudCard = (await screen.findByRole('button', { name: 'Cloud page' })).closest('article');
  assert.ok(within(cloudCard).getByText('Cloud'));
  assert.ok(within(screen.getByRole('button', { name: 'Device page' }).closest('article')).getByText('On this device'));
  const before = diary.requests.length;
  fireEvent.change(screen.getByRole('searchbox', { name: 'Search entries' }), { target: { value: 'phone' } });
  assert.equal(screen.queryByRole('button', { name: 'Device page' }), null);
  assert.ok(screen.getByRole('button', { name: 'Cloud page' }));
  fireEvent.change(screen.getByRole('combobox', { name: 'Filter by storage' }), { target: { value: 'device' } });
  assert.ok(screen.getByRole('heading', { name: 'No matching entries' }));
  fireEvent.click(screen.getByRole('button', { name: 'Clear filters' }));
  assert.equal(diary.requests.length, before, 'search and filters never ask the server');

  fireEvent.click(screen.getByRole('button', { name: 'New entry' }));
  let editor = within(screen.getByRole('dialog', { name: 'New diary entry' }));
  assert.equal(editor.getByRole('radio', { name: 'This device' }).checked, true);
  fireEvent.click(editor.getByRole('radio', { name: 'Cloud journal' }));
  fireEvent.change(editor.getByRole('textbox', { name: 'Your writing' }), { target: { value: 'Straight to the cloud' } });
  assert.ok(editor.getByText('21 of 50,000 characters'));
  fireEvent.click(editor.getByRole('button', { name: 'Save entry' }));
  await screen.findByText('Entry saved in the cloud journal.');
  const created = diary.requests.find(request => request.method === 'POST' && request.path === '/diary/entries');
  assert.deepEqual(Object.keys(created.body).sort(), ['body', 'client_id', 'created_ms', 'day', 'generation', 'mood', 'tags', 'title']);
  assert.equal(created.body.body, 'Straight to the cloud');
  assert.equal(JSON.parse(localStorage.getItem(diaryKey())).length, 1, 'a cloud entry isn’t also written to this device');
  assert.equal(localStorage.getItem(diaryDraftsKey()), null);

  fireEvent.click(screen.getByRole('button', { name: 'Cloud page' }));
  editor = within(screen.getByRole('dialog', { name: 'Edit entry' }));
  fireEvent.change(editor.getByRole('textbox', { name: 'Your writing' }), { target: { value: 'Edited on the laptop' } });
  await otherDevice('PUT', `/diary/entries/${page.id}`, { version: 1, generation: 1, body: 'Edited on the phone' });
  fireEvent.click(editor.getByRole('button', { name: 'Save entry' }));
  const conflict = within(await editor.findByRole('alert', { name: 'Two versions of this entry' }));
  assert.ok(conflict.getByText('Edited on the phone'));
  assert.ok(conflict.getByText(/changed on another device/));
  assert.equal(page.body, 'Edited on the phone');
  assert.equal(JSON.parse(localStorage.getItem(diaryDraftsKey()))[0].state, 'conflict');
  fireEvent.click(conflict.getByRole('button', { name: 'Use my version' }));
  fireEvent.click(conflict.getByRole('button', { name: 'Replace it with mine' }));
  await screen.findByText('Entry saved in the cloud journal.');
  assert.deepEqual([page.body, page.version, page.tags], ['Edited on the laptop', 3, ['work']]);
  assert.equal(diary.requests.filter(request => request.method === 'PUT').at(-1).body.version, 2);
  assert.equal(localStorage.getItem(diaryDraftsKey()), null);
  assert.equal(requests.length, 0);
});

test('another tab’s notice or coming back to the tab refreshes the cloud journal, and notices only say that something changed', async () => {
  diary.enable(testAccount.id);
  diaryPreferences({ diaryCloud: true });
  const sameAccount = new BroadcastChannel(`saathi-diary:${testAccount.id}`);
  const otherAccount = new BroadcastChannel('saathi-diary:supabase:someone-else');
  const heard = [];
  sameAccount.onmessage = event => heard.push(event.data);
  try {
    window.history.replaceState(null, '', '/my-diary');
    render(React.createElement(App));
    await waitFor(() => assert.ok(diary.asked().includes('GET /diary/entries')));
    diary.seed(testAccount.id, { client_id: 'late', title: 'From the other tab', body: 'Saved elsewhere', day: '2024-03-05' });
    const before = diary.requests.length;
    otherAccount.postMessage({ type: 'changed' });
    await pause(60);
    assert.equal(diary.requests.length, before, 'another account’s notice asks for nothing');
    assert.equal(screen.queryByRole('button', { name: 'From the other tab' }), null);
    sameAccount.postMessage({ type: 'changed' });
    fireEvent.click(await screen.findByRole('button', { name: 'From the other tab' }));
    fireEvent.change(screen.getByRole('textbox', { name: 'Your writing' }), { target: { value: 'Answered here' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save entry' }));
    await screen.findByText('Entry saved in the cloud journal.');
    await waitFor(() => assert.deepEqual(heard, [{ type: 'changed' }]));
    diary.seed(testAccount.id, { client_id: 'focus', title: 'Back in view', body: 'Seen on return', day: '2024-03-06' });
    window.dispatchEvent(new window.Event('focus'));
    await screen.findByRole('button', { name: 'Back in view' });
  } finally {
    sameAccount.close();
    otherAccount.close();
  }
});

test('turning the cloud journal off elsewhere stops cloud saves and autosave at once, and deleting it all leaves this device’s entries', async () => {
  diary.enable(testAccount.id);
  const page = diary.seed(testAccount.id, { client_id: 'c1', title: 'Cloud page', body: 'First words', day: '2024-03-04' });
  diaryPreferences({ diaryCloud: true, diaryAutosave: true });
  localStorage.setItem(diaryKey(), JSON.stringify([{ id: 'd1', title: 'Device page', body: 'Stays here', day: '2024-03-03', updatedAt: 1 }]));
  window.history.replaceState(null, '', '/my-diary');
  const view = render(React.createElement(App));
  fireEvent.click(await screen.findByRole('button', { name: 'Cloud page' }));
  const editor = within(screen.getByRole('dialog', { name: 'Edit entry' }));
  const body = editor.getByRole('textbox', { name: 'Your writing' });
  fireEvent.change(body, { target: { value: 'Saved by itself' } });
  await editor.findByText('Saved to the cloud');
  assert.equal(page.body, 'Saved by itself');
  assert.deepEqual(diary.requests.filter(request => request.method === 'PUT').map(request => Object.keys(request.body).sort()),
    [['body', 'generation', 'version']], 'autosave sends only what changed');

  await otherDevice('PUT', '/diary/settings', { enabled: false });
  window.dispatchEvent(new window.Event('focus'));
  await screen.findByText(/The cloud journal is off\./);
  const sent = diary.requests.length;
  fireEvent.change(body, { target: { value: 'Not sent anywhere' } });
  await pause(120);
  assert.equal(diary.requests.length, sent, 'no autosave once the cloud journal is off');
  fireEvent.click(editor.getByRole('button', { name: 'Save entry' }));
  assert.match((await editor.findByRole('alert')).textContent, /cloud journal is off/);
  assert.equal(diary.requests.length, sent);
  assert.equal(page.body, 'Saved by itself');
  assert.equal(JSON.parse(localStorage.getItem(diaryDraftsKey()))[0].fields.body, 'Not sent anywhere');
  fireEvent.click(editor.getByRole('button', { name: 'Save on this device instead' }));
  await screen.findByText('Entry saved in this browser.');
  assert.deepEqual(JSON.parse(localStorage.getItem(diaryKey())).map(entry => entry.body), ['Stays here', 'Not sent anywhere']);
  assert.equal(localStorage.getItem(diaryDraftsKey()), null);
  assert.equal(diary.requests.length, sent);

  view.unmount();
  window.history.replaceState(null, '', '/settings?section=diary');
  render(React.createElement(App));
  const cloud = within(await screen.findByRole('region', { name: 'Cloud journal' }));
  await cloud.findByText(/The entries already there can still be downloaded or deleted/);
  fireEvent.click(cloud.getByRole('button', { name: 'Delete all' }));
  fireEvent.click(within(screen.getByRole('dialog', { name: 'Delete all cloud entries?' })).getByRole('button', { name: 'Cancel' }));
  assert.equal(diary.settingsFor(testAccount.id).entry_count, 1);
  fireEvent.click(cloud.getByRole('button', { name: 'Delete all' }));
  fireEvent.click(within(screen.getByRole('dialog', { name: 'Delete all cloud entries?' })).getByRole('button', { name: 'Delete cloud entries' }));
  await cloud.findByText('Deleted 1 cloud entry. Entries on this device weren’t changed.');
  assert.equal(diary.entries.length, 0);
  assert.deepEqual(diary.requests.at(-2), { method: 'DELETE', path: '/diary/entries', query: { generation: '2' }, body: null, account: testAccount.id });
  assert.deepEqual(JSON.parse(localStorage.getItem(diaryKey())).map(entry => entry.body), ['Stays here', 'Not sent anywhere']);
});

test('an edit waiting here when another device deletes every cloud entry is kept, and goes back only as a new entry on request', async () => {
  diary.enable(testAccount.id);
  diary.seed(testAccount.id, { client_id: 'c1', title: 'Cloud page', body: 'First words', day: '2024-03-04' });
  diaryPreferences({ diaryCloud: true });
  window.history.replaceState(null, '', '/my-diary');
  render(React.createElement(App));
  fireEvent.click(await screen.findByRole('button', { name: 'Cloud page' }));
  const editor = within(screen.getByRole('dialog', { name: 'Edit entry' }));
  fireEvent.change(editor.getByRole('textbox', { name: 'Your writing' }), { target: { value: 'Changed on the laptop' } });

  await otherDevice('DELETE', '/diary/entries?generation=1');
  const before = diary.requests.length;
  fireEvent.click(editor.getByRole('button', { name: 'Save entry' }));
  assert.match((await editor.findByRole('alert')).textContent, /no longer in the cloud journal/);
  const sent = diary.requests.slice(before).filter(request => request.method !== 'GET');
  assert.deepEqual(sent.map(request => [request.method, request.body.generation]), [['PUT', 1]], 'an update never becomes a create');
  assert.equal(diary.entries.filter(entry => !entry.deleted).length, 0);
  assert.equal(editor.getByRole('textbox', { name: 'Your writing' }).value, 'Changed on the laptop');
  assert.equal(JSON.parse(localStorage.getItem(diaryDraftsKey()))[0].fields.body, 'Changed on the laptop');

  assert.equal(diary.settingsFor(testAccount.id).generation, 2);

  fireEvent.click(editor.getByRole('button', { name: 'Save as a new entry' }));
  await waitFor(() => assert.equal(diary.entries.filter(entry => !entry.deleted).length, 1));
  const [post, ...more] = diary.requests.slice(before).filter(request => request.method === 'POST');
  assert.equal(more.length, 0);
  assert.equal(post.body.generation, 2, 'the device caught up with the delete before the user chose to save again');
  assert.notEqual(post.body.client_id, 'c1', 'saved again under a new ID, never as the deleted entry');
  assert.equal(post.body.body, 'Changed on the laptop');
});

test('cloud entries can be copied to this device, and turning the cloud journal off asks first and leaves them to download', async () => {
  diary.enable(testAccount.id);
  diary.seed(testAccount.id, { client_id: 'c1', title: 'From the phone', body: '  Exact  ', day: '2024-03-04', mood: 'calm', tags: ['nature'], created_ms: 7 });
  diaryPreferences({ diaryCloud: true });
  await withDownloads(async files => {
    window.history.replaceState(null, '', '/settings?section=diary');
    render(React.createElement(App));
    let cloud = within(await screen.findByRole('region', { name: 'Cloud journal' }));
    fireEvent.click(await cloud.findByRole('button', { name: 'Copy to this device' }));
    await cloud.findByText('Copied 1 entry to this device.');
    const [copy] = JSON.parse(localStorage.getItem(diaryKey()));
    assert.deepEqual([copy.id, copy.title, copy.body, copy.mood, copy.tags, copy.createdAt], ['c1', 'From the phone', '  Exact  ', 'calm', ['nature'], 7]);
    assert.ok(copy.uploadedAt >= copy.updatedAt);
    fireEvent.click(cloud.getByRole('button', { name: 'Copy to this device' }));
    await cloud.findByText('Every cloud entry is already on this device.');

    visit('My Diary');
    const note = await screen.findByText('A copy is also kept on this device');
    assert.ok(within(note.closest('article')).getByText('Cloud'));
    assert.equal(screen.getAllByRole('button', { name: 'From the phone' }).length, 1, 'an unchanged copy is shown once');
    fireEvent.click(screen.getByRole('button', { name: 'Storage, export and privacy' }));
    cloud = within(await screen.findByRole('region', { name: 'Cloud journal' }));
    fireEvent.click(await cloud.findByRole('button', { name: 'Turn off' }));
    fireEvent.click(within(screen.getByRole('dialog', { name: 'Turn off the cloud journal?' })).getByRole('button', { name: 'Cancel' }));
    assert.equal(diary.settingsFor(testAccount.id).enabled, true);
    fireEvent.click(cloud.getByRole('button', { name: 'Turn off' }));
    fireEvent.click(within(screen.getByRole('dialog', { name: 'Turn off the cloud journal?' })).getByRole('button', { name: 'Turn off' }));
    await cloud.findByText(/The cloud journal is off\. Nothing more is saved there/);
    assert.deepEqual([diary.settingsFor(testAccount.id).enabled, diary.settingsFor(testAccount.id).generation], [false, 2]);
    fireEvent.click(cloud.getByRole('button', { name: 'Download' }));
    await cloud.findByText('Your download has started.');
    assert.match(files[0].name, /^joyside-ai-cloud-diary-\d{4}-\d{2}-\d{2}\.json$/);
    assert.equal(JSON.parse(await files[0].blob.text()).entries[0].body, '  Exact  ');
  });
});

test('a cloud save that can’t reach the server keeps the writing as a draft, and a late answer never reaches the next account', async () => {
  diary.enable(testAccount.id);
  const page = diary.seed(testAccount.id, { client_id: 'c1', title: 'Cloud page', body: 'First words', day: '2024-03-04' });
  diaryPreferences({ diaryCloud: true });
  window.history.replaceState(null, '', '/my-diary');
  let view = render(React.createElement(App));
  fireEvent.click(await screen.findByRole('button', { name: 'Cloud page' }));
  const editor = within(screen.getByRole('dialog', { name: 'Edit entry' }));
  fireEvent.change(editor.getByRole('textbox', { name: 'Your writing' }), { target: { value: 'Written on a train' } });
  diary.failNext('network');
  fireEvent.click(editor.getByRole('button', { name: 'Save entry' }));
  await editor.findByText('Offline: kept on this device as a draft');
  const [draft] = JSON.parse(localStorage.getItem(diaryDraftsKey()));
  assert.deepEqual([draft.location, draft.entryId, draft.state, draft.base, draft.fields.body], ['cloud', page.id, 'failed', 1, 'Written on a train']);

  let release;
  diary.hold = { when: request => request.method === 'PUT', until: new Promise(resolve => { release = resolve; }) };
  fireEvent.click(editor.getByRole('button', { name: 'Retry' }));
  await waitFor(() => assert.equal(diary.requests.at(-1).method, 'PUT'));
  view.unmount();
  const other = { id: 'supabase:diary-other', email: 'other@example.invalid' };
  currentAccount = other;
  profiles.set(other.id, profile);
  diary.enable(other.id);
  diaryPreferences({ diaryCloud: true }, other);
  view = render(React.createElement(App));
  await screen.findByRole('heading', { name: 'Every story begins with a page' });
  await waitFor(() => assert.ok(diary.requests.some(request => request.account === other.id && request.path === '/diary/entries')));
  release();
  await pause(40);
  assert.equal(page.body, 'Written on a train', 'the first account’s save went to the first account');
  assert.equal(screen.queryByText(/Written on a train|Cloud page/), null);
  assert.equal(screen.queryByRole('region', { name: 'Unsaved drafts' }), null);
  assert.equal(localStorage.getItem(diaryDraftsKey(other)), null);
  assert.equal(localStorage.getItem(diaryKey(other)), null);
  assert.ok(diary.requests.filter(request => request.account === other.id).every(request => request.method === 'GET'));
  assert.ok(localStorage.getItem(diaryDraftsKey()), 'the first account’s writing stays with the first account');
});

const insightsKey = (account = testAccount) => `saathi_moods:${account.id}`;
const insightsStored = () => JSON.parse(localStorage.getItem(insightsKey()) ?? 'null');
const minutesAgo = minutes => new Date(Date.now() - minutes * 60_000).toISOString();

test('Mood Insights saves a detailed check-in on this device only once it is stored, and edits and deletes it without moving it', async () => {
  localStorage.setItem(`saathi_daily_mood:${testAccount.id}`, JSON.stringify({ day: '2026-06-28', mood: 'good' }));
  profiles.set(testAccount.id, { ...profile, age: 16 });
  window.history.replaceState(null, '', '/mood-insights');
  render(React.createElement(App));
  assert.ok(await screen.findByText('Saved on this device only.'));
  assert.equal(screen.queryByText(/Sample/), null, 'there is never sample data');
  const picker = () => within(screen.getByRole('group', { name: 'Choose a mood' }));
  assert.deepEqual(picker().getAllByRole('radio').map(option => option.value),
    ['low', 'tense', 'okay', 'good', 'great', 'happy', 'calm', 'sad', 'anxious', 'frustrated']);
  assert.ok(picker().getAllByRole('radio').every(option => !option.checked));
  const history = within(screen.getByRole('region', { name: 'Mood history' }));
  assert.ok(history.getByRole('button', { name: /^Good/ }), 'Home’s old check-in came into the history');

  fireEvent.click(picker().getByRole('radio', { name: 'Anxious' }));
  const ideas = within(screen.getByRole('region', { name: 'Something you might try' }));
  assert.equal(ideas.getByRole('link', { name: 'Guided breathing' }).getAttribute('href'), '/relax-together?activity=breathing');
  assert.ok(ideas.getByRole('link', { name: 'Guided relaxation' }));
  fireEvent.click(screen.getByRole('button', { name: /Add more/ }));
  fireEvent.click(screen.getByRole('radio', { name: '4 of 5, Strong' }));
  const note = screen.getByRole('textbox', { name: /A note/ });
  fireEvent.change(note, { target: { value: '😀'.repeat(601) } });
  assert.ok(screen.getByText('601 of 600 characters. Shorten the note to save it.'));
  assert.equal(screen.getByRole('button', { name: 'Save check-in' }).disabled, true, 'a long note is refused, never cut');
  fireEvent.change(note, { target: { value: '  A note I chose to keep.\n' } });

  const restore = refuseStorage(key => key.startsWith('saathi_moods:'));
  try {
    fireEvent.click(screen.getByRole('button', { name: 'Save check-in' }));
    assert.ok(await screen.findByText('Not saved. Your browser isn’t letting JoySide AI keep moods right now.'));
    assert.equal(picker().getByRole('radio', { name: 'Anxious' }).checked, true, 'nothing typed is lost');
  } finally { restore(); }
  fireEvent.click(screen.getByRole('button', { name: 'Save check-in' }));
  assert.match((await screen.findByText(/^Saved on this device at /)).textContent, /^Saved on this device at \d/);
  const saved = insightsStored().checkins.find(item => item.source === 'mood-insights');
  assert.deepEqual([saved.mood, saved.intensity, saved.note, saved.version, saved.day], ['anxious', 4, '  A note I chose to keep.\n', 1, localDay(new Date())]);
  assert.ok(saved.recordedAt && saved.createdAt);
  assert.ok(picker().getAllByRole('radio').every(option => !option.checked), 'the card is ready for the next check-in');
  assert.equal(history.queryByText(/A note I chose/), null, 'notes aren’t shown in the history');

  fireEvent.click(history.getByRole('button', { name: /^Anxious/ }));
  let dialog = within(screen.getByRole('dialog', { name: /^Anxious, / }));
  assert.equal(dialog.getByText(/A note I chose to keep\./).textContent, '  A note I chose to keep.\n');
  assert.ok(dialog.getByText('4 of 5, Strong'));
  fireEvent.click(dialog.getByRole('button', { name: 'Edit' }));
  fireEvent.click(dialog.getByRole('button', { name: 'Clear intensity' }));
  fireEvent.click(dialog.getByRole('radio', { name: 'Sad' }));
  fireEvent.click(dialog.getByRole('button', { name: 'Save changes' }));
  dialog = within(await screen.findByRole('dialog', { name: /^Sad, / }));
  assert.ok(dialog.getByText('Changes saved.'));
  assert.ok(dialog.getByText('Not given'));
  const edited = insightsStored().checkins.find(item => item.id === saved.id);
  assert.deepEqual([edited.mood, edited.intensity, edited.note, edited.version, edited.recordedAt, edited.day],
    ['sad', null, saved.note, 2, saved.recordedAt, saved.day], 'an edit never moves a check-in');
  assert.ok(edited.updatedAt > saved.updatedAt || edited.updatedAt === saved.updatedAt + 1);
  fireEvent.click(dialog.getByRole('button', { name: 'Delete' }));
  assert.match(dialog.getByText(/permanently deletes the check-in from this device/).textContent, /can’t be undone/);
  fireEvent.click(dialog.getByRole('button', { name: 'Delete check-in' }));
  await waitFor(() => assert.equal(screen.queryByRole('dialog'), null));
  assert.equal(insightsStored().checkins.some(item => item.id === saved.id), false);
  assert.ok(insightsStored().removed.some(marker => marker.id === saved.id));

  fireEvent.click(screen.getByRole('button', { name: 'Talk with a companion' }));
  const companions = within(screen.getByRole('dialog', { name: 'Talk with a companion' }));
  assert.equal(companions.queryByRole('button', { name: /Kiara|Aditya/ }), null, 'Partners are offered to adults only');
  fireEvent.click(await companions.findByRole('button', { name: 'Open Aarav chat' }));
  assert.equal(window.location.pathname, '/chats');
  assert.equal((await screen.findByRole('textbox', { name: 'Your message' })).value, '');
  assert.equal(requests.length, 0, 'nothing reached a companion');
  assert.deepEqual(moodCloud.requests, [], 'the cloud is never asked unless chosen');
});

test('Mood Insights counts check-ins and days separately, shows each day’s latest check-in, and filters the history', async () => {
  const today = localDay(new Date());
  localStorage.setItem(insightsKey(), JSON.stringify({ format: 'saathi-moods', version: 1, storeId: 's', removed: [], checkins: [
    { id: 'a', mood: 'low', day: today, intensity: 2, note: '', recordedAt: minutesAgo(180), timeZone: null, source: 'mood-insights', createdAt: 1, updatedAt: 1, version: 1 },
    { id: 'b', mood: 'calm', day: today, intensity: null, note: 'quiet', recordedAt: minutesAgo(120), timeZone: null, source: 'mood-insights', createdAt: 2, updatedAt: 2, version: 1 },
    { id: 'c', mood: 'calm', day: today, intensity: 3, note: '', recordedAt: minutesAgo(60), timeZone: null, source: 'mood-insights', createdAt: 3, updatedAt: 3, version: 1 },
    { id: 'd', mood: 'tense', day: today, intensity: 4, note: '', recordedAt: minutesAgo(30), timeZone: null, source: 'home', createdAt: 4, updatedAt: 4, version: 1 },
  ] }));
  window.history.replaceState(null, '', '/mood-insights');
  render(React.createElement(App));
  const spread = within(await screen.findByRole('region', { name: 'How often each mood came up' }));
  fireEvent.change(spread.getByRole('combobox', { name: 'Range' }), { target: { value: 'week' } });
  assert.match(screen.getByRole('region', { name: 'How often each mood came up' }).querySelector('.mood-range-line').textContent, / to .+ · 4 check-ins on 1 day$/);
  assert.deepEqual([...spread.getAllByRole('listitem')].slice(0, 3).map(item => item.querySelector('.mood-bar-text span').textContent),
    ['1 of 4 · 25%', '1 of 4 · 25%', '2 of 4 · 50%']);
  assert.deepEqual([...spread.getAllByRole('listitem')].slice(0, 3).map(item => item.querySelector('strong').textContent), ['Low', 'Tense', 'Calm']);
  assert.ok(spread.getByText('You recorded 4 check-ins on 1 day this week.'));
  assert.ok(spread.getByText('Calm came up most often this week: 2 of 4 check-ins.'));
  assert.equal(spread.queryByText(/on average/), null, 'no average from fewer than 3 values');
  assert.ok(spread.getByText('Intensity given 1 time, not given 1'));

  const timeline = within(screen.getByRole('region', { name: 'Your check-ins' }));
  const day = timeline.getByRole('button', { name: new RegExp(`4 check-ins, Low, then Calm, then Calm, then Tense$`) });
  assert.ok(within(day).getByText('+1'), 'three faces, then the rest as a number');
  assert.equal(day.getAttribute('data-mood'), 'tense');
  const calendar = screen.getByRole('region', { name: 'Mood calendar' });
  const cell = calendar.querySelector(`[data-day="${today}"]`);
  assert.match(cell.getAttribute('aria-label'), /Tense, the latest of 4 check-ins$/);
  assert.equal(cell.getAttribute('data-count'), '4');
  fireEvent.click(cell);
  const history = within(screen.getByRole('region', { name: 'Mood history' }));
  assert.deepEqual([history.getByLabelText('From').value, history.getByLabelText('To').value], [today, today]);
  assert.equal(history.getAllByRole('listitem').length, 4);
  fireEvent.change(history.getByRole('combobox', { name: 'Mood' }), { target: { value: 'calm' } });
  assert.deepEqual(history.getAllByRole('listitem').map(item => item.querySelector('small').textContent), ['Moderate', 'Not given · Note'], 'newest first');
  fireEvent.change(history.getByLabelText('To'), { target: { value: '2000-01-01' } });
  assert.ok(history.getByText('Choose an end date on or after the start date.'));
  fireEvent.click(history.getByRole('button', { name: 'Clear filters' }));
  assert.equal(history.getAllByRole('listitem').length, 4);
  assert.equal(requests.length, 0);
});

test('with the cloud shown, Mood Insights counts a check-in and its device copy once, loads a cloud note only when opened, and saves new check-ins there', async () => {
  moodCloud.enable(testAccount.id);
  const today = localDay(new Date());
  const phone = moodCloud.seed(testAccount.id, { client_id: 'phone-1', mood: 'happy', day: today, note: 'From the phone', recorded_at: minutesAgo(90), created_ms: 1_766_000_000_000 });
  localStorage.setItem(insightsKey(), JSON.stringify({ format: 'saathi-moods', version: 1, storeId: 's', removed: [], checkins: [
    { id: 'phone-1', mood: 'happy', day: today, intensity: null, note: 'From the phone', recordedAt: phone.recorded_at, timeZone: null, source: 'mood-insights',
      createdAt: 1_766_000_000_000, updatedAt: Date.parse(phone.updated_at), version: 1, uploadedAt: Date.parse(phone.updated_at) + 1 },
    { id: 'here', mood: 'sad', day: today, intensity: 2, note: '', recordedAt: minutesAgo(60), timeZone: null, source: 'mood-insights', createdAt: 5, updatedAt: 5, version: 1 },
  ] }));
  moodPreferences({ moodCloud: true, moodNewCheckins: 'cloud' });
  window.history.replaceState(null, '', '/mood-insights');
  render(React.createElement(App));
  await screen.findByText('New check-ins are saved in your cloud mood history. Check-ins on this device are shown too.');
  const spread = within(screen.getByRole('region', { name: 'How often each mood came up' }));
  fireEvent.change(spread.getByRole('combobox', { name: 'Range' }), { target: { value: 'week' } });
  assert.ok(spread.getByText('You recorded 2 check-ins on 1 day this week.'), 'the device copy isn’t counted again');
  assert.ok(moodCloud.requests.filter(request => request.path === '/moods/checkins').every(request => request.method === 'GET'));

  const history = within(screen.getByRole('region', { name: 'Mood history' }));
  assert.ok(history.getByRole('button', { name: /Cloud and this device/ }));
  fireEvent.click(history.getByRole('button', { name: /^Happy/ }));
  const dialog = within(screen.getByRole('dialog', { name: /^Happy, / }));
  assert.ok(await dialog.findByText('From the phone'));
  assert.equal(moodCloud.asked().at(-1), `GET /moods/checkins/${phone.id}`, 'a note is fetched only when its check-in is opened');
  fireEvent.click(dialog.getByRole('button', { name: 'Edit' }));
  fireEvent.change(dialog.getByRole('textbox', { name: /A note/ }), { target: { value: 'Changed on this laptop' } });
  fireEvent.click(dialog.getByRole('button', { name: 'Save changes' }));
  await within(screen.getByRole('dialog', { name: /^Happy, / })).findByText('Changes saved.');
  assert.deepEqual(moodCloud.requests.at(-1).body, { version: 1, generation: 1, note: 'Changed on this laptop' });
  const copy = insightsStored().checkins.find(item => item.id === 'phone-1');
  assert.equal(copy.note, 'Changed on this laptop', 'the copy here changes with it');
  assert.ok(copy.uploadedAt >= copy.updatedAt);
  fireEvent.click(within(screen.getByRole('dialog', { name: /^Happy, / })).getByRole('button', { name: 'Close dialog' }));

  const picker = within(screen.getByRole('group', { name: 'Choose a mood' }));
  fireEvent.click(picker.getByRole('radio', { name: 'Calm' }));
  moodCloud.failNext('network');
  fireEvent.click(screen.getByRole('button', { name: 'Save check-in' }));
  assert.ok(await screen.findByText(/^Not saved\. You’re offline/));
  const first = moodCloud.requests.at(-1).body;
  fireEvent.click(screen.getByRole('button', { name: 'Save check-in' }));
  await screen.findByText(/^Saved in your cloud mood history at /);
  const second = moodCloud.requests.at(-1).body;
  assert.deepEqual([second.client_id, second.recorded_at, second.source, second.mood], [first.client_id, first.recorded_at, 'mood-insights', 'calm'], 'a retry sends the same check-in');
  assert.equal(insightsStored().checkins.length, 2, 'a cloud check-in isn’t also kept on the device');
  assert.equal(requests.length, 0);
});

test('a check-in changed on another device or in another tab while it is being edited shows the latest version, not the lost edit', async () => {
  moodCloud.enable(testAccount.id);
  const today = localDay(new Date());
  const phone = moodCloud.seed(testAccount.id, { client_id: 'phone-1', mood: 'tense', intensity: 3, day: today, note: 'Before', recorded_at: minutesAgo(90) });
  localStorage.setItem(insightsKey(), JSON.stringify({ format: 'saathi-moods', version: 1, storeId: 'edited-elsewhere', removed: [], checkins: [
    { id: 'here', mood: 'sad', day: today, intensity: 2, note: 'Mine', recordedAt: minutesAgo(60), timeZone: null, source: 'mood-insights', createdAt: 5, updatedAt: 5, version: 1 },
  ] }));
  moodPreferences({ moodCloud: true });
  window.history.replaceState(null, '', '/mood-insights');
  render(React.createElement(App));
  const history = within(await screen.findByRole('region', { name: 'Mood history' }));

  fireEvent.click(await history.findByRole('button', { name: /^Tense/ }));
  let dialog = within(screen.getByRole('dialog', { name: /^Tense, / }));
  await dialog.findByText('Before');
  fireEvent.click(dialog.getByRole('button', { name: 'Edit' }));
  fireEvent.click(dialog.getByRole('radio', { name: '5 of 5, Very strong' }));
  Object.assign(phone, { intensity: 1, note: 'Changed on the phone', version: 2, updated_at: new Date().toISOString() });   // the phone saved first
  fireEvent.click(dialog.getByRole('button', { name: 'Save changes' }));
  assert.ok(await dialog.findByText('This check-in changed on another device, so nothing was changed. The latest version is shown now.'));
  assert.ok(await dialog.findByText('Changed on the phone'), 'the note is read again');
  assert.ok(await dialog.findByText('1 of 5, Very mild'));
  assert.equal(Boolean(dialog.queryByRole('button', { name: 'Save changes' })), false, 'the lost edit isn’t left on screen');
  assert.deepEqual([phone.intensity, phone.version], [1, 2], 'nothing was overwritten');
  fireEvent.click(dialog.getByRole('button', { name: 'Close dialog' }));

  fireEvent.click(history.getByRole('button', { name: /^Sad/ }));
  dialog = within(screen.getByRole('dialog', { name: /^Sad, / }));
  fireEvent.click(dialog.getByRole('button', { name: 'Edit' }));
  fireEvent.click(dialog.getByRole('radio', { name: '5 of 5, Very strong' }));
  const stored = insightsStored();   // another tab saved its own edit a moment earlier
  Object.assign(stored.checkins.find(item => item.id === 'here'), { intensity: 1, note: 'From the other tab', version: 2, updatedAt: 6 });
  localStorage.setItem(insightsKey(), JSON.stringify(stored));
  fireEvent.click(dialog.getByRole('button', { name: 'Save changes' }));
  assert.ok(await dialog.findByText('This check-in changed in another tab, so nothing was changed. The latest version is shown now.'));
  assert.ok(await dialog.findByText('From the other tab'));
  assert.ok(dialog.getByText('1 of 5, Very mild'));
  assert.equal(Boolean(dialog.queryByRole('button', { name: 'Save changes' })), false);
  assert.deepEqual(insightsStored().checkins.map(item => [item.id, item.intensity, item.version]), [['here', 1, 2]]);
  assert.equal(requests.length, 0);
});

const relaxAsked = () => relax.requests.map(request => `${request.method} ${request.path}`);
const relaxActions = () => relax.requests.filter(request => request.path.endsWith('/actions')).map(request => request.body);
const pause = ms => new Promise(resolve => setTimeout(resolve, ms));

async function openRelax() {
  window.history.replaceState(null, '', '/relax-together');
  const view = render(React.createElement(App));
  const library = within(await screen.findByRole('region', { name: 'Choose an activity' }));
  await waitFor(() => assert.equal(library.getByRole('button', { name: 'Start Guided breathing' }).disabled, false));
  await waitFor(() => assert.ok(relax.requests.some(request => request.path === '/relax/sessions/current')));
  return { ...view, library };
}

const relaxLibrary = async () => within(await screen.findByRole('region', { name: 'Choose an activity' }));

async function resumeRelax(name) {
  fireEvent.click(await screen.findByRole('button', { name: 'Resume' }));
  return within(await screen.findByRole('region', { name }));
}

test('a link from Mood Insights opens a Relax Together activity’s setup and nothing more, and other activities are ignored', async () => {
  relaxAudio.length = 0;
  window.history.replaceState(null, '', '/relax-together?activity=ambient');
  const view = render(React.createElement(App));
  const dialog = within(await screen.findByRole('dialog', { name: 'Set up Ambient sounds' }));
  assert.equal(window.location.search, '', 'the link is used once');
  await pause(30);
  assert.deepEqual(relaxAsked().sort(), ['GET /relax/catalog', 'GET /relax/sessions/current'], 'nothing starts');
  assert.deepEqual(relaxAudio, [], 'nothing plays');
  fireEvent.click(dialog.getByRole('button', { name: 'Cancel' }));
  view.unmount();
  for (const activity of ['story', '%3Cscript%3E', 'BREATHING']) {
    window.history.replaceState(null, '', `/relax-together?activity=${activity}`);
    const again = render(React.createElement(App));
    await relaxLibrary();
    await waitFor(() => assert.equal(window.location.search, ''));
    await pause(10);
    assert.equal(screen.queryByRole('dialog'), null, activity);
    again.unmount();
  }
  assert.equal(relax.requests.some(request => request.method !== 'GET'), false);
});

test('a check-in opens a new My Diary entry with only what was ticked, kept in memory, and nothing is saved until Save', async () => {
  const today = localDay(new Date());
  localStorage.setItem(insightsKey(), JSON.stringify({ format: 'saathi-moods', version: 1, storeId: 'mood-to-diary', removed: [], checkins: [
    { id: 'g', mood: 'good', day: today, intensity: 4, note: 'Chai on the balcony after the rain.', recordedAt: minutesAgo(30), timeZone: null,
      source: 'mood-insights', createdAt: 1, updatedAt: 1, version: 1 },
    { id: 'c', mood: 'calm', day: today, intensity: null, note: '', recordedAt: minutesAgo(90), timeZone: null, source: 'mood-insights', createdAt: 2, updatedAt: 2, version: 1 },
  ] }));
  localStorage.setItem(`saathi_diary:${testAccount.id}`, JSON.stringify([{ id: 'old', title: 'Earlier', body: 'An older entry.', day: '2024-02-28', updatedAt: 1 }]));
  localStorage.setItem(`saathi_preferences:${testAccount.id}`, JSON.stringify({ diaryAutosave: true }));
  window.history.replaceState(null, '', '/mood-insights');
  render(React.createElement(App));
  const history = within(await screen.findByRole('region', { name: 'Mood history' }));
  const before = storageSnapshot();

  fireEvent.click(history.getByRole('button', { name: /^Calm/ }));
  let dialog = within(screen.getByRole('dialog', { name: /^Calm, / }));
  fireEvent.click(dialog.getByRole('button', { name: 'Write about it in My Diary' }));
  assert.equal(dialog.getByRole('checkbox', { name: /^The mood/ }).disabled, true);
  assert.ok(dialog.getByText(/My Diary offers five moods, and Calm isn’t one of them/));
  assert.equal(dialog.getByRole('checkbox', { name: /^The note/ }).disabled, true, 'no note to bring');
  fireEvent.click(dialog.getByRole('button', { name: 'Cancel' }));
  fireEvent.click(dialog.getByRole('button', { name: 'Close dialog' }));

  fireEvent.click(history.getByRole('button', { name: /^Good/ }));
  dialog = within(screen.getByRole('dialog', { name: /^Good, / }));
  fireEvent.click(dialog.getByRole('button', { name: 'Write about it in My Diary' }));
  const preview = within(screen.getByRole('dialog', { name: /^Good, / }).querySelector('.mood-handoff-preview'));
  const note = dialog.getByRole('checkbox', { name: /^The note/ });
  assert.equal(note.checked, false, 'the note stays out unless ticked');
  assert.ok(dialog.getByRole('checkbox', { name: /^The mood/ }).checked);
  assert.ok(preview.getByText('Starts empty'));
  fireEvent.click(note);
  assert.ok(preview.getByText('Chai on the balcony after the rain.'), 'the exact writing is shown first');
  const prompt = preview.getAllByRole('definition')[0].firstChild.textContent.trim();
  assert.ok(prompt.length > 10);
  assert.deepEqual(storageSnapshot(), before, 'choosing saves nothing');
  fireEvent.click(dialog.getByRole('button', { name: 'Open My Diary' }));

  const editor = within(await screen.findByRole('dialog', { name: 'New diary entry' }));
  assert.equal(window.location.pathname + window.location.search, '/my-diary', 'nothing from the check-in is in the address');
  assert.equal(editor.getByRole('textbox', { name: 'Your writing' }).value, 'Chai on the balcony after the rain.');
  assert.ok(editor.getByRole('radio', { name: 'Good' }).checked);
  assert.equal(editor.getByRole('blockquote').textContent.trim(), prompt);
  await pause(autosavePause.device * 3);
  assert.equal(JSON.parse(localStorage.getItem(`saathi_diary:${testAccount.id}`)).length, 1, 'opening the editor saves no entry, even with autosave on');
  assert.deepEqual(diary.requests, []);
  fireEvent.click(editor.getByRole('button', { name: 'Save entry' }));
  const entries = JSON.parse(localStorage.getItem(`saathi_diary:${testAccount.id}`));
  assert.equal(entries.length, 2);
  assert.deepEqual([entries.find(item => item.id !== 'old').body, entries.find(item => item.id !== 'old').mood], ['Chai on the balcony after the rain.', 'good']);
  assert.equal(insightsStored().checkins.length, 2, 'saving the entry adds no check-in');

  // Used once: coming back to My Diary later opens no editor.
  fireEvent.click(mainNavigation().getByRole('link', { name: 'Mood Insights' }));
  await screen.findByRole('heading', { name: 'Mood Insights' });
  fireEvent.click(mainNavigation().getByRole('link', { name: 'My Diary' }));
  await waitFor(() => assert.equal(window.location.pathname, '/my-diary'));
  await pause(20);
  assert.equal(screen.queryByRole('dialog', { name: 'New diary entry' }), null);
  assert.equal(requests.length, 0);
  assert.deepEqual(moodCloud.requests, []);
});

test('talking about a check-in shares only what was ticked, after a preview, and keeps the note out by default', async () => {
  profiles.set(testAccount.id, { ...profile, age: 16 });
  const today = localDay(new Date());
  localStorage.setItem(insightsKey(), JSON.stringify({ format: 'saathi-moods', version: 1, storeId: 'mood-discuss', removed: [], checkins: [
    { id: 's', mood: 'sad', day: today, intensity: 2, note: 'Missed the bus and the call with Nani.', recordedAt: minutesAgo(30), timeZone: null,
      source: 'mood-insights', createdAt: 1, updatedAt: 1, version: 1 },
    { id: 'other', mood: 'happy', day: today, intensity: 5, note: 'A different private note.', recordedAt: minutesAgo(90), timeZone: null,
      source: 'mood-insights', createdAt: 2, updatedAt: 2, version: 1 },
  ] }));
  window.history.replaceState(null, '', '/mood-insights');
  render(React.createElement(App));
  const history = within(await screen.findByRole('region', { name: 'Mood history' }));
  const open = () => {
    fireEvent.click(history.getByRole('button', { name: /^Sad/ }));
    fireEvent.click(within(screen.getByRole('dialog', { name: /^Sad, / })).getByRole('button', { name: 'Talk about it with a companion' }));
    return within(screen.getByRole('dialog', { name: 'Talk about this check-in' }));
  };
  let talk = open();
  assert.equal(talk.getByRole('checkbox', { name: /^Your note/ }).checked, false, 'private notes stay out by default');
  assert.equal(talk.getByRole('checkbox', { name: /^Intensity/ }).checked, false);
  assert.ok(talk.getByRole('checkbox', { name: /^Day/ }).checked);
  fireEvent.click(talk.getByRole('button', { name: 'Choose a companion' }));
  assert.equal(talk.queryByRole('radio', { name: /Kiara|Aditya/ }), null, 'Partners are offered to adults only');
  fireEvent.click(await talk.findByRole('radio', { name: /Meera/ }));
  fireEvent.click(talk.getByRole('button', { name: 'Check what will be sent' }));
  const shown = talk.getByRole('figure', { name: 'What you’re sharing' }).querySelector('blockquote').textContent;
  assert.match(shown, /^Mood: Sad\nDay: .+$/);
  assert.doesNotMatch(shown, /Nani|Intensity/);
  assert.ok(talk.getByText(/The provider may keep copies for a limited time/));
  fireEvent.click(talk.getByRole('button', { name: 'Cancel' }));
  await pause(20);
  assert.deepEqual(moodCloud.requests, [], 'looking and cancelling send nothing');

  talk = open();
  fireEvent.click(talk.getByRole('checkbox', { name: /^Your note/ }));
  fireEvent.click(talk.getByRole('checkbox', { name: /^Intensity/ }));
  const noteBox = talk.getByRole('textbox', { name: 'The note you’re sharing' });
  fireEvent.change(noteBox, { target: { value: 'x'.repeat(1_000) } });
  assert.match(talk.getByRole('alert').textContent, /longer than 1,000 characters\. Shorten the note to share it\. Nothing is cut for you\./);
  assert.equal(talk.getByRole('button', { name: 'Choose a companion' }).disabled, true);
  fireEvent.change(noteBox, { target: { value: 'Missed the bus.' } });
  fireEvent.click(talk.getByRole('button', { name: 'Choose a companion' }));
  fireEvent.click(await talk.findByRole('radio', { name: /Meera/ }));
  fireEvent.click(talk.getByRole('button', { name: 'Check what will be sent' }));
  const excerpt = talk.getByRole('figure', { name: 'What you’re sharing' }).querySelector('blockquote').textContent;
  assert.match(excerpt, /^Mood: Sad\nDay: .+\nIntensity: 2 of 5\nNote: Missed the bus\.$/);
  fireEvent.change(talk.getByRole('textbox', { name: 'Your message to Meera' }), { target: { value: 'Can we talk?' } });
  moodCloud.replies.push('That sounds like a long day.');
  fireEvent.click(talk.getByRole('button', { name: 'Send to Meera' }));
  const conversation = within(await screen.findByRole('dialog', { name: 'Talking with Meera' }));
  await conversation.findByText('That sounds like a long day.');
  assert.deepEqual(moodCloud.asked(), ['POST /moods/discuss']);
  const [sent] = moodCloud.requests;
  assert.deepEqual(Object.keys(sent.body).sort(), ['companion', 'excerpt', 'history', 'message', 'turn_id']);
  assert.deepEqual({ ...sent.body, turn_id: null }, { companion: 'meera', excerpt, message: 'Can we talk?', history: [], turn_id: null });
  assert.match(sent.body.turn_id, /^mood-[0-9a-f-]{36}$/);
  assert.doesNotMatch(JSON.stringify(sent), /Nani|A different private note|happy/);
  fireEvent.change(conversation.getByRole('textbox', { name: 'Message Meera' }), { target: { value: 'Thanks.' } });
  fireEvent.click(conversation.getByRole('button', { name: 'Send' }));
  await waitFor(() => assert.equal(moodCloud.requests.length, 2));
  assert.equal(moodCloud.requests[1].body.excerpt, excerpt, 'each message carries the same confirmed text');
  assert.deepEqual(moodCloud.requests[1].body.history.map(turn => turn.role), ['user', 'assistant']);
  fireEvent.click(conversation.getByRole('button', { name: 'End conversation' }));
  fireEvent.click(within(screen.getByRole('group', { name: 'End the conversation' })).getByRole('button', { name: 'End conversation' }));
  assert.equal(screen.queryByRole('dialog'), null);
  assert.equal(requests.length, 0, 'nothing went to the companion’s own chat');
  assert.equal(insightsStored().checkins.find(item => item.id === 's').note, 'Missed the bus and the call with Nani.', 'the check-in is unchanged');
});

test('Relax Together starts a session only when Begin is pressed, with the chosen scene, companion and settings', async () => {
  profiles.set(testAccount.id, { ...profile, age: 16 });
  const { container, library } = await openRelax();
  assert.deepEqual(library.getAllByRole('heading', { level: 3 }).map(heading => heading.textContent), [
    'Guided breathing', 'Bedtime stories', 'Ambient sounds', 'Guided relaxation', 'Gratitude reflections', 'Quiet conversation', 'Focus sessions', 'Study Together',
  ]);
  assert.equal(library.queryAllByText('Preview').length, 0, 'every activity works, so none is labelled a preview');
  const scenes = within(screen.getByRole('group', { name: 'Set the scene' }));
  assert.equal(scenes.getAllByRole('radio').length, 5);
  fireEvent.click(scenes.getByRole('radio', { name: 'Peaceful garden' }));
  assert.match(container.querySelector('.relax-hero img').getAttribute('src'), /peaceful-garden\.jpg$/);
  fireEvent.click(library.getByRole('button', { name: 'Start Study Together' }));
  let dialog = within(await screen.findByRole('dialog', { name: 'Set up Study Together' }));
  assert.equal(dialog.queryByRole('radio', { name: /Kiara|Aditya/ }), null);
  assert.deepEqual(['Focus rounds', 'Short breaks', 'Long break', 'Rounds'].map(name => dialog.getByRole('combobox', { name }).value), ['25', '5', '15', '4']);
  fireEvent.click(dialog.getByRole('button', { name: 'Cancel' }));
  assert.deepEqual(relaxAsked().sort(), ['GET /relax/catalog', 'GET /relax/sessions/current'], 'looking around starts nothing');

  fireEvent.click(library.getByRole('button', { name: 'Start Study Together' }));
  dialog = within(await screen.findByRole('dialog', { name: 'Set up Study Together' }));
  fireEvent.click(await dialog.findByRole('radio', { name: 'Meera' }));
  assert.equal(dialog.getByRole('switch', { name: /Words of encouragement/ }).checked, true);
  fireEvent.click(dialog.getByRole('button', { name: /Begin/ }));
  const player = within(await screen.findByRole('region', { name: 'Study Together' }));
  const created = relax.requests.find(request => request.method === 'POST' && request.path === '/relax/sessions');
  assert.match(created.body.request_id, /^[0-9a-f-]{36}$/);
  assert.deepEqual({ ...created.body, request_id: 'id' }, { request_id: 'id', activity: 'study', environment: 'peaceful-garden', companion: 'meera',
    language: 'english', start: true, config: { encouragement: true, work: 25, short_break: 5, long_break: 15, rounds: 4, chime: true, sound: null } });
  assert.equal(created.account, testAccount.id);
  assert.ok(player.getByText('Meera'));
  assert.equal(player.getByRole('timer').textContent, '25:00');
  assert.ok(player.getByText('Focus · round 1 of 4'));
  fireEvent.click(player.getByRole('button', { name: 'Pause' }));
  await player.findByRole('button', { name: 'Resume' });
  fireEvent.click(player.getByRole('button', { name: 'Resume' }));
  await player.findByRole('button', { name: 'Pause' });
  assert.deepEqual(relaxActions(), [{ type: 'pause', version: 1 }, { type: 'resume', version: 2 }]);
  fireEvent.change(screen.getByRole('combobox', { name: 'Scene' }), { target: { value: 'moonlit-sky' } });
  await waitFor(() => assert.match(container.querySelector('.relax-player-stage > img').getAttribute('src'), /moonlit-sky\.jpg$/));
  assert.deepEqual(relax.requests.find(request => request.method === 'PATCH').body, { version: 3, environment: 'moonlit-sky' });
  assert.equal(player.getByRole('timer').textContent, '25:00', 'the scene never touches the timer');
  fireEvent.click(screen.getByRole('button', { name: 'Back to activities' }));
  const resume = within(await screen.findByRole('region', { name: 'Study Together' }));
  assert.match(resume.getByText(/In progress/).textContent, /25:00 left · with Meera/);
  assert.equal(container.querySelector('audio'), null);
  assert.equal(requests.length, 0, 'no companion or model was asked for anything');
});

test('when the countdown reaches zero the page tells the server once and shows what the server recorded', async () => {
  const focus = relax.open(testAccount.id, 'focus', { minutes: 5 });
  relax.advance(5 * 60_000 - 1000);
  await openRelax();
  const player = await resumeRelax('Focus sessions');
  assert.equal(player.getByRole('timer').textContent, '00:01');
  relax.advance(1000);
  await player.findByRole('heading', { name: 'Complete' }, { timeout: 4000 });
  assert.deepEqual(relaxActions(), [{ type: 'complete', version: 1 }]);
  assert.equal(relax.view(focus.id).finished, 'timer');
  assert.ok(player.getByText('5 min'));
  fireEvent.click(player.getByRole('button', { name: 'Back to activities' }));
  await screen.findByRole('region', { name: 'Choose an activity' });
  assert.equal(screen.queryByRole('button', { name: 'Resume' }), null);
});

test('a countdown that ends before the server’s does records nothing and counts on from the time the server says is left', async () => {
  const focus = relax.open(testAccount.id, 'focus', { minutes: 5 });
  relax.advance(5 * 60_000 - 1000);
  await openRelax();
  const player = await resumeRelax('Focus sessions');
  await waitFor(() => assert.equal(relaxActions().length, 1), { timeout: 3000 });
  assert.equal(relax.view(focus.id).status, 'running', 'the server’s clock has not reached zero, so nothing is recorded');
  assert.equal(relax.view(focus.id).elapsed_ms, 5 * 60_000 - 1000);
  assert.equal(player.queryByRole('heading', { name: 'Complete' }), null);
  assert.equal(player.getByRole('timer').textContent, '00:01', 'counting from what the server says is left');
  relax.advance(1000);
  await player.findByRole('heading', { name: 'Complete' }, { timeout: 4000 });
  assert.deepEqual(relaxActions(), [{ type: 'complete', version: 1 }, { type: 'complete', version: 1 }]);
  assert.equal(relax.view(focus.id).finished, 'timer');
  assert.equal(relax.view(focus.id).elapsed_ms, 5 * 60_000, 'never more than the time set');
});

test('a device that slept past the end of a countdown tells the server soon after it wakes', async () => {
  const realNow = Date.now;
  try {
    const focus = relax.open(testAccount.id, 'focus', { minutes: 5 });
    await openRelax();
    const player = await resumeRelax('Focus sessions');
    assert.equal(player.getByRole('timer').textContent, '05:00');
    await pause(50);
    assert.equal(relaxActions().length, 0);
    // The page's own timer is set for five minutes from now; waking moves the clock past it at once.
    relax.advance(5 * 60_000 + 1000);
    Date.now = () => realNow() + 5 * 60_000 + 1000;
    await player.findByRole('heading', { name: 'Complete' }, { timeout: 4000 });
    assert.deepEqual(relaxActions(), [{ type: 'complete', version: 1 }]);
    assert.equal(relax.view(focus.id).elapsed_ms, 5 * 60_000);
  } finally {
    Date.now = realNow;
  }
});

test('a timer that ran out while the page was closed is closed at its due time and mentioned once', async () => {
  const breathing = relax.open(testAccount.id, 'breathing', { minutes: 3 });
  let view = await openRelax();
  await screen.findByRole('button', { name: 'Resume' });
  view.unmount();
  relax.advance(10 * 60_000);
  view = await openRelax();
  await screen.findByText("Your guided breathing session finished while you were away (3 min). It's in your history.");
  assert.equal(screen.queryByRole('button', { name: 'Resume' }), null);
  assert.equal(relax.view(breathing.id).finished, 'away');
  assert.equal(relax.view(breathing.id).completed_at, new Date(relax.now() - 7 * 60_000).toISOString(), 'recorded when it was due');
  assert.equal(relaxActions().length, 0, 'the server closed it without being asked');
  view.unmount();
  await openRelax();
  await pause(30);
  assert.equal(screen.queryByText(/finished while you were away/), null, 'mentioned only once');
});

test('Study Together waits for the user between phases and never runs a round on its own', async () => {
  const study = relax.open(testAccount.id, 'study', { work: 10, short_break: 3, long_break: 0, rounds: 2 });
  relax.advance(10 * 60_000 + 5000);
  await openRelax();
  const player = await resumeRelax('Study Together');
  assert.ok(player.getAllByText('Waiting for you').length >= 1);
  assert.ok(player.getByRole('list', { name: '1 of 2 rounds completed' }));
  relax.advance(60 * 60_000);
  await act(async () => { window.dispatchEvent(new window.Event('pageshow')); await pause(30); });
  assert.equal(relax.view(study.id).status, 'waiting', 'an hour later it is still waiting');
  assert.ok(player.getByRole('button', { name: 'Start 3-minute break' }));
  fireEvent.click(player.getByRole('button', { name: 'Skip break' }));
  await player.findByText('Focus · round 2 of 2');
  assert.deepEqual(relaxActions(), [{ type: 'skip_break', version: 2 }]);
  assert.equal(player.getByRole('timer').textContent, '10:00');
  fireEvent.click(player.getByRole('button', { name: 'End session' }));
  fireEvent.click(within(player.getByRole('alertdialog', { name: 'End this session?' })).getByRole('button', { name: 'End session' }));
  await player.findByRole('heading', { name: 'Ended early' });
  assert.ok(player.getByText('1 of 2'));
  assert.deepEqual(relaxActions().at(-1), { type: 'end', version: 3 });
});

test('a gratitude reflection is saved to My Diary once, updated in place, and never sent anywhere', async () => {
  const { library } = await openRelax();
  fireEvent.click(library.getByRole('button', { name: 'Start Gratitude reflections' }));
  const dialog = within(await screen.findByRole('dialog', { name: 'Set up Gratitude reflections' }));
  fireEvent.change(dialog.getByRole('combobox', { name: 'Prompt' }), { target: { value: 'pleasant-moment' } });
  fireEvent.click(dialog.getByRole('button', { name: /Begin/ }));
  const player = within(await screen.findByRole('region', { name: 'Gratitude reflections' }));
  assert.equal(player.queryByRole('timer'), null);
  assert.equal(player.queryByRole('button', { name: 'Pause' }), null, 'nothing to pause');
  const box = player.getByRole('textbox', { name: 'What was one pleasant moment today, however small?' });
  fireEvent.change(box, { target: { value: 'My sister called to check on me.' } });
  fireEvent.click(player.getByRole('button', { name: 'Save to My Diary' }));
  await player.findByText('Saved as a gratitude note in My Diary, in this browser only.');
  const diary = () => JSON.parse(localStorage.getItem(`saathi_diary:${testAccount.id}`));
  assert.equal(diary().length, 1);
  assert.deepEqual(diary()[0].tags, ['gratitude']);
  assert.equal(diary()[0].title, 'What was one pleasant moment today, however small?');
  fireEvent.click(player.getByRole('button', { name: 'Saved' }));
  fireEvent.change(box, { target: { value: 'My sister called. We laughed.' } });
  fireEvent.click(player.getByRole('button', { name: 'Save changes' }));
  await player.findByRole('button', { name: 'Saved' });
  assert.equal(diary().length, 1, 'saving again updates the same entry');
  assert.equal(diary()[0].body, 'My sister called. We laughed.');
  fireEvent.change(box, { target: { value: 'My sister called. We laughed. Then rain.' } });
  fireEvent.click(player.getByRole('button', { name: 'Finish' }));
  await player.findByText("Your reflection isn't saved yet.");
  fireEvent.click(player.getByRole('button', { name: 'Finish without saving' }));
  await player.findByRole('heading', { name: 'Finished' });
  assert.equal(diary()[0].body, 'My sister called. We laughed.');
  assert.ok(relax.requests.every(request => !JSON.stringify(request.body ?? {}).includes('sister')), 'the reflection never left the browser');
  assert.equal(requests.length, 0);
});

test('another tab’s change reaches this page by notice, and a stale action gets the latest session back', async () => {
  const focus = relax.open(testAccount.id, 'focus', { minutes: 25 });
  await openRelax();
  const player = await resumeRelax('Focus sessions');
  const sameAccount = new BroadcastChannel(`saathi-relax:${testAccount.id}`);
  const otherAccount = new BroadcastChannel('saathi-relax:supabase:someone-else');
  try {
    relax.act(focus.id, 'pause');
    const before = relax.requests.length;
    otherAccount.postMessage({ account: 'supabase:someone-else', kind: 'session', session: focus.id });
    sameAccount.postMessage({ account: 'supabase:someone-else', kind: 'session', session: focus.id });
    sameAccount.postMessage('not a notice');
    await pause(60);
    assert.equal(relax.requests.length, before, 'nothing is asked for after another account’s notice');
    fireEvent.click(player.getByRole('button', { name: 'Restart' }));
    await player.findByText('This session changed in another tab. It now shows the latest.');
    assert.ok(player.getByRole('button', { name: 'Resume' }), 'the paused session from the other tab is shown');
    assert.equal(relax.view(focus.id).status, 'paused', 'the stale restart changed nothing');
    relax.act(focus.id, 'resume');
    sameAccount.postMessage({ account: testAccount.id, kind: 'session', session: focus.id });
    await player.findByRole('button', { name: 'Pause' });
    assert.deepEqual(relax.requests.slice(before).filter(request => request.method === 'GET').map(request => request.path).at(-1), `/relax/sessions/${focus.id}`);
  } finally {
    sameAccount.close();
    otherAccount.close();
  }
});

test('starting another activity while one is open offers to resume it or end it first', async () => {
  relax.open(testAccount.id, 'focus', { minutes: 25 });
  const { library } = await openRelax();
  await screen.findByRole('button', { name: 'Resume' });
  fireEvent.click(library.getByRole('button', { name: 'Start Guided breathing' }));
  let blocked = within(await screen.findByRole('dialog', { name: 'Another session is still open' }));
  fireEvent.click(blocked.getByRole('button', { name: 'Resume it' }));
  await screen.findByRole('region', { name: 'Focus sessions' });
  fireEvent.click(screen.getByRole('button', { name: 'Back to activities' }));
  fireEvent.click((await relaxLibrary()).getByRole('button', { name: 'Start Guided breathing' }));
  blocked = within(await screen.findByRole('dialog', { name: 'Another session is still open' }));
  fireEvent.click(blocked.getByRole('button', { name: 'End it and continue' }));
  const setup = within(await screen.findByRole('dialog', { name: 'Set up Guided breathing' }));
  assert.deepEqual(relaxActions(), [{ type: 'end', version: 1 }]);
  fireEvent.click(setup.getByRole('button', { name: /Begin/ }));
  await screen.findByRole('region', { name: 'Guided breathing' });
  assert.equal(relax.sessions.filter(session => ['ready', 'running', 'paused', 'waiting'].includes(session.status)).length, 1);

  // A session opened elsewhere after this page looked is found when Begin is pressed.
  fireEvent.click(screen.getByRole('button', { name: 'End session' }));
  fireEvent.click(within(screen.getByRole('alertdialog', { name: 'End this session?' })).getByRole('button', { name: 'End session' }));
  await screen.findByRole('heading', { name: 'Ended early' });
  fireEvent.click(screen.getByRole('button', { name: 'Done' }));
  relax.open(testAccount.id, 'study');
  fireEvent.click((await relaxLibrary()).getByRole('button', { name: 'Start Focus sessions' }));
  fireEvent.click(within(await screen.findByRole('dialog', { name: 'Set up Focus sessions' })).getByRole('button', { name: /Begin/ }));
  blocked = within(await screen.findByRole('dialog', { name: 'Another session is still open' }));
  assert.ok(blocked.getByText(/Your study together session hasn't finished/));
  assert.equal(relax.sessions.filter(session => ['ready', 'running', 'paused', 'waiting'].includes(session.status)).length, 1);
});

test('guided breathing follows the server’s timer in the session’s language and keeps still with reduced motion', async () => {
  systemReduceMotion = true;
  relax.open(testAccount.id, 'breathing', { minutes: 5, inhale: 4, exhale: 6 }, { language: 'hindi' });
  relax.advance(5000);
  const { container } = await openRelax();
  const player = await resumeRelax('Guided breathing');
  assert.ok(player.getByText('साँस बाहर छोड़ो'), 'five seconds in, breathing out');
  assert.equal(player.getByRole('timer').textContent, '04:55');
  assert.equal(container.querySelector('.relax-breath-circle').getAttribute('style'), null);
  assert.equal(container.querySelector('.relax-breath').dataset.still, 'true');
  assert.ok(player.getByText('चक्कर आए या बेचैनी हो, तो रुक जाओ और सामान्य साँस लो।'));
});

test('Reduce motion in Settings applies to the whole app, and Relax follows it without changing its own choice', async () => {
  const key = `saathi_preferences:${testAccount.id}`;
  window.history.replaceState(null, '', '/settings?section=appearance');
  const view = render(React.createElement(App));
  const motion = await screen.findByRole('switch', { name: 'Reduce motion' });
  assert.equal(motion.checked, false);
  assert.equal(document.documentElement.dataset.motion, undefined);
  assert.ok(screen.getByText(/use your browser’s zoom/));
  fireEvent.click(motion);
  assert.equal(document.documentElement.dataset.motion, 'reduce');
  assert.equal(JSON.parse(localStorage.getItem(key)).reduceMotion, 'reduce');
  view.unmount();
  assert.equal(document.documentElement.dataset.motion, undefined, 'signing out or leaving takes the setting off the page');

  relax.open(testAccount.id, 'breathing', { minutes: 5, inhale: 4, exhale: 6 });
  const { container } = await openRelax();
  assert.equal(document.documentElement.dataset.motion, 'reduce', 'the choice is kept for this account in this browser');
  const player = await resumeRelax('Guided breathing');
  assert.equal(container.querySelector('.relax-breath').dataset.still, 'true');
  const relaxMotion = screen.getByRole('switch', { name: 'Reduce motion' });
  assert.equal(screen.getByRole('main').dataset.reduceMotion, 'true');
  assert.equal(relaxMotion.checked, true);
  assert.equal(relaxMotion.disabled, true);
  assert.ok(screen.getByText('Reduced for all of JoySide AI in Settings'));
  assert.equal(JSON.parse(localStorage.getItem(key)).relaxReduceMotion, false, 'Relax’s own choice is unchanged');
  assert.ok(player);
});

test('Zen mode hides everything but the activity until Esc or Show controls, and asks the server nothing', async () => {
  relax.open(testAccount.id, 'focus', { minutes: 25 });
  await openRelax();
  const player = await resumeRelax('Focus sessions');
  const asked = relax.requests.length;
  assert.ok(screen.getByRole('complementary', { name: 'Session settings' }));
  fireEvent.click(screen.getByRole('button', { name: 'Zen mode' }));
  assert.equal(screen.queryByRole('complementary', { name: 'Session settings' }), null);
  assert.equal(screen.queryByRole('button', { name: 'Back to activities' }), null);
  assert.equal(document.activeElement, screen.getByRole('button', { name: 'Show controls' }));
  assert.ok(player.getByRole('timer'), 'the activity itself stays');
  assert.ok(player.getByRole('button', { name: 'Pause' }));
  fireEvent.keyDown(window, { key: 'Escape' });
  assert.ok(screen.getByRole('complementary', { name: 'Session settings' }));
  assert.equal(document.activeElement, screen.getByRole('button', { name: 'Zen mode' }));
  fireEvent.click(screen.getByRole('button', { name: 'Zen mode' }));
  fireEvent.click(screen.getByRole('button', { name: 'Show controls' }));
  assert.ok(screen.getByRole('button', { name: 'Back to activities' }));
  assert.equal(relax.requests.length, asked);
});

test('a guided relaxation step can be skipped without touching the timer', async () => {
  const session = relax.open(testAccount.id, 'relaxation', { minutes: 3, script: 'body-check-in' });
  await openRelax();
  const player = await resumeRelax('Guided relaxation');
  assert.ok(player.getByText('Step 1 of 10'));
  assert.ok(player.getByText('Find a position that feels comfortable. You can stop or skip ahead whenever you like.'));
  fireEvent.click(player.getByRole('button', { name: 'Skip to the next step' }));
  await player.findByText('Step 2 of 10');
  assert.deepEqual(relax.requests.find(request => request.method === 'PATCH').body, { version: 1, step: 1 });
  assert.equal(relax.view(session.id).elapsed_ms, 0);
  assert.equal(player.getByRole('timer').textContent, '03:00');
});

test('guided relaxation can read each step aloud with the device voice, only while the timer runs', async () => {
  const spoken = [];
  let cancelled = 0;
  window.speechSynthesis = { getVoices: () => [{ lang: 'en-GB', name: 'Device English', localService: true }], speak: utterance => spoken.push(utterance.text),
    cancel: () => { cancelled += 1; }, addEventListener() {}, removeEventListener() {} };
  window.SpeechSynthesisUtterance = class { constructor(text) { this.text = text; } };
  try {
    relax.open(testAccount.id, 'relaxation', { minutes: 3, script: 'body-check-in' });
    await openRelax();
    const player = await resumeRelax('Guided relaxation');
    assert.equal(spoken.length, 0, 'nothing is read until asked');
    fireEvent.click(player.getByRole('button', { name: 'Read steps aloud' }));
    assert.deepEqual(spoken, ['Find a position that feels comfortable. You can stop or skip ahead whenever you like.']);
    fireEvent.click(player.getByRole('button', { name: 'Skip to the next step' }));
    await player.findByText('Step 2 of 10');
    assert.equal(spoken.length, 2);
    assert.equal(spoken[1], player.getByRole('blockquote').textContent);
    fireEvent.click(screen.getByRole('button', { name: 'Pause' }));
    await screen.findByRole('button', { name: 'Resume' });
    const stops = cancelled;
    assert.ok(stops >= 1);
    fireEvent.click(screen.getByRole('button', { name: 'Resume' }));
    await screen.findByRole('button', { name: 'Pause' });
    await waitFor(() => assert.equal(spoken.length, 3), 'resuming reads the current step again');
    fireEvent.click(player.getByRole('button', { name: 'Stop reading steps aloud' }));
    assert.ok(cancelled > stops);
    assert.equal(relax.requests.filter(request => /narrat|speech|tts/.test(request.path)).length, 0);
  } finally {
    delete window.speechSynthesis;
    delete window.SpeechSynthesisUtterance;
  }
});

// Web Audio as far as the ambient player uses it, so tests can see what plays and when.
function installRelaxAudio() {
  const made = [];
  class Context {
    constructor() { Object.assign(this, { state: 'running', currentTime: 0, destination: {}, sources: [], closed: false }); made.push(this); }
    createGain() {
      return { gain: { value: 0, cancelScheduledValues() {}, setValueAtTime(value) { this.value = value; }, linearRampToValueAtTime(value) { this.value = value; } },
        connect() {}, disconnect() {} };
    }
    createBufferSource() {
      const source = { started: null, stopped: false, connect() {}, disconnect() {}, start(when, offset) { this.started = offset; }, stop() { this.stopped = true; } };
      this.sources.push(source);
      return source;
    }
    decodeAudioData() { return Promise.resolve({ duration: 60 + 3088 / 44_100 }); }
    resume() { this.state = 'running'; return Promise.resolve(); }
    suspend() { this.state = 'suspended'; return Promise.resolve(); }
    close() { this.closed = true; this.state = 'closed'; return Promise.resolve(); }
  }
  globalThis.AudioContext = Context;
  relaxAudio = [];
  return { made, remove: () => { delete globalThis.AudioContext; } };
}

test('ambient sound starts only when Play is pressed, loops just the sound, and stops with the session', async () => {
  const audio = installRelaxAudio();
  try {
    const { library } = await openRelax();
    fireEvent.click(library.getByRole('button', { name: 'Start Ambient sounds' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'Set up Ambient sounds' }));
    assert.equal(dialog.getByRole('combobox', { name: 'Length' }).value, '', 'no timer unless one is chosen');
    fireEvent.click(within(dialog.getByRole('group', { name: 'Choose a sound' })).getByRole('radio', { name: 'Ocean waves' }));
    fireEvent.click(dialog.getByRole('button', { name: /Begin/ }));
    const player = within(await screen.findByRole('region', { name: 'Ambient sounds' }));
    assert.equal(relax.requests.find(request => request.method === 'POST').body.config.sound, 'ocean');
    assert.ok(player.getByText('Ocean waves loops until you stop it.'));
    await pause(30);
    assert.equal(audio.made.length, 0, 'no audio context, and nothing downloaded, before Play');
    assert.deepEqual(relaxAudio, []);

    fireEvent.click(player.getByRole('button', { name: 'Play sound' }));
    await player.findByRole('button', { name: 'Pause sound' });
    const [context] = audio.made;
    const [waves] = context.sources;
    assert.deepEqual(relaxAudio, ['/audio/relax/ocean.m4a']);
    assert.equal(waves.loop, true);
    assert.equal(waves.loopStart, 2112 / 44_100, 'the encoder lead-in is skipped');
    assert.equal(waves.loopEnd, 2112 / 44_100 + 60);
    fireEvent.change(player.getByRole('slider', { name: 'Volume' }), { target: { value: '30' } });
    assert.equal(JSON.parse(localStorage.getItem(`saathi_relax:${testAccount.id}`)).volume, 0.3);
    fireEvent.click(player.getByRole('button', { name: 'Mute' }));
    assert.equal(player.getByRole('button', { name: 'Unmute' }).getAttribute('aria-pressed'), 'true');

    fireEvent.click(player.getByRole('radio', { name: 'Gentle rain' }));
    await waitFor(() => assert.equal(context.sources.length, 2));
    assert.equal(waves.stopped, true, 'one sound at a time');
    assert.deepEqual(relax.requests.find(request => request.method === 'PATCH').body, { version: 1, sound: 'rain' });
    await player.findByRole('button', { name: 'Pause sound' });
    fireEvent.click(player.getByRole('button', { name: 'Pause sound' }));
    await player.findByRole('button', { name: 'Resume sound' });
    assert.equal(context.state, 'suspended');

    fireEvent.click(player.getByRole('button', { name: 'Resume sound' }));
    await player.findByRole('button', { name: 'Pause sound' });
    fireEvent.click(player.getByRole('button', { name: 'End session' }));
    fireEvent.click(within(player.getByRole('alertdialog', { name: 'End this session?' })).getByRole('button', { name: 'End session' }));
    await player.findByRole('heading', { name: 'Ended early' });
    assert.equal(context.sources[1].stopped, true, 'the sound ends with the session');
    fireEvent.click(screen.getByRole('button', { name: 'Done' }));
    await screen.findByRole('region', { name: 'Choose an activity' });
    assert.equal(context.closed, true);
    assert.equal(requests.length, 0);
  } finally {
    audio.remove();
  }
});

test('a timed sound stops when its timer ends, and another tab starting sound pauses this one', async () => {
  const audio = installRelaxAudio();
  const sameAccount = new BroadcastChannel(`saathi-relax:${testAccount.id}`);
  const heard = [];
  sameAccount.onmessage = ({ data }) => heard.push(data);
  try {
    relax.open(testAccount.id, 'ambient', { sound: 'fireplace', minutes: 5 });
    relax.advance(5 * 60_000 - 1500);
    await openRelax();
    const player = await resumeRelax('Ambient sounds');
    relax.advance(1500);
    assert.ok(player.getByText('The sound stops when the timer ends.'));
    fireEvent.click(player.getByRole('button', { name: 'Play sound' }));
    await player.findByRole('button', { name: 'Pause sound' });
    await waitFor(() => assert.ok(heard.some(notice => notice.kind === 'audio' && notice.account === testAccount.id)), 'other tabs are told');
    sameAccount.postMessage({ account: testAccount.id, tab: 'another-tab', kind: 'audio' });
    await player.findByText('Paused because sound started in another tab.');
    assert.equal(audio.made[0].state, 'suspended');
    fireEvent.click(player.getByRole('button', { name: 'Resume sound' }));
    await player.findByRole('button', { name: 'Pause sound' });
    await player.findByRole('heading', { name: 'Complete' }, { timeout: 4000 });
    assert.equal(audio.made[0].sources[0].stopped, true);
    assert.deepEqual(relaxActions(), [{ type: 'complete', version: 1 }]);
  } finally {
    sameAccount.close();
    audio.remove();
  }
});

test('a story is read page by page in the language chosen, keeps its place, and is never switched language silently', async () => {
  const { library } = await openRelax();
  fireEvent.click(library.getByRole('button', { name: 'Start Bedtime stories' }));
  const dialog = within(await screen.findByRole('dialog', { name: 'Set up Bedtime stories' }));
  fireEvent.change(dialog.getByRole('combobox', { name: 'Language' }), { target: { value: 'hindi' } });
  const missing = await dialog.findByRole('alert');
  assert.match(missing.textContent, /isn't available in हिंदी \(Hindi\)\. Read it in:/);
  assert.deepEqual(within(missing).getAllByRole('button').map(button => button.textContent), ['English', 'Hinglish']);
  assert.equal(dialog.getByRole('button', { name: /Begin/ }).disabled, true, 'not started in a language it lacks');
  fireEvent.click(dialog.getByRole('radio', { name: /जुगनुओं की लालटेन/ }));
  await waitFor(() => assert.equal(dialog.getByRole('button', { name: /Begin/ }).disabled, false));
  fireEvent.click(dialog.getByRole('button', { name: /Begin/ }));
  const player = within(await screen.findByRole('region', { name: 'Bedtime stories' }));
  const created = relax.requests.find(request => request.method === 'POST' && request.path === '/relax/sessions').body;
  assert.deepEqual([created.language, created.config.story], ['hindi', 'lantern-fireflies']);
  assert.ok(await player.findByRole('heading', { name: 'जुगनुओं की लालटेन' }));
  assert.ok(player.getByText('Page 1 of 3'));
  assert.ok(player.getByText('जुगनुओं की लालटेन, part 2.'));
  assert.equal(player.queryByRole('button', { name: 'Pause' }), null, 'a story has no timer');
  fireEvent.click(player.getByRole('button', { name: 'Next page' }));
  await player.findByText('Page 2 of 3');
  assert.deepEqual(relax.requests.filter(request => request.method === 'PATCH').map(request => request.body), [{ version: 1, bookmark: 2 }]);
  fireEvent.change(player.getByRole('combobox', { name: 'Read in' }), { target: { value: 'english' } });
  await player.findByRole('heading', { name: 'The Lantern of Fireflies' });
  assert.ok(player.getByText('Page 2 of 3'), 'the place is kept');
  assert.ok(player.getByText(/This device has no English voice of its own for reading aloud, and online voices aren't used\./));
  fireEvent.click(player.getByRole('button', { name: 'Next page' }));
  await player.findByText('The end. Sleep well.');
  fireEvent.click(player.getByRole('button', { name: 'Finish' }));
  await player.findByRole('heading', { name: 'Finished' });
  assert.equal(relax.narrations.length, 0);
  assert.equal(requests.length, 0);
});

test('writing a story is one explicit request that a retry repeats with the same ID, and a declined story shows nothing', async () => {
  profiles.set(testAccount.id, { ...profile, age: 30 });
  const { library } = await openRelax();
  fireEvent.click(library.getByRole('button', { name: 'Start Bedtime stories' }));
  const dialog = within(await screen.findByRole('dialog', { name: 'Set up Bedtime stories' }));
  fireEvent.click(await dialog.findByRole('radio', { name: 'Meera' }));
  assert.ok(await dialog.findByText(/checked by a second AI reviewer before you see it\. 5 of 5 left today\./));
  fireEvent.click(dialog.getByRole('button', { name: 'Write a new story' }));
  fireEvent.change(dialog.getByRole('combobox', { name: 'Theme' }), { target: { value: 'moon' } });
  assert.ok(dialog.getByText(/told in Meera's storytelling style\. Only the theme, length and language are sent/));
  relax.failNext('network');
  fireEvent.click(dialog.getByRole('button', { name: 'Write it' }));
  await dialog.findByText(/You seem to be offline/);
  fireEvent.click(dialog.getByRole('button', { name: 'Write it' }));
  await waitFor(() => assert.equal(dialog.getByRole('radio', { name: /A moon story/ }).checked, true));
  const writes = relax.requests.filter(request => request.method === 'POST' && request.path === '/relax/stories').map(request => request.body);
  assert.equal(writes.length, 2);
  assert.equal(writes[0].request_id, writes[1].request_id, 'the retry can only return the same story');
  assert.deepEqual({ ...writes[1], request_id: 'id' }, { request_id: 'id', theme: 'moon', length: 'short', language: 'english', companion: 'meera' });
  assert.equal(relax.written.length, 1);

  relax.script.storyOutcome = 'rejected';
  fireEvent.click(dialog.getByRole('button', { name: 'Write a new story' }));
  fireEvent.click(dialog.getByRole('button', { name: 'Write it' }));
  await dialog.findByText(/didn't pass JoySide AI's gentle-content check, so it isn't shown/);
  assert.equal(relax.written.length, 1, 'nothing kept');
  const third = relax.requests.filter(request => request.method === 'POST' && request.path === '/relax/stories').at(-1).body;
  assert.notEqual(third.request_id, writes[0].request_id, 'a new story gets a new ID');

  fireEvent.click(dialog.getByRole('button', { name: /Begin/ }));
  const player = within(await screen.findByRole('region', { name: 'Bedtime stories' }));
  assert.ok(await player.findByText('Written paragraph 1.'));
  assert.ok(player.getByText(/Written for you by an AI writer and checked by an AI reviewer/));
  assert.equal(requests.length, 0, 'no chat turn was used');
});

test('a declined story offers a curated story in the same language to read instead', async () => {
  profiles.set(testAccount.id, { ...profile, age: 30 });
  relax.script.storyOutcome = 'rejected';
  const { library } = await openRelax();
  fireEvent.click(library.getByRole('button', { name: 'Start Bedtime stories' }));
  const dialog = within(await screen.findByRole('dialog', { name: 'Set up Bedtime stories' }));
  fireEvent.change(dialog.getByRole('combobox', { name: 'Language' }), { target: { value: 'hinglish' } });
  fireEvent.click(await dialog.findByRole('button', { name: 'Write a new story' }));
  fireEvent.click(dialog.getByRole('button', { name: 'Write it' }));
  const declined = within(await dialog.findByRole('alert'));
  assert.ok(declined.getByText(/didn't pass JoySide AI's gentle-content check, so it isn't shown/));
  const instead = declined.getByRole('button', { name: /^Read “.+” instead$/ });
  const title = instead.textContent.match(/^Read “(.+)” instead$/)[1];
  fireEvent.click(instead);
  assert.equal(dialog.queryByRole('alert'), null);
  await waitFor(() => assert.equal(dialog.getByRole('radio', { name: new RegExp(title) }).checked, true));
  assert.equal(relax.written.length, 0, 'nothing written was kept');
  fireEvent.click(dialog.getByRole('button', { name: /Begin/ }));
  const player = within(await screen.findByRole('region', { name: 'Bedtime stories' }));
  assert.ok(await player.findByRole('heading', { name: title }));
  const created = relax.requests.find(request => request.method === 'POST' && request.path === '/relax/sessions').body;
  assert.equal(created.language, 'hinglish');
});

test('a session whose written story is gone keeps its record and says so instead of showing anything', async () => {
  relax.written.push({ id: '0000000a-aaaa-4bbb-8ccc-dddddddddddd', account: testAccount.id, request_id: 'r1', theme: 'sea', language: 'english',
    title: 'The Small Boat', paragraphs: ['One.', 'Two.', 'Three.', 'Four.'], created: relax.now(), expires: relax.now() + 86_400_000 });
  relax.open(testAccount.id, 'story', { story: '0000000a-aaaa-4bbb-8ccc-dddddddddddd' });
  relax.advance(2 * 86_400_000);
  await openRelax();
  const player = await resumeRelax('Bedtime stories');
  await player.findByRole('heading', { name: "This story isn't available any more" });
  assert.equal(player.queryByText('One.'), null);
  assert.ok(player.getByText(/kept for 30 days and can be deleted sooner/));
  fireEvent.click(player.getByRole('button', { name: 'Finish this session' }));
  await player.findByRole('heading', { name: 'Finished' });
  assert.ok(!relax.requests.some(request => request.path.startsWith('/relax/stories/0000000a')), 'the server already said it was gone');
});

test('narration is asked for by story ID only when wanted, reused for the rest of the visit, and the text survives a failure', async () => {
  relax.open(testAccount.id, 'story', { story: 'paper-boat' }, { companion: 'meera' });
  await openRelax();
  let player = await resumeRelax('Bedtime stories');
  const listen = await player.findByRole('button', { name: 'Listen to the whole story with Meera' });
  assert.ok(player.getByText(/uses your daily voice allowance/));
  assert.equal(relax.narrations.length, 0, 'nothing is narrated until asked');
  fireEvent.click(listen);
  await player.findByRole('button', { name: 'Play narration' });
  assert.deepEqual(relax.narrations, [{ story: 'paper-boat', language: 'english', companion: 'meera' }], 'an ID, never text');
  assert.ok(player.getByText("Read in Meera's voice. The voice is AI-generated."));
  fireEvent.click(screen.getByRole('button', { name: 'Back to activities' }));
  player = await resumeRelax('Bedtime stories');
  await player.findByRole('button', { name: 'Play narration' });
  assert.equal(relax.narrations.length, 1, 'listening again asks for nothing');

  fireEvent.change(player.getByRole('combobox', { name: 'Read in' }), { target: { value: 'hinglish' } });
  const hinglish = await player.findByRole('button', { name: 'Listen to the whole story with Meera' });
  relax.failNext({ status: 502, code: 'narration_failed', detail: "Reading aloud isn't available right now. The story is still here to read." });
  fireEvent.click(hinglish);
  await player.findByText(/Reading aloud isn't available right now/);
  assert.ok(player.getByRole('heading', { level: 2, name: /.+/ }));
  assert.ok(player.getByText(/, part 1\./), 'the text is still there');
  assert.equal(requests.length, 0);
});

test('reading aloud on this device needs no server and offers only a voice that fits the language', async () => {
  const spoken = [];
  let cancelled = 0;
  const synth = { getVoices: () => [{ lang: 'en-IN', name: 'Device India', localService: true }], speak: utterance => spoken.push(utterance),
    cancel: () => { cancelled += 1; }, addEventListener() {}, removeEventListener() {} };
  window.speechSynthesis = synth;
  window.SpeechSynthesisUtterance = class { constructor(text) { this.text = text; } };
  try {
    relax.script.narration = false;
    relax.open(testAccount.id, 'story', { story: 'lantern-fireflies' });
    await openRelax();
    const player = await resumeRelax('Bedtime stories');
    fireEvent.click(await player.findByRole('button', { name: 'Read this page aloud' }));
    assert.equal(spoken.length, 1);
    assert.match(spoken[0].text, /^The Lantern of Fireflies\n\nThe Lantern of Fireflies, part 1\./);
    assert.equal(spoken[0].lang, 'en-IN');
    fireEvent.click(player.getByRole('button', { name: 'Stop reading' }));
    assert.ok(cancelled >= 1);
    assert.equal(player.queryByRole('button', { name: /Listen to the whole story/ }), null, 'no server voice when none is set up');
    fireEvent.change(player.getByRole('combobox', { name: 'Read in' }), { target: { value: 'hindi' } });
    await player.findByText(/This device has no हिंदी \(Hindi\) voice of its own for reading aloud, and online voices aren't used\. The story stays here to read\./);
    assert.equal(relax.narrations.length, 0);
  } finally {
    delete window.speechSynthesis;
    delete window.SpeechSynthesisUtterance;
  }
});

test('online voices are never used to read aloud, and the story and its narration option stay', async () => {
  const spoken = [];
  window.speechSynthesis = { getVoices: () => [{ lang: 'en-IN', name: 'Online India', localService: false }, { lang: 'en-US', name: 'Online US', localService: false }],
    speak: utterance => spoken.push(utterance), cancel() {}, addEventListener() {}, removeEventListener() {} };
  window.SpeechSynthesisUtterance = class { constructor(text) { this.text = text; } };
  try {
    relax.open(testAccount.id, 'story', { story: 'lantern-fireflies' });
    await openRelax();
    const player = await resumeRelax('Bedtime stories');
    await player.findByText(/This device has no English voice of its own for reading aloud, and online voices aren't used\. You can read the story here or listen to the narration\./);
    assert.equal(player.queryByRole('button', { name: 'Read this page aloud' }), null);
    assert.ok(player.getByText(/The Lantern of Fireflies, part 1\./), 'the story is still here to read');
    assert.ok(player.getByRole('button', { name: /Listen to the whole story/ }), 'the narration option is still offered where it is set up');
    assert.equal(spoken.length, 0);
  } finally {
    delete window.speechSynthesis;
    delete window.SpeechSynthesisUtterance;
  }
});

test('device voices that load late are picked up, and an interrupted reading can be started again', async () => {
  const spoken = [];
  const listeners = new Set();
  let voices = [];
  window.speechSynthesis = { getVoices: () => voices, speak: utterance => spoken.push(utterance), cancel() {},
    addEventListener: (name, fn) => name === 'voiceschanged' && listeners.add(fn), removeEventListener: (name, fn) => listeners.delete(fn) };
  window.SpeechSynthesisUtterance = class { constructor(text) { this.text = text; } };
  try {
    relax.script.narration = false;
    relax.open(testAccount.id, 'story', { story: 'lantern-fireflies' });
    await openRelax();
    const player = await resumeRelax('Bedtime stories');
    await player.findByText(/This device has no English voice of its own/);
    voices = [{ lang: 'en-GB', name: 'Device UK', localService: true }];
    act(() => { for (const fn of listeners) fn(); });
    fireEvent.click(await player.findByRole('button', { name: 'Read this page aloud' }));
    assert.equal(spoken[0].voice.name, 'Device UK');
    assert.ok(player.getByRole('button', { name: 'Stop reading' }));
    act(() => spoken[0].onerror({ error: 'interrupted' }));
    fireEvent.click(await player.findByRole('button', { name: 'Read this page aloud' }));
    assert.equal(spoken.length, 2);
    act(() => spoken[1].onend());
    await player.findByRole('button', { name: 'Read this page aloud' });
    assert.equal(relax.narrations.length, 0);
  } finally {
    delete window.speechSynthesis;
    delete window.SpeechSynthesisUtterance;
  }
});

test('quiet conversation lives on this page only, with one turn ID per message that a retry reuses', async () => {
  const { library } = await openRelax();
  fireEvent.click(library.getByRole('button', { name: 'Start Quiet conversation' }));
  const dialog = within(await screen.findByRole('dialog', { name: 'Set up Quiet conversation' }));
  fireEvent.click(await dialog.findByRole('radio', { name: 'Meera' }));
  fireEvent.click(dialog.getByRole('button', { name: /Begin/ }));
  const player = within(await screen.findByRole('region', { name: 'Quiet conversation' }));
  assert.ok(player.getByText('Meera is here with you. Talk only if you want to; sitting quietly is fine too.'));
  assert.ok(player.getByText(/Nothing here is saved: no chat history, memories or saved details\. Reloading the page may lose this conversation\./));
  assert.equal(relax.talks.length, 0, 'nothing is said for you');
  const box = player.getByRole('textbox', { name: 'Message Meera' });
  fireEvent.change(box, { target: { value: 'Long day.' } });
  fireEvent.click(player.getByRole('button', { name: 'Send' }));
  await player.findByText('I hear you. (9 characters)');
  assert.match(relax.talks[0].body.turn_id, /^relax-[0-9a-f-]{36}$/);
  assert.deepEqual({ ...relax.talks[0].body, turn_id: 'id' }, { message: 'Long day.', turn_id: 'id', history: [] });

  relax.failNext('network');
  fireEvent.change(box, { target: { value: 'Thanks for staying.' } });
  fireEvent.click(player.getByRole('button', { name: 'Send' }));
  await player.findByText(/Couldn’t reach JoySide AI/);
  const failed = relax.requests.filter(request => request.path.endsWith('/talk')).at(-1).body;
  fireEvent.click(player.getByRole('button', { name: 'Try again' }));
  await player.findByText('I hear you. (19 characters)');
  const retried = relax.talks.at(-1).body;
  assert.equal(retried.turn_id, failed.turn_id, 'the retry is the same turn');
  assert.deepEqual(retried.history, [{ role: 'user', text: 'Long day.' }, { role: 'assistant', text: 'I hear you. (9 characters)' }]);
  assert.ok(Object.values({ ...localStorage }).every(value => !String(value).includes('Long day')), 'not kept in this browser either');
  assert.ok(relax.requests.every(request => !request.path.endsWith('/talk') || request.method === 'POST'));
  assert.ok(!relax.requests.some(request => request.method === 'PATCH'), 'the session is never sent the conversation');

  fireEvent.click(screen.getByRole('button', { name: 'Back to activities' }));
  const resumed = await resumeRelax('Quiet conversation');
  assert.equal(resumed.queryByText('Long day.'), null, 'gone once the page leaves it');
  assert.equal(requests.length, 0);
});

test('a gratitude reflection reaches a companion only after its exact words are shown and confirmed', async () => {
  relax.open(testAccount.id, 'gratitude', {}, { companion: 'meera' });
  await openRelax();
  const player = await resumeRelax('Gratitude reflections');
  assert.ok(player.getByText("Your reflection stays in this browser. It's sent to a companion only if you choose Share and confirm."));
  assert.equal(player.queryByRole('button', { name: 'Share with Meera' }), null, 'nothing to share yet');
  fireEvent.change(player.getByRole('textbox'), { target: { value: '  The tea my neighbour brought over.  ' } });
  fireEvent.click(player.getByRole('button', { name: 'Share with Meera' }));
  let confirm = within(player.getByRole('alertdialog', { name: 'Share with Meera?' }));
  assert.ok(confirm.getByText('The tea my neighbour brought over.'));
  fireEvent.click(confirm.getByRole('button', { name: "Don't share" }));
  assert.equal(relax.talks.length, 0);
  fireEvent.click(player.getByRole('button', { name: 'Share with Meera' }));
  confirm = within(player.getByRole('alertdialog', { name: 'Share with Meera?' }));
  fireEvent.click(confirm.getByRole('button', { name: 'Share it' }));
  await player.findByText('I hear you. (34 characters)');
  assert.equal(relax.talks.length, 1);
  assert.equal(relax.talks[0].body.message, 'The tea my neighbour brought over.');
  assert.equal(localStorage.getItem(`saathi_diary:${testAccount.id}`), null, 'sharing is not saving');
});

test('a local word costs nothing, and words written by the companion are asked for only with their own button', async () => {
  relax.open(testAccount.id, 'focus', { minutes: 25 }, { companion: 'meera' });
  await openRelax();
  await resumeRelax('Focus sessions');
  const card = within(screen.getByRole('region', { name: 'Companion' }));
  fireEvent.click(card.getByRole('button', { name: 'A word from Meera' }));
  await screen.findByText('A kind word from meera, number 1.');
  assert.equal(relax.talks.length, 0, 'the local line asks no model');
  assert.ok(card.getByText(/Written by Meera's AI just for now, using one chat message from your daily allowance/));
  fireEvent.click(card.getByRole('button', { name: 'Ask Meera for a few words' }));
  await card.findByText('You are doing fine. Take all the time you need.');
  assert.equal(relax.talks.length, 1);
  assert.equal(relax.talks[0].kind, 'words');
  assert.deepEqual(Object.keys(relax.talks[0].body), ['turn_id']);
  assert.equal(requests.length, 0);
});

test('Relax history is read only when asked for, shows only what the records hold, and deletes after confirmation', async () => {
  const finished = (activity, minutes, how) => {
    const s = relax.open(testAccount.id, activity);
    relax.advance(minutes * 60_000);
    relax.act(s.id, how);
    relax.advance(60_000);
    return s;
  };
  finished('breathing', 5, 'complete');
  finished('focus', 10, 'end');
  finished('study', 25, 'end');
  for (let i = 0; i < 19; i += 1) finished('gratitude', 2, 'finish');
  relax.open(testAccount.id, 'ambient');
  await openRelax();
  assert.equal(relaxAsked().some(asked => /stats|GET \/relax\/sessions\?/.test(asked)), false, 'the library reads no history by itself');

  const history = within(screen.getByRole('region', { name: 'Your Relax history' }));
  fireEvent.click(history.getByRole('button', { name: 'Show history' }));
  await history.findByText('Sessions completed');
  const stat = name => history.getByText(name).nextElementSibling.textContent;
  assert.deepEqual(['Sessions completed', 'Ended early', 'Focus time', 'Relaxation time'].map(stat), ['20', '2', '35 min', '5 min']);
  assert.ok(history.getByText(/last 365 days\. Records are deleted after 365 days/));
  assert.equal(history.getAllByRole('listitem').length, 20, 'the session still open is not a record');
  assert.match(history.getAllByRole('listitem')[19].textContent, /Study Together.*Ended early · 25 min focused · 1 round$/);

  fireEvent.click(history.getByRole('button', { name: 'Show older sessions' }));
  await waitFor(() => assert.equal(history.getAllByRole('listitem').length, 22));
  assert.equal(history.queryByRole('button', { name: 'Show older sessions' }), null);
  const breathing = history.getAllByRole('listitem')[21];
  assert.match(breathing.textContent, /Guided breathing.*Complete · 5 min$/);
  assert.match(history.getAllByRole('listitem')[20].textContent, /Focus sessions.*Ended early · 10 min$/);

  fireEvent.click(within(breathing).getByRole('button', { name: /^Delete the guided breathing record from / }));
  fireEvent.click(within(breathing).getByRole('button', { name: 'Keep' }));
  fireEvent.click(within(breathing).getByRole('button', { name: /^Delete the guided breathing record from / }));
  fireEvent.click(within(breathing).getByRole('button', { name: 'Delete' }));
  await waitFor(() => assert.equal(history.getAllByRole('listitem').length, 21));
  await waitFor(() => assert.equal(stat('Relaxation time'), '0 sec'));
  assert.equal(relax.requests.filter(request => request.method === 'DELETE').length, 1);

  fireEvent.click(history.getByRole('button', { name: 'Delete all history' }));
  const confirm = within(history.getByRole('alertdialog', { name: 'Delete all Relax history?' }));
  fireEvent.click(confirm.getByRole('button', { name: 'Keep my history' }));
  assert.equal(relax.requests.filter(request => request.method === 'DELETE').length, 1);
  fireEvent.click(history.getByRole('button', { name: 'Delete all history' }));
  fireEvent.click(within(history.getByRole('alertdialog')).getByRole('button', { name: 'Delete all' }));
  await history.findByText('No finished sessions yet.');
  assert.equal(stat('Sessions completed'), '0');
  assert.deepEqual(relax.sessions.map(s => s.status), ['running'], 'the open session is kept');
  assert.ok(screen.getByRole('button', { name: 'Resume' }));
});

const relaxStored = (account = testAccount.id) => JSON.parse(localStorage.getItem(`saathi_relax:${account}`) ?? '{}');
const storeIntentions = (intentions, account = testAccount.id) =>
  localStorage.setItem(`saathi_relax:${account}`, JSON.stringify({ ...relaxStored(account), intentions }));

test('a focus intention stays in this browser only while its session is open, and is never sent anywhere', async () => {
  const focus = relax.open(testAccount.id, 'focus', { minutes: 25 });
  let view = await openRelax();
  let player = await resumeRelax('Focus sessions');
  fireEvent.change(player.getByRole('textbox', { name: /What will you focus on/ }), { target: { value: 'Chapter 4 notes' } });
  await waitFor(() => assert.deepEqual(relaxStored().intentions, { [focus.id]: 'Chapter 4 notes' }));
  view.unmount();
  view = await openRelax();
  player = await resumeRelax('Focus sessions');
  assert.equal(player.getByRole('textbox', { name: /What will you focus on/ }).value, 'Chapter 4 notes', 'kept while the session is open');
  fireEvent.click(player.getByRole('button', { name: 'End session' }));
  fireEvent.click(within(player.getByRole('alertdialog', { name: 'End this session?' })).getByRole('button', { name: 'End session' }));
  await player.findByRole('heading', { name: 'Ended early' });
  assert.deepEqual(relaxStored().intentions, {}, 'forgotten as soon as the session ends');
  await pause(350);
  assert.deepEqual(relaxStored().intentions, {}, 'a save still waiting does not bring it back');
  assert.equal(JSON.stringify(relax.requests).includes('Chapter 4'), false);
  assert.equal(JSON.stringify(requests).includes('Chapter 4'), false);
});

test('a focus intention goes when its session completes or the server closed it, and stale ones are pruned on opening', async () => {
  const focus = relax.open(testAccount.id, 'focus', { minutes: 5 });
  relax.advance(5 * 60_000 - 1000);
  storeIntentions({ [focus.id]: 'Chapter 4', 'relax-finished-elsewhere': 'old goal' });
  storeIntentions({ 'relax-theirs': 'their goal' }, 'someone-else');
  await openRelax();
  await waitFor(() => assert.deepEqual(relaxStored().intentions, { [focus.id]: 'Chapter 4' }), 'only the open session’s is kept');
  assert.deepEqual(relaxStored('someone-else').intentions, { 'relax-theirs': 'their goal' }, 'another account’s is never touched');
  const player = await resumeRelax('Focus sessions');
  relax.advance(1000);
  await player.findByRole('heading', { name: 'Complete' }, { timeout: 4000 });
  assert.deepEqual(relaxStored().intentions, {});
  cleanup();

  const later = relax.open(testAccount.id, 'focus', { minutes: 5 });
  await openRelax();
  await screen.findByRole('button', { name: 'Resume' });
  storeIntentions({ [later.id]: 'Revise' });
  cleanup();
  relax.advance(10 * 60_000);
  await openRelax();
  await screen.findByText(/finished while you were away/);
  assert.equal(relax.view(later.id).finished, 'away');
  await waitFor(() => assert.deepEqual(relaxStored().intentions, {}), 'closed by the server while away, so forgotten');
  assert.deepEqual(relaxStored('someone-else').intentions, { 'relax-theirs': 'their goal' });
});

test('deleting Relax history removes the intentions of the deleted sessions and keeps the open one’s', async () => {
  const done = [];
  for (const minutes of [10, 15]) {
    const s = relax.open(testAccount.id, 'focus', { minutes });
    relax.advance(minutes * 60_000 / 2);
    relax.act(s.id, 'end');
    done.push(s);
  }
  const open = relax.open(testAccount.id, 'focus', { minutes: 25 });
  await openRelax();
  // As if another tab of this account still had these written down.
  storeIntentions({ [done[0].id]: 'first', [done[1].id]: 'second', [open.id]: 'current' });
  const history = within(screen.getByRole('region', { name: 'Your Relax history' }));
  fireEvent.click(history.getByRole('button', { name: 'Show history' }));
  await waitFor(() => assert.equal(history.getAllByRole('listitem').length, 2));
  const first = history.getAllByRole('listitem')[1];
  assert.match(first.textContent, /Focus sessions.*Ended early · 5 min$/, 'the oldest record');
  fireEvent.click(within(first).getByRole('button', { name: /^Delete the .* record from / }));
  fireEvent.click(within(first).getByRole('button', { name: 'Delete' }));
  await waitFor(() => assert.equal(history.getAllByRole('listitem').length, 1));
  assert.deepEqual(relaxStored().intentions, { [done[1].id]: 'second', [open.id]: 'current' });
  fireEvent.click(history.getByRole('button', { name: 'Delete all history' }));
  fireEvent.click(within(history.getByRole('alertdialog')).getByRole('button', { name: 'Delete all' }));
  await history.findByText('No finished sessions yet.');
  assert.deepEqual(relaxStored().intentions, { [open.id]: 'current' });
});

test('Relax Together keeps the motion choice for this account and follows device reduced motion', async () => {
  window.history.replaceState(null, '', '/relax-together');
  let view = render(React.createElement(App));
  let motion = await screen.findByRole('switch', { name: 'Reduce motion' });
  assert.equal(motion.checked, false);
  fireEvent.click(motion);
  assert.equal(screen.getByRole('main').dataset.reduceMotion, 'true');
  assert.equal(JSON.parse(localStorage.getItem(`saathi_preferences:${testAccount.id}`)).relaxReduceMotion, true);
  view.unmount();
  view = render(React.createElement(App));
  motion = await screen.findByRole('switch', { name: 'Reduce motion' });
  assert.equal(motion.checked, true);
  fireEvent.click(motion);
  view.unmount();
  systemReduceMotion = true;
  render(React.createElement(App));
  motion = await screen.findByRole('switch', { name: 'Reduce motion' });
  assert.equal(motion.checked, true);
  assert.equal(motion.disabled, true);
  assert.equal(screen.getByRole('main').dataset.reduceMotion, 'true');
  assert.equal(JSON.parse(localStorage.getItem(`saathi_preferences:${testAccount.id}`)).relaxReduceMotion, false);
});

test('chat replies keep their thread while another workspace screen is open', async () => {
  let reply;
  holdReply = { persona: 'aarav', promise: new Promise(resolve => { reply = resolve; }) };
  render(React.createElement(App));
  await enterChat();
  send('A message before leaving');
  await messages().findByRole('status', { name: 'Aarav is typing…' });
  visit('Home');
  assert.ok(screen.getByRole('button', { name: 'Open Aarav chat' }));
  reply();
  await waitFor(() => assert.equal(JSON.parse(localStorage.getItem(`saathi_chats:${testAccount.id}`))[0].unread, true));
  fireEvent.click(screen.getByRole('button', { name: 'Open Aarav chat' }));
  assert.ok(messages().getByText('I hear you. Tell me more.'));
  assert.equal(window.location.pathname, '/chats');
  assert.equal(JSON.parse(localStorage.getItem(`saathi_chats:${testAccount.id}`))[0].id, requests[0].conversation_id);
});

test('Home greets the signed-in user and opens the latest eligible chats and companion cards', async () => {
  window.history.replaceState(null, '', '/home');
  profiles.set(testAccount.id, { ...profile, preferred_name: 'Asha', age: 17 });
  const now = Date.now();
  seedChats([savedChat('maa', 'maa', 'The latest update', now), savedChat('legacy', 'friend', 'Aarav’s chat', now - 1000),
    savedChat('ananya', 'ananya', 'A note for Ananya', now - 2000), savedChat('papa', 'papa', 'An older chat', now - 3000),
    savedChat('partner', 'kiara', 'Age-restricted chat', now + 1000)]);
  render(React.createElement(App));
  await screen.findByRole('heading', { name: 'Your little corner of the world.' });
  assert.ok(screen.getByText(/Good (morning|afternoon|evening), Asha/));
  const recent = within(screen.getByRole('region', { name: 'Continue a conversation' }));
  await recent.findByRole('button', { name: 'Open Maa chat' });
  assert.deepEqual(recent.getAllByRole('button').map(button => button.getAttribute('aria-label')),
    ['Open Maa chat', 'Open Aarav chat', 'Open Ananya Didi chat']);
  assert.ok(recent.getByText('You: The latest update'));
  const cards = within(screen.getByRole('region', { name: 'Your companions' }));
  assert.equal(cards.queryByRole('button', { name: 'Chat with Kiara' }), null);
  fireEvent.click(recent.getByRole('button', { name: 'Open Aarav chat' }));
  assert.ok(messages().getByText('Aarav’s chat'));
  send('Continuing the saved thread');
  await messages().findByText('I hear you. Tell me more.');
  assert.equal(requests[0].conversation_id, 'legacy');
  visit('Home');
  fireEvent.click(screen.getByRole('button', { name: 'Chat with Meera' }));
  assert.ok(messages().getByText('Hello from Meera'));
  assert.equal(JSON.parse(localStorage.getItem(`saathi_chats:${testAccount.id}`)).length, 5);
});

test('the daily check-in offers five moods, saves locally per account, and can be cleared', async () => {
  window.history.replaceState(null, '', '/home');
  const legacyKey = `saathi_daily_mood:${testAccount.id}`;
  const key = `saathi_moods:${testAccount.id}`;
  const legacy = JSON.stringify({ day: '2000-01-01', mood: 'great' });
  localStorage.setItem(legacyKey, legacy);
  const first = render(React.createElement(App));
  let mood = within(await screen.findByRole('group', { name: 'Daily mood check-in' }));
  assert.equal(mood.getAllByRole('radio').length, 5);
  assert.equal(mood.getByRole('radio', { name: 'Great' }).checked, false, 'an old day’s mood isn’t today’s');
  assert.ok(screen.getByText('Your choice stays on this device.'));
  fireEvent.click(mood.getByRole('radio', { name: 'Good' }));
  assert.equal(mood.getByRole('radio', { name: 'Good' }).checked, true);
  const today = localDay(new Date());
  const saved = () => JSON.parse(localStorage.getItem(key)).checkins.map(item => [item.day, item.mood, item.source, item.recordedAt === null]);
  assert.deepEqual(saved(), [['2000-01-01', 'great', 'legacy-home', true], [today, 'good', 'home', false]],
    'the old value came into the history once, with no invented time, and today’s choice joined it');
  assert.equal(localStorage.getItem(legacyKey), legacy, 'the old value is only ever read');
  assert.ok(screen.getByText('Saved for today on this device.'));
  fireEvent.click(mood.getByRole('radio', { name: 'Tense' }));
  assert.deepEqual(saved().map(item => item[1]), ['great', 'tense'], 'choosing again changes today’s check-in');
  first.unmount();
  const second = render(React.createElement(App));
  mood = within(await screen.findByRole('group', { name: 'Daily mood check-in' }));
  assert.equal(mood.getByRole('radio', { name: 'Tense' }).checked, true);
  second.unmount();
  const account = currentAccount;
  currentAccount = { id: 'other-mood-account', email: 'other@example.invalid' };
  profiles.set(currentAccount.id, profile);
  const other = render(React.createElement(App));
  mood = within(await screen.findByRole('group', { name: 'Daily mood check-in' }));
  assert.ok(mood.getAllByRole('radio').every(option => !option.checked));
  assert.equal(localStorage.getItem(`saathi_moods:${currentAccount.id}`), null, 'another account starts with nothing');
  other.unmount();
  currentAccount = account;
  render(React.createElement(App));
  fireEvent.click(await screen.findByRole('button', { name: 'Clear mood' }));
  assert.ok(screen.getByText('Today’s mood was cleared.'));
  assert.deepEqual(saved(), [['2000-01-01', 'great', 'legacy-home', true]], 'clearing deletes today’s check-in only');
  assert.equal(localStorage.getItem(legacyKey), legacy);
  assert.equal(screen.queryByRole('button', { name: 'Clear mood' }), null);
  assert.equal(requests.length, 0);
});

test('Home keeps detailed check-ins when it clears, shows nothing as saved when storage refuses, and leaves unreadable moods alone', async () => {
  window.history.replaceState(null, '', '/home');
  const key = `saathi_moods:${testAccount.id}`;
  const today = localDay(new Date());
  const detailed = { id: 'detail', mood: 'calm', day: today, intensity: null, note: 'kept', recordedAt: new Date().toISOString(),
    timeZone: null, source: 'mood-insights', createdAt: 1, updatedAt: 1, version: 1 };
  localStorage.setItem(key, JSON.stringify({ format: 'saathi-moods', version: 1, storeId: 's', checkins: [detailed], removed: [] }));
  const view = render(React.createElement(App));
  let mood = within(await screen.findByRole('group', { name: 'Daily mood check-in' }));
  assert.ok(mood.getAllByRole('radio').every(option => !option.checked), 'a detailed check-in isn’t Home’s');
  assert.equal(screen.getByRole('link', { name: '1 check-in today in Mood Insights' }).getAttribute('href'), '/mood-insights');
  fireEvent.click(mood.getByRole('radio', { name: 'Low' }));
  fireEvent.click(screen.getByRole('button', { name: 'Clear mood' }));
  assert.deepEqual(JSON.parse(localStorage.getItem(key)).checkins, [detailed]);

  const restore = refuseStorage(key => key.startsWith('saathi_moods:'));
  try {
    fireEvent.click(mood.getByRole('radio', { name: 'Okay' }));
    assert.equal(mood.getByRole('radio', { name: 'Okay' }).checked, false, 'nothing is shown as chosen until it is saved');
    assert.ok(screen.getByText('Not saved. Your browser isn’t letting JoySide AI keep moods right now.'));
  } finally { restore(); }
  view.unmount();

  localStorage.setItem(key, '{not json');
  render(React.createElement(App));
  mood = within(await screen.findByRole('group', { name: 'Daily mood check-in' }));
  assert.ok(screen.getByText('Your saved moods on this device can’t be read, so nothing new is saved here.'));
  assert.equal(screen.getByRole('group', { name: 'Daily mood check-in' }).disabled, true);
  assert.equal(localStorage.getItem(key), '{not json');
  assert.equal(screen.getByRole('link', { name: 'Open Mood Insights' }).getAttribute('href'), '/mood-insights');
  assert.equal(requests.length, 0);
});

test('Home follows check-ins made in another tab and applies its own choice again if another tab’s write lost it', async () => {
  window.history.replaceState(null, '', '/home');
  const key = `saathi_moods:${testAccount.id}`;
  const today = localDay(new Date());
  render(React.createElement(App));
  const mood = within(await screen.findByRole('group', { name: 'Daily mood check-in' }));
  fireEvent.click(mood.getByRole('radio', { name: 'Low' }));
  const mine = localStorage.getItem(key);
  const stored = JSON.parse(mine);

  // Another tab, working from the value before this tab's choice, writes its own detailed check-in last.
  const stale = { ...stored, checkins: [{ id: 'elsewhere', mood: 'sad', day: today, intensity: 2, note: '', recordedAt: new Date().toISOString(),
    timeZone: null, source: 'mood-insights', createdAt: 2, updatedAt: 2, version: 1 }] };
  localStorage.setItem(key, JSON.stringify(stale));
  act(() => { window.dispatchEvent(new window.StorageEvent('storage', { key })); });
  const after = JSON.parse(localStorage.getItem(key)).checkins;
  assert.deepEqual(after.map(item => [item.id === 'elsewhere' ? 'elsewhere' : item.source, item.mood]), [['elsewhere', 'sad'], ['home', 'low']]);
  assert.equal(mood.getByRole('radio', { name: 'Low' }).checked, true);

  // Another tab changes today's quick check-in, and Home shows it.
  const changed = JSON.parse(localStorage.getItem(key));
  changed.checkins = changed.checkins.map(item => item.source === 'home' ? { ...item, mood: 'great', version: item.version + 1 } : item);
  localStorage.setItem(key, JSON.stringify(changed));
  act(() => { window.dispatchEvent(new window.StorageEvent('storage', { key })); });
  assert.equal(mood.getByRole('radio', { name: 'Great' }).checked, true);
  assert.equal(Boolean(screen.queryByRole('alert', { name: 'Check-ins changed in two tabs' })), false, 'a later change from elsewhere is not a clash');
  assert.equal(requests.length, 0);
});

// --- Mood Insights: Settings and the cloud mood history ---------------------------------------------
const moodsKeyOf = (account = testAccount) => `saathi_moods:${account.id}`;
const moodRecord = (id, fields = {}) => ({ id, mood: 'calm', day: localDay(new Date()), intensity: null, note: '', recordedAt: new Date().toISOString(),
  timeZone: null, source: 'mood-insights', createdAt: 1_766_000_000_000, updatedAt: 1_766_000_000_000, version: 1, ...fields });
const storeMoods = (checkins, account = testAccount) => localStorage.setItem(moodsKeyOf(account),
  JSON.stringify({ format: 'saathi-moods', version: 1, storeId: 'test-store', checkins, removed: [] }));
const storedMoods = (account = testAccount) => JSON.parse(localStorage.getItem(moodsKeyOf(account)) ?? 'null');
const moodPreferences = (values, account = testAccount) => localStorage.setItem(`saathi_preferences:${account.id}`, JSON.stringify(values));
const otherMoodDevice = (method, path, body) => moodCloud.handle(`http://localhost:8000${path}`, { method,
  headers: new Headers({ 'X-Saathi-Account': testAccount.id }), body: body && JSON.stringify(body) });

test('Settings shows the check-ins on this device, downloads them, and clears them only after confirming; the cloud asks nothing more when this server doesn’t offer it', async () => {
  const legacy = JSON.stringify({ day: '2000-01-01', mood: 'great' });
  localStorage.setItem(`saathi_daily_mood:${testAccount.id}`, legacy);
  localStorage.setItem(`saathi_moods_legacy:${testAccount.id}`, JSON.stringify({ imported: true, day: '2000-01-01', mood: 'great' }));
  storeMoods([moodRecord('home-today', { mood: 'good', source: 'home' }), moodRecord('detail', { intensity: 4, note: '  Exact note \n' }), { strange: true }]);
  await withDownloads(async files => {
    window.history.replaceState(null, '', '/settings?section=mood-insights');
    render(React.createElement(App));
    const device = within(await screen.findByRole('region', { name: 'Check-ins on this device' }));
    assert.ok(device.getByText('2 check-ins, and 1 record this version can’t show'));
    assert.equal(device.getByRole('link', { name: /Mood Insights/ }).getAttribute('href'), '/mood-insights');
    const cloud = within(screen.getByRole('region', { name: 'Cloud mood history' }));
    await cloud.findByText(/isn’t available on this server/);
    assert.equal(cloud.queryByRole('button', { name: 'Turn on the cloud mood history' }), null);

    fireEvent.click(device.getByRole('button', { name: 'Download' }));
    await device.findByText('Your download has started.');
    assert.match(files[0].name, /^joyside-ai-moods-\d{4}-\d{2}-\d{2}\.json$/);
    const backup = JSON.parse(await files[0].blob.text());
    assert.equal(backup.format, 'saathi-moods');
    assert.deepEqual(backup.checkins.map(item => [item.id, item.mood, item.intensity, item.note, item.source, item.storage]),
      [['home-today', 'good', null, '', 'home', 'device'], ['detail', 'calm', 4, '  Exact note \n', 'mood-insights', 'device']]);

    fireEvent.click(device.getByRole('button', { name: 'Clear check-ins' }));
    let dialog = within(screen.getByRole('dialog', { name: 'Clear the check-ins on this device?' }));
    assert.match(dialog.getByText(/permanently removes 2 check-ins and 1 record this version can’t show/).textContent, /aren’t affected/);
    fireEvent.click(dialog.getByRole('button', { name: 'Cancel' }));
    assert.equal(storedMoods().checkins.length, 3, 'cancelling changes nothing');
    fireEvent.click(device.getByRole('button', { name: 'Clear check-ins' }));
    dialog = within(screen.getByRole('dialog', { name: 'Clear the check-ins on this device?' }));
    fireEvent.click(dialog.getByRole('button', { name: 'Clear this device’s check-ins' }));
    await device.findByText('The check-ins on this device were cleared.');
    assert.deepEqual(storedMoods().checkins, []);
    assert.deepEqual(storedMoods().removed.map(marker => marker.id), ['home-today', 'detail'], 'cleared check-ins can’t come back from another tab');
    assert.equal(localStorage.getItem(`saathi_daily_mood:${testAccount.id}`), legacy, 'the old Home value is only ever read');
    assert.ok(device.getByText('0 check-ins'));
  });
  assert.deepEqual(moodCloud.asked(), ['GET /moods/settings']);
  assert.equal(requests.length, 0);
});

test('turning on the cloud mood history needs consent and uploads nothing, and only chosen check-ins are saved there, once', async () => {
  moodCloud.available = true;
  const calm = moodRecord('calm-one', { intensity: 3, note: '  Exact note ', weather: 'rain' });
  storeMoods([
    moodRecord('kept-here', { mood: 'sad' }),
    calm,
    moodRecord('long-note', { mood: 'anxious', note: 'x'.repeat(601) }),
    moodRecord('future-mood', { mood: 'serene' }),
  ]);
  window.history.replaceState(null, '', '/settings?section=mood-insights');
  render(React.createElement(App));
  const cloud = within(await screen.findByRole('region', { name: 'Cloud mood history' }));
  const turnOn = await cloud.findByRole('button', { name: 'Turn on the cloud mood history' });
  assert.equal(turnOn.disabled, true);
  assert.ok(cloud.getByText(/aren’t end-to-end encrypted/));
  assert.ok(cloud.getByText(/separate from the cloud journal/));
  fireEvent.click(cloud.getByRole('checkbox', { name: /I understand/ }));
  fireEvent.click(turnOn);
  await cloud.findByText(/Nothing was uploaded/);
  assert.deepEqual(moodCloud.asked(), ['GET /moods/settings', 'PUT /moods/settings']);
  assert.deepEqual(moodCloud.requests[1].body, { enabled: true, consent: true });
  assert.equal(moodCloud.checkins.length, 0);
  const preferences = JSON.parse(localStorage.getItem(`saathi_preferences:${testAccount.id}`));
  assert.deepEqual([preferences.moodCloud, preferences.diaryCloud], [true, false], 'the diary’s cloud choice is separate');
  assert.equal(cloud.getByRole('radio', { name: 'This device' }).checked, true, 'new check-ins stay on this device until the user chooses');

  function choose(...moods) {
    fireEvent.click(cloud.getByRole('button', { name: 'Choose check-ins…' }));
    const review = within(screen.getByRole('dialog', { name: 'Save check-ins to the cloud' }));
    for (const mood of moods) fireEvent.click(review.getByRole('checkbox', { name: new RegExp(`^${mood}`) }));
    return review;
  }
  let review = choose();
  assert.equal(review.getByRole('button', { name: 'Save to the cloud' }).disabled, true, 'nothing is chosen until the user chooses');
  assert.equal(review.getByRole('checkbox', { name: /^Anxious/ }).disabled, true);
  assert.ok(review.getByText(/longer than 600 characters/));
  assert.equal(review.getByRole('checkbox', { name: /^A mood this version doesn’t know/ }).disabled, true);
  assert.equal(review.queryByText(/Exact note/), null, 'note text isn’t shown in the list');
  fireEvent.click(review.getByRole('checkbox', { name: /^Calm/ }));
  assert.match(review.getByRole('status').textContent, /^1 check-in selected · \w{3} \d{1,2}, \d{4} · 1 with a note \(\d+ bytes\)$/);
  fireEvent.click(review.getByRole('button', { name: 'Save to the cloud' }));
  await cloud.findByText('Saved 1 check-in to your cloud mood history.');
  const sent = moodCloud.requests.at(-1);
  assert.equal(`${sent.method} ${sent.path}`, 'POST /moods/import');
  assert.deepEqual(sent.body.checkins, [{ client_id: 'calm-one', mood: 'calm', intensity: 3, note: '  Exact note ', day: calm.day,
    recorded_at: calm.recordedAt, time_zone: null, source: 'mood-insights', created_ms: calm.createdAt }], 'only known fields, exactly as kept');
  assert.deepEqual(moodCloud.checkins.map(item => [item.client_id, item.note]), [['calm-one', '  Exact note ']]);
  const kept = storedMoods().checkins;
  assert.equal(kept.length, 4, 'nothing was removed from this device');
  const saved = kept.find(item => item.id === 'calm-one');
  assert.equal(saved.weather, 'rain', 'fields this version doesn’t know stay on the device');
  assert.ok(Number.isFinite(saved.uploadedAt));

  review = choose('Calm');
  assert.ok(review.getByText(/saved to the cloud before/));
  fireEvent.click(review.getByRole('button', { name: 'Save to the cloud' }));
  await cloud.findByText('Nothing new was saved to the cloud.');
  assert.ok(cloud.getByText(/1 check-in was already there\./));
  assert.equal(moodCloud.checkins.length, 1, 'saving again is safe');
  assert.equal(requests.length, 0);
});

test('a day with a Home check-in here and another in the cloud keeps only the one the user chooses, and a deleted check-in is saved again only when asked', async () => {
  moodCloud.enable(testAccount.id);
  const today = localDay(new Date());
  const phone = moodCloud.seed(testAccount.id, { client_id: 'phone-home', mood: 'low', day: today, source: 'home', recorded_at: new Date().toISOString() });
  storeMoods([moodRecord('here-home', { mood: 'good', source: 'home' }), moodRecord('detail', { mood: 'happy' })]);
  moodPreferences({ moodCloud: true });
  window.history.replaceState(null, '', '/settings?section=mood-insights');
  render(React.createElement(App));
  const cloud = within(await screen.findByRole('region', { name: 'Cloud mood history' }));
  fireEvent.click(await cloud.findByRole('button', { name: 'Choose check-ins…' }));
  let review = within(screen.getByRole('dialog', { name: 'Save check-ins to the cloud' }));
  fireEvent.click(review.getByRole('checkbox', { name: /^Good/ }));
  fireEvent.click(review.getByRole('button', { name: 'Save to the cloud' }));
  await cloud.findByText(/1 day already has a Home check-in in the cloud/);
  const choices = within(cloud.getByRole('list', { name: 'Days with two Home check-ins' }));
  assert.match(choices.getByRole('listitem').textContent, /this device has Good, the cloud has Low/);
  assert.equal(moodCloud.checkins.filter(item => !item.deleted).length, 1, 'the cloud never holds two for a day');
  fireEvent.click(choices.getByRole('button', { name: 'Use this device’s' }));
  await cloud.findByText('This device’s check-in is now the day’s Home check-in in the cloud.');
  assert.ok(phone.deleted);
  assert.deepEqual(moodCloud.checkins.filter(item => !item.deleted).map(item => [item.client_id, item.mood, item.source]), [['here-home', 'good', 'home']]);
  assert.ok(Number.isFinite(storedMoods().checkins.find(item => item.id === 'here-home').uploadedAt), 'this device keeps its copy too');

  const detail = moodCloud.checkins.length;
  fireEvent.click(cloud.getByRole('button', { name: 'Choose check-ins…' }));
  review = within(screen.getByRole('dialog', { name: 'Save check-ins to the cloud' }));
  fireEvent.click(review.getByRole('checkbox', { name: /^Happy/ }));
  fireEvent.click(review.getByRole('button', { name: 'Save to the cloud' }));
  await cloud.findByText('Saved 1 check-in to your cloud mood history.');
  const happy = moodCloud.checkins[detail];
  await otherMoodDevice('DELETE', `/moods/checkins/${happy.id}?version=1&generation=1`);
  fireEvent.click(cloud.getByRole('button', { name: 'Choose check-ins…' }));
  review = within(screen.getByRole('dialog', { name: 'Save check-ins to the cloud' }));
  fireEvent.click(review.getByRole('checkbox', { name: /^Happy/ }));
  fireEvent.click(review.getByRole('button', { name: 'Save to the cloud' }));
  await cloud.findByText(/1 check-in was deleted from the cloud before, so it wasn’t saved again\./);
  assert.ok(happy.deleted, 'a stale upload can’t bring back a deleted check-in');
  fireEvent.click(cloud.getByRole('button', { name: 'Save it again' }));
  await cloud.findByText('Saved 1 check-in to your cloud mood history.');
  assert.deepEqual(moodCloud.requests.at(-1).body.revive, ['detail']);
  assert.equal(happy.deleted, false);
  assert.equal(requests.length, 0);
});

test('with the cloud shown, Home changes and clears today’s check-in where it is kept and saves a new one only once the cloud has it', async () => {
  moodCloud.enable(testAccount.id);
  const today = localDay(new Date());
  const phone = moodCloud.seed(testAccount.id, { client_id: 'phone-home', mood: 'okay', day: today, source: 'home', recorded_at: new Date(Date.now() - 60_000).toISOString() });
  moodPreferences({ moodCloud: true, moodNewCheckins: 'cloud' });
  window.history.replaceState(null, '', '/home');
  render(React.createElement(App));
  const mood = within(await screen.findByRole('group', { name: 'Daily mood check-in' }));
  await waitFor(() => assert.equal(mood.getByRole('radio', { name: 'Okay' }).checked, true));
  assert.ok(screen.getByText('Saved for today in your cloud mood history.'));
  assert.equal(moodCloud.requests.at(-1).body, null);
  const tomorrow = new Date();
  tomorrow.setDate(tomorrow.getDate() + 1);
  assert.deepEqual(moodCloud.requests.at(-1).query, { from: today, to: localDay(tomorrow), limit: '200' });

  const chosenBefore = phone.recorded_at;
  fireEvent.click(mood.getByRole('radio', { name: 'Great' }));
  await waitFor(() => assert.equal(mood.getByRole('radio', { name: 'Great' }).checked, true));
  assert.deepEqual([phone.mood, phone.version], ['great', 2]);
  const patch = moodCloud.requests.at(-1);
  assert.equal(`${patch.method} ${patch.path}`, `PATCH /moods/checkins/${phone.id}`);
  assert.ok(Date.parse(patch.body.recorded_at) > Date.parse(chosenBefore), 'choosing again takes the moment it was chosen');
  assert.equal(storedMoods()?.checkins.some(item => item.source === 'home') ?? false, false, 'nothing was copied to this device');

  fireEvent.click(screen.getByRole('button', { name: 'Clear mood' }));
  await screen.findByText('Today’s mood was cleared.');
  assert.ok(phone.deleted);
  assert.ok(mood.getAllByRole('radio').every(option => !option.checked));

  moodCloud.failNext('network');
  fireEvent.click(mood.getByRole('radio', { name: 'Low' }));
  await screen.findByText(/^Not saved\. You’re offline/);
  assert.ok(mood.getAllByRole('radio').every(option => !option.checked), 'nothing is shown as chosen until the cloud has it');
  assert.equal(storedMoods()?.checkins.some(item => item.source === 'home') ?? false, false, 'a failed cloud save isn’t kept on the device instead');

  fireEvent.click(mood.getByRole('radio', { name: 'Low' }));
  await waitFor(() => assert.equal(mood.getByRole('radio', { name: 'Low' }).checked, true));
  const created = moodCloud.checkins.filter(item => !item.deleted);
  assert.deepEqual(created.map(item => [item.mood, item.source, item.day, item.intensity, item.note]), [['low', 'home', today, null, '']]);
  assert.ok(screen.getByText('Saved for today in your cloud mood history.'));
  assert.equal(requests.length, 0);
});

test('Home asks which check-in to keep when today has one on this device and another in the cloud', async () => {
  moodCloud.enable(testAccount.id);
  const today = localDay(new Date());
  moodCloud.seed(testAccount.id, { client_id: 'phone-home', mood: 'low', day: today, source: 'home', recorded_at: new Date().toISOString() });
  storeMoods([moodRecord('here-home', { mood: 'good', source: 'home' })]);
  moodPreferences({ moodCloud: true });
  window.history.replaceState(null, '', '/home');
  render(React.createElement(App));
  const choice = within(await screen.findByRole('group', { name: 'Two check-ins for today' }));
  assert.match(choice.getByText(/Today has a Home check-in on this device/).textContent, /\(Good\).*\(Low\)/);
  const mood = within(screen.getByRole('group', { name: 'Daily mood check-in' }));
  assert.equal(mood.getByRole('radio', { name: 'Good' }).checked, true);
  fireEvent.click(choice.getByRole('button', { name: 'Keep the cloud’s' }));
  await screen.findByText('Kept the cloud’s check-in. This device’s was removed.');
  assert.deepEqual(storedMoods().checkins, []);
  assert.equal(mood.getByRole('radio', { name: 'Low' }).checked, true);
  assert.equal(screen.queryByRole('group', { name: 'Two check-ins for today' }), null);
  assert.equal(moodCloud.checkins.filter(item => !item.deleted).length, 1);
});

test('Home routes its six shortcuts and the featured game’s setup through the existing screens, and voice notes stay in Chats', async () => {
  window.history.replaceState(null, '', '/home');
  profiles.set(testAccount.id, { ...profile, age: 17 });
  render(React.createElement(App));
  await screen.findByRole('heading', { name: 'Your little corner of the world.' });
  assert.ok(screen.getByRole('heading', { name: 'Today’s reflection' }));
  const activities = within(screen.getByRole('region', { name: 'Make some time for you' }));
  assert.deepEqual(activities.getAllByRole('link').map(link => link.getAttribute('href')),
    ['/play-together', '/group-chats', '/my-diary', '/mood-insights', '/memory-lane', '/relax-together']);
  assert.equal(activities.queryAllByText('Preview').length, 0, 'every shortcut opens a working screen, so nothing here is a preview');
  assert.equal(activities.queryByRole('link', { name: /Voice conversations/ }), null);
  const play = activities.getByRole('link', { name: /Play together/ });
  assert.ok(within(play).getByText('Ludo, chess, quizzes and more'));
  fireEvent.click(activities.getByRole('link', { name: /Write in your diary/ }));
  assert.equal(window.location.pathname, '/my-diary');
  assert.ok(screen.getByRole('heading', { name: 'My Diary' }));
  visit('Home');
  const featured = within(screen.getByRole('region', { name: / with (a companion|companions)$/ }));
  const setUp = featured.getByRole('link', { name: /^Set up / });
  const name = setUp.textContent.replace('Set up ', '').trim();
  assert.notEqual(name, 'Love Talk', 'Love Talk is never featured for someone under 18');
  assert.equal(setUp.getAttribute('href'), `/play-together?game=${encodeURIComponent(gameIdByName(name))}`);
  fireEvent.click(setUp);
  assert.ok(await screen.findByRole('dialog', { name: `Set up ${name}` }));
  assert.equal(window.location.pathname, '/play-together');
  assert.equal(window.location.search, '', 'the request leaves the address once the setup is open');
  assert.equal(games.state.matches.size, 0, 'opening the setup starts no match');
  visit('Home');
  fireEvent.click(screen.getByRole('link', { name: 'Open chats' }));
  assert.equal(window.location.pathname, '/chats');
  await enterChat();
  assert.ok(screen.getByRole('button', { name: 'Record a voice message' }));
});

// Home's summaries (docs/HOME_DASHBOARD.md): favourites, the two privacy choices, saved activities and groups,
// the request budget and cache, partial failures and account switches.
const preferencesKey = () => `saathi_preferences:${currentAccount.id}`;
const storedPreferences = () => JSON.parse(localStorage.getItem(preferencesKey()) ?? '{}');
const tellOtherTab = (key, value) => {
  const newValue = JSON.stringify(value);
  localStorage.setItem(key, newValue);
  window.dispatchEvent(new window.StorageEvent('storage', { key, newValue }));
};
const atHome = () => screen.findByRole('heading', { name: 'Your little corner of the world.' });
const homeRegion = name => within(screen.getByRole('region', { name }));
const apiPath = url => { const address = new URL(url); return `${address.pathname}${address.search}`; };

async function homeRequests(work) {
  const sent = [];
  const original = globalThis.fetch;
  globalThis.fetch = (url, options = {}) => { sent.push(`${options.method ?? 'GET'} ${apiPath(url)}`); return original(url, options); };
  try { await work(); } finally { globalThis.fetch = original; }
  return sent;
}

// Home's own requests have all been answered.
async function homeSettled() {
  await waitFor(() => {
    assert.ok(games.state.calls.some(call => call.path === '/matches'));
    assert.ok(groups.requests.some(request => request.path === '/groups'));
    assert.ok(relax.requests.some(request => request.path === '/relax/sessions/current'));
    assert.ok(relax.requests.some(request => request.path === '/relax/sessions'));
  });
  await pause(20);
}

function homeScrapbook(records) {
  localStorage.setItem(scrapbookKey(), JSON.stringify({ format: 'saathi-scrapbook', version: 1, storeId: 's', removed: [],
    records: records.map(record => ({ createdAt: 1, updatedAt: 1, version: 1, ...record })) }));
}

test('favourites chosen in Settings come first on Home, survive a reload, and follow another tab without a stale tab undoing them', async () => {
  window.history.replaceState(null, '', '/settings?section=companions');
  const first = render(React.createElement(App));
  const choices = within(await screen.findByRole('group', { name: 'Favourite companions' }));
  const meera = await choices.findByRole('button', { name: 'Meera' });
  assert.equal(meera.getAttribute('aria-pressed'), 'false', 'nothing is a favourite until the user chooses it');
  fireEvent.click(meera);
  fireEvent.click(choices.getByRole('button', { name: 'Maa' }));
  assert.equal(meera.getAttribute('aria-pressed'), 'true');
  assert.deepEqual(storedPreferences().favourites, ['meera', 'maa']);
  visit('Home');
  const order = () => homeRegion('Your companions').getAllByRole('button', { name: /^Chat with / }).map(button => button.getAttribute('aria-label'));
  assert.deepEqual(order().slice(0, 2), ['Chat with Meera', 'Chat with Maa']);
  assert.equal(homeRegion('Your companions').getAllByText('Favourite').length, 2);
  assert.equal(new Set(order()).size, order().length, 'each companion once');
  first.unmount();
  render(React.createElement(App));
  await atHome();
  await waitFor(() => assert.deepEqual(order().slice(0, 2), ['Chat with Meera', 'Chat with Maa']));
  tellOtherTab(preferencesKey(), { ...storedPreferences(), favourites: ['maa'] });
  await waitFor(() => assert.equal(order()[0], 'Chat with Maa'));
  assert.equal(homeRegion('Your companions').getAllByText('Favourite').length, 1);
  // Another tab's newer choice that this tab hasn't heard about yet survives this tab saving something else.
  localStorage.setItem(preferencesKey(), JSON.stringify({ ...storedPreferences(), favourites: ['papa'] }));
  fireEvent.click(screen.getByRole('link', { name: 'Choose what Home shows' }));
  fireEvent.click(await screen.findByRole('switch', { name: 'Conversation previews on Home' }));
  assert.equal(storedPreferences().homeChatPreviews, false);
  assert.deepEqual(storedPreferences().favourites, ['papa']);
});

test('a favourite that is no longer available stays listed in Settings until removed, and never shows on Home', async () => {
  profiles.set(testAccount.id, { ...profile, age: 17 });
  localStorage.setItem(`saathi_preferences:${testAccount.id}`, JSON.stringify({ favourites: ['kiara', 'friend', 'not-a-companion'] }));
  window.history.replaceState(null, '', '/home');
  render(React.createElement(App));
  await atHome();
  await waitFor(() => assert.equal(homeRegion('Your companions').getAllByRole('button', { name: /^Chat with / })[0].getAttribute('aria-label'), 'Chat with Aarav'));
  assert.equal(screen.queryByRole('button', { name: 'Chat with Kiara' }), null);
  assert.equal(homeRegion('Your companions').getAllByText('Favourite').length, 1, 'a legacy alias counts as its companion');
  window.history.replaceState(null, '', '/settings?section=companions');
  visit('Settings');
  visitSetting('Companions');
  const choices = within(await screen.findByRole('group', { name: 'Favourite companions' }));
  assert.equal(choices.getByRole('button', { name: 'Aarav' }).getAttribute('aria-pressed'), 'true');
  assert.ok(choices.getByText('Kiara isn’t available to your profile right now.'));
  fireEvent.click(choices.getByRole('button', { name: 'Remove Kiara from favourites' }));
  fireEvent.click(choices.getByRole('button', { name: 'Remove the unavailable favourite' }));
  assert.deepEqual(storedPreferences().favourites, ['aarav']);
});

test('Home’s privacy choices apply at once, here and from another tab, and diary writing never shows', async () => {
  const now = Date.now();
  seedChats([{ id: 'maa', personaKey: 'maa', updatedAt: now, messages: [{ id: 'm1', from: 'me', text: 'A private update', createdAt: now }] }]);
  const tomorrow = localDay(new Date(now + 86_400_000));
  homeScrapbook([
    { id: 'interview', type: 'event', title: 'Interview at the bank', description: 'Private notes', date: tomorrow, time: null, timeZone: null,
      category: 'interview', companion: null, status: 'upcoming' },
    { id: 'run', type: 'goal', title: 'Run 5 km', description: 'Why it matters to me', targetDate: null, status: 'in_progress', completedAt: null },
  ]);
  localStorage.setItem(`saathi_diary:${testAccount.id}`, JSON.stringify([{ id: 'd1', title: 'Secret title', body: 'Secret diary writing', day: localDay(new Date()), updatedAt: 1 }]));
  window.history.replaceState(null, '', '/home');
  render(React.createElement(App));
  await atHome();
  assert.ok(await homeRegion('Continue a conversation').findByText('You: A private update'), 'previews are on by default');
  const plans = homeRegion('Plans and notes');
  assert.ok(plans.getByText('1 upcoming event'));
  assert.ok(plans.getByText('1 active goal'));
  assert.equal(plans.queryByText(/Interview at the bank|Run 5 km/), null, 'Memory Lane titles are off by default');
  assert.ok(plans.getByText('You wrote today.'));
  assert.equal(screen.queryByText(/Secret|Private notes|Why it matters/), null);
  fireEvent.click(plans.getByRole('link', { name: 'Choose what Home shows' }));
  assert.equal(window.location.search, '?section=privacy');
  fireEvent.click(await screen.findByRole('switch', { name: 'Conversation previews on Home' }));
  fireEvent.click(screen.getByRole('switch', { name: 'Memory Lane details on Home' }));
  visit('Home');
  const recent = homeRegion('Continue a conversation');
  assert.ok(recent.getByText('Last message from you'));
  assert.equal(recent.queryByText(/A private update/), null);
  const shown = homeRegion('Plans and notes');
  assert.ok(within(shown.getByRole('link', { name: /Interview at the bank/ })).getByText(/Tomorrow/));
  assert.equal(shown.getByRole('link', { name: /Interview at the bank/ }).getAttribute('href'), '/memory-lane?item=interview');
  assert.ok(shown.getByText('In progress'));
  assert.equal(screen.queryByText(/Private notes|Why it matters|Secret/), null, 'descriptions and diary text never show');
  tellOtherTab(preferencesKey(), { ...storedPreferences(), homeChatPreviews: true, homeScrapbookDetails: false });
  await waitFor(() => assert.ok(homeRegion('Continue a conversation').getByText('You: A private update')));
  assert.equal(homeRegion('Plans and notes').queryByText(/Interview at the bank/), null);
});

test('Home lists existing groups without making the preset rooms, and a group link opens that room or says it is gone', async () => {
  window.history.replaceState(null, '', '/home');
  const first = render(React.createElement(App));
  await atHome();
  await homeSettled();
  assert.deepEqual(groups.requests.map(request => [request.method, request.path, request.query.presets]), [['GET', '/groups', 'false']]);
  assert.equal(groups.groups.length, 0, 'visiting Home makes no rooms');
  assert.equal(screen.queryByRole('heading', { name: 'Recent groups' }), null);
  visit('Group Chats');
  await waitFor(() => assert.equal(groups.groups.length, 4, 'Group Chats still makes its preset rooms'));
  const career = groups.byTemplate('career');
  const friends = groups.byTemplate('friends');
  const say = (group, companion, text) => {
    group.last_seq += 1;
    const at = new Date(Date.now() + group.last_seq * 1000).toISOString();
    groups.messages.get(group.id).push({ id: `${group.id}-${group.last_seq}`, seq: group.last_seq, sender: 'companion', companion, text, mentions: [],
      not_asked: [], turn_id: null, reply_to: null, status: null, failure: null, crisis: false, created_at: at });
    group.last_message_at = at;
  };
  say(career, 'kabir', 'A private career line');
  say(friends, 'meera', 'A private friends line');
  friends.last_message_at = new Date(Date.now() + 60_000).toISOString();
  visit('Home');
  const pickUp = within(await screen.findByRole('region', { name: 'Pick up where you left off' }));
  const rooms = within(await pickUp.findByRole('group', { name: 'Recent groups' }));
  assert.deepEqual(rooms.getAllByRole('link', { name: /^Open / }).map(link => link.getAttribute('aria-label')), ['Open Best Friends', 'Open Career Guidance']);
  const room = rooms.getByRole('link', { name: 'Open Career Guidance' });
  assert.equal(room.getAttribute('href'), `/group-chats?group=${career.id}`);
  assert.ok(within(room).getByText('Arjun Bhaiya and Kabir'));
  assert.ok(within(room).getByText(/unread/));
  assert.equal(screen.queryByText(/A private (career|friends) line/), null, 'no line of a group conversation shows on Home');
  assert.equal(groups.groups.length, 4);
  fireEvent.click(room);
  assert.ok(await screen.findByRole('heading', { name: 'Career Guidance', level: 2 }), 'the room linked, not the most recent one');
  await waitFor(() => assert.equal(window.location.search, ''));
  first.unmount();
  window.history.replaceState(null, '', '/group-chats?group=group-that-was-deleted');
  render(React.createElement(App));
  assert.ok(await screen.findByText('This group no longer exists. It may have been deleted.'));
  assert.equal(window.location.search, '');
});

test('Pick up where you left off resumes the exact match and Relax Together session and starts nothing', async () => {
  const match = games.create({ companion: 'aarav', difficulty: 'easy', first: 'human' });
  const finished = relax.open(testAccount.id, 'focus', { minutes: 25 });
  relax.advance(25 * 60_000);
  relax.act(finished.id, 'complete');
  const paused = relax.open(testAccount.id, 'focus', { minutes: 25 }, { companion: 'meera' });
  relax.act(paused.id, 'pause');
  window.history.replaceState(null, '', '/home');
  render(React.createElement(App));
  await atHome();
  const pickUp = within(await screen.findByRole('region', { name: 'Pick up where you left off' }));
  const game = await pickUp.findByRole('link', { name: 'Resume Tic-Tac-Toe with Aarav' });
  assert.equal(game.getAttribute('href'), `/play-together?match=${match.id}`);
  const session = pickUp.getByRole('link', { name: 'Resume Focus session' });
  assert.equal(session.getAttribute('href'), '/relax-together');
  assert.ok(within(session).getByText('Paused · with Meera'));
  assert.ok(pickUp.getByText(/^Last finished: Focus session · 25 min recorded · /));
  fireEvent.click(game);
  assert.ok(await screen.findByRole('group', { name: 'Tic-Tac-Toe board, 3 by 3' }));
  assert.equal(window.location.search, `?match=${match.id}`);
  assert.equal(games.state.matches.size, 1, 'resuming made no new match');
  visit('Home');
  fireEvent.click(await screen.findByRole('link', { name: 'Resume Focus session' }));
  assert.equal(window.location.pathname, '/relax-together');
  assert.ok(await screen.findByRole('button', { name: 'Resume' }));
  assert.equal(relax.requests.filter(request => request.method !== 'GET').length, 0, 'nothing was started, resumed or created');
  assert.equal(relax.sessions.length, 2);
});

test('Home shows a message still sending, one that failed and an unread reply, names a voice note once, and opens the thread it shows', async () => {
  let reply;
  const now = Date.now();
  seedChats([
    { id: 'maa', personaKey: 'maa', updatedAt: now - 2000, messages: [{ id: 'v1', from: 'me', text: 'Voice note', voice: true, status: 'failed',
      turnId: 'turn-v1', failure: { text: 'This message wasn’t sent.', retryable: true }, createdAt: now - 2000 }] },
    { id: 'meera-older', personaKey: 'meera', updatedAt: now - 9000, messages: [{ id: 'o1', from: 'me', text: 'An older thread', createdAt: now - 9000 }] },
    { id: 'meera', personaKey: 'meera', updatedAt: now - 3000, unread: true, messages: [{ id: 'q1', from: 'me', text: 'How was your day?', createdAt: now - 4000 },
      { id: 'r1', from: 'bot', text: 'A lovely reply', createdAt: now - 3000 }] },
  ]);
  holdReply = { persona: 'aarav', promise: new Promise(resolve => { reply = resolve; }) };
  render(React.createElement(App));
  await enterChat();
  send('Still on its way');
  await messages().findByRole('status', { name: 'Aarav is typing…' });
  visit('Home');
  const recent = homeRegion('Continue a conversation');
  const aarav = recent.getByRole('button', { name: 'Open Aarav chat' });
  assert.ok(within(aarav).getByText('Sending…'));
  const maa = recent.getByRole('button', { name: 'Open Maa chat' });
  assert.ok(within(maa).getByText('Not sent'));
  assert.equal(maa.textContent.match(/Voice note/g).length, 1, 'the label isn’t repeated as its text');
  const meera = recent.getByRole('button', { name: 'Open Meera chat' });
  assert.ok(within(meera).getByText('Unread reply'));
  assert.ok(within(meera).getByText('A lovely reply'));
  assert.equal(within(aarav).queryByText('Unread reply'), null);
  reply();
  // A boolean, so a retry that fails doesn't make assert describe a whole DOM element.
  await waitFor(() => assert.equal(Boolean(within(recent.getByRole('button', { name: 'Open Aarav chat' })).queryByText('Sending…')), false));
  assert.ok(within(recent.getByRole('button', { name: 'Open Aarav chat' })).getByText('Unread reply'), 'a reply that came while away is new');
  fireEvent.click(recent.getByRole('button', { name: 'Open Meera chat' }));
  assert.ok(messages().getByText('A lovely reply'), 'the thread Home previewed');
  assert.equal(messages().queryByText('An older thread'), null);
  visit('Home');
  assert.equal(within(homeRegion('Continue a conversation').getByRole('button', { name: 'Open Meera chat' })).queryByText('Unread reply'), null);
});

test('Home sends only GET requests for its summaries, uploads nothing local, asks no model, and a quick return asks for nothing again', async () => {
  homeScrapbook([{ id: 'goal', type: 'goal', title: 'Read more', description: '', targetDate: null, status: 'not_started', completedAt: null }]);
  localStorage.setItem(`saathi_diary:${testAccount.id}`, JSON.stringify([{ id: 'd1', title: 'Local', body: 'Kept here', day: '2026-01-02', updatedAt: 1 }]));
  localStorage.setItem(`saathi_moods:${testAccount.id}`, JSON.stringify([{ id: 'c1', day: '2026-01-02', mood: 'good', intensity: null, note: 'A note', source: 'mood-insights', createdAt: 1 }]));
  const stored = { scrapbook: localStorage.getItem(scrapbookKey()), diary: localStorage.getItem(`saathi_diary:${testAccount.id}`) };
  window.history.replaceState(null, '', '/home');
  const sent = await homeRequests(async () => {
    render(React.createElement(App));
    await atHome();
    await homeSettled();
  });
  assert.deepEqual([...sent].sort(), ['GET /auth/me', 'GET /games/matches?view=saved&limit=5', 'GET /groups?presets=false', 'GET /personas',
    'GET /profile', 'GET /relax/sessions/current', 'GET /relax/sessions?limit=5'].sort());
  assert.equal(requests.length, 0, 'no chat or model request');
  assert.ok(homeRegion('Plans and notes').getByText(/^Last entry on this device: /), 'without the cloud journal, the date is this device’s');
  assert.deepEqual({ scrapbook: localStorage.getItem(scrapbookKey()), diary: localStorage.getItem(`saathi_diary:${testAccount.id}`) }, stored, 'Home writes nothing');
  const again = await homeRequests(async () => {
    visit('Chats');
    visit('Home');
    await atHome();
    await pause(20);
  });
  assert.deepEqual(again, [], 'within a minute, Home uses what it already has');
  const afterGames = await homeRequests(async () => {
    visit('Play Together');
    await screen.findByRole('heading', { name: 'All games' });
    await pause(20);
    games.create({ companion: 'meera', difficulty: 'easy', first: 'human' });
    visit('Home');
    await screen.findByRole('link', { name: 'Resume Tic-Tac-Toe with Meera' });
  });
  assert.equal(afterGames.filter(request => request === 'GET /games/matches?view=saved&limit=5').length, 2,
    'Play Together’s own list, then Home asks again after Play Together was open');
  assert.equal(afterGames.some(request => /\/(groups|relax)/.test(request)), false, 'the other sections are still fresh');
});

test('with the cloud journal shown on this device, Home reads only that month’s day counts; otherwise it asks nothing of it', async () => {
  diary.available = true;
  const today = localDay(new Date());
  diary.seed(testAccount.id, { client_id: 'c1', title: 'Cloud', body: 'Cloud words', day: today });
  window.history.replaceState(null, '', '/home');
  const off = render(React.createElement(App));
  await atHome();
  await homeSettled();
  assert.equal(diary.requests.length, 0, 'the cloud journal isn’t shown here, so Home asks nothing of it');
  assert.ok(homeRegion('Plans and notes').getByText('No entries on this device yet.'));
  off.unmount();
  localStorage.setItem(`saathi_preferences:${testAccount.id}`, JSON.stringify({ diaryCloud: true }));
  render(React.createElement(App));
  await atHome();
  assert.ok(await homeRegion('Plans and notes').findByText('You wrote today.'));
  assert.deepEqual(diary.requests.map(request => [request.method, request.path, request.query]), [['GET', '/diary/calendar', { month: today.slice(0, 7) }]]);
  assert.equal(screen.queryByText(/Cloud words/), null);
});

test('Home’s diary line never presents the cloud journal’s current month as its whole history', async () => {
  diary.available = true;
  const today = localDay(new Date());
  const [year, month] = today.split('-').map(Number);
  const earlier = (back, day) => { const date = new Date(year, month - 1 - back, day); return localDay(date); };
  // An entry from an earlier month in the cloud, which this month's counts can't show, and an older one on the device.
  diary.seed(testAccount.id, { client_id: 'c-old', title: 'Cloud', body: 'Cloud words', day: earlier(1, 10) });
  localStorage.setItem(`saathi_diary:${testAccount.id}`, JSON.stringify([{ id: 'd1', title: 'Local', body: 'Kept here', day: earlier(2, 3), updatedAt: 1 }]));
  localStorage.setItem(`saathi_preferences:${testAccount.id}`, JSON.stringify({ diaryCloud: true }));
  window.history.replaceState(null, '', '/home');
  const first = render(React.createElement(App));
  await atHome();
  const plans = homeRegion('Plans and notes');
  assert.ok(await plans.findByText(/^Nothing written this month\. Last entry on this device: /));
  assert.equal(Boolean(plans.queryByText(/^Last entry: /)), false, 'never a lifetime "Last entry" from one month of counts');
  first.unmount();
  if (Number(today.slice(8)) > 1) {
    // An entry this month, before today: the month's counts are complete, so this is the latest anywhere.
    diary.seed(testAccount.id, { client_id: 'c-month', title: 'Cloud', body: 'Cloud words', day: `${today.slice(0, 8)}01` });
    render(React.createElement(App));
    await atHome();
    assert.ok(await homeRegion('Plans and notes').findByText(/^Last entry: /));
  }
  assert.equal(diary.requests.every(request => request.method === 'GET' && request.path === '/diary/calendar'), true);
  assert.equal(Boolean(screen.queryByText(/Cloud words|Kept here/)), false);
});

// main.jsx renders under StrictMode, which runs every effect's cleanup once and mounts again with the same state, so
// the account's cache must still answer afterwards.
test('Home’s summaries load under StrictMode, whose second mount keeps the same cache', async () => {
  games.create({ companion: 'aarav', difficulty: 'easy', first: 'human' });
  relax.act(relax.open(testAccount.id, 'breathing').id, 'pause');
  window.history.replaceState(null, '', '/home');
  render(React.createElement(React.StrictMode, null, React.createElement(App)));
  await atHome();
  const pickUp = within(await screen.findByRole('region', { name: 'Pick up where you left off' }));
  assert.ok(await pickUp.findByRole('link', { name: 'Resume Tic-Tac-Toe with Aarav' }));
  assert.ok(pickUp.getByRole('link', { name: 'Resume Guided breathing' }));
  assert.equal(Boolean(screen.queryByText(/Loading|couldn’t be loaded/)), false);
  visit('Chats');
  visit('Home');
  assert.ok(await screen.findByRole('link', { name: 'Resume Tic-Tac-Toe with Aarav' }), 'the cache still answers after a return');
  assert.equal(games.state.matches.size, 1);
});

test('a Home section that fails says so with its own Try again, never as nothing to show, while the others still load', async () => {
  games.create({ companion: 'aarav', difficulty: 'easy', first: 'human' });
  relax.act(relax.open(testAccount.id, 'breathing').id, 'pause');
  games.state.failures.push('network');
  window.history.replaceState(null, '', '/home');
  render(React.createElement(App));
  await atHome();
  const pickUp = within(await screen.findByRole('region', { name: 'Pick up where you left off' }));
  assert.ok(await pickUp.findByText('You’re offline, so your saved games couldn’t be loaded.'));
  assert.ok(pickUp.getByRole('link', { name: 'Resume Guided breathing' }), 'the Relax session still shows');
  fireEvent.click(pickUp.getByRole('button', { name: 'Try again' }));
  assert.ok(await pickUp.findByRole('link', { name: 'Resume Tic-Tac-Toe with Aarav' }));
  assert.equal(pickUp.queryByText(/couldn’t be loaded/), null);
});

test('switching accounts drops the previous account’s Home summaries, even an answer still on its way', async () => {
  const match = games.create({ companion: 'aarav', difficulty: 'easy', first: 'human' });
  let release;
  games.state.hold = { path: '/matches', promise: new Promise(resolve => { release = resolve; }) };
  window.history.replaceState(null, '', '/home');
  render(React.createElement(App));
  await atHome();
  await waitFor(() => assert.equal(games.state.calls.filter(call => call.path === '/matches').length, 1));
  games.state.hold = null;
  games.state.matches.delete(match.id);
  const other = { id: 'supabase:home-other', email: 'home-other@example.invalid' };
  profiles.set(other.id, { ...profile, preferred_name: 'Other' });
  currentAccount = other;
  window.dispatchEvent(new window.Event('saathi-session-changed'));
  await screen.findByText(/Good (morning|afternoon|evening), Other/);
  window.history.replaceState(null, '', '/home');
  window.dispatchEvent(new window.PopStateEvent('popstate'));
  await atHome();
  await waitFor(() => assert.equal(games.state.calls.filter(call => call.path === '/matches').at(-1).account, other.id));
  games.state.matches.set(match.id, match);
  release();
  await pause(30);
  assert.equal(screen.queryByRole('link', { name: /Resume Tic-Tac-Toe/ }), null, 'the first account’s late answer is dropped');
  assert.equal(screen.queryByRole('region', { name: 'Pick up where you left off' }), null);
});

test('links Home makes that no longer match anything are ignored and cleaned from the address', async () => {
  window.history.replaceState(null, '', '/play-together?game=no-such-game');
  render(React.createElement(App));
  assert.ok(await screen.findByRole('heading', { name: 'All games' }));
  await waitFor(() => assert.equal(window.location.search, ''));
  assert.equal(screen.queryByRole('dialog'), null);
  assert.equal(games.state.matches.size, 0);
});

test('the companion panel and Play shortcut preserve context and return to the selected saved thread', async () => {
  seedChats([savedChat('recent', 'aarav', 'Latest thread'),
    savedChat('older', 'friend', 'The earlier thread', Date.now() - 10000)]);
  render(React.createElement(App));
  await screen.findByRole('heading', { name: 'Aarav', exact: true });
  fireEvent.change(screen.getByRole('combobox', { name: 'Conversation' }), { target: { value: 'older' } });
  fireEvent.click(screen.getByRole('button', { name: 'About this companion' }));
  const panel = within(await screen.findByRole('dialog', { name: 'Companion info' }));
  assert.ok(panel.getByRole('heading', { name: 'Aarav' }));
  assert.ok(panel.getByText(/Male Friend · AI companion/));
  assert.ok(panel.getByText(/likes keeping conversation easy/));
  fireEvent.click(panel.getByRole('button', { name: 'Close dialog' }));
  const play = screen.getByRole('link', { name: 'Play games with Aarav' });
  assert.equal(play.getAttribute('href'), '/play-together?companion=aarav');
  fireEvent.click(play);
  assert.equal(window.location.search, '?companion=aarav');
  assert.ok(screen.getByText('Unwind with a game and a companion of your choice.', { exact: true }));
  assert.ok(screen.getByText('Game ideas with', { exact: false }));
  fireEvent.click(screen.getByRole('button', { name: 'Play Now' }));
  const setup = within(await screen.findByRole('dialog', { name: 'Set up Ludo' }));
  assert.equal(setup.getByRole('radio', { name: 'Aarav' }).checked, true);
  fireEvent.click(setup.getByRole('button', { name: 'Cancel', exact: true }));
  fireEvent.click(screen.getByRole('button', { name: 'Back to chat' }));
  assert.ok(messages().getByText('The earlier thread'));
  send('Back in the same thread');
  await messages().findByText('I hear you. Tell me more.');
  assert.equal(requests[0].conversation_id, 'older');
});

test('the Play Together query does not select a companion outside the user’s eligibility', async () => {
  window.history.replaceState(null, '', '/play-together?companion=kiara');
  profiles.set(testAccount.id, { ...profile, age: 17 });
  render(React.createElement(App));
  await screen.findByRole('heading', { name: 'Play Together' });
  assert.equal(screen.queryByRole('button', { name: 'Back to chat' }), null);
  assert.equal(screen.queryByText('Kiara', { exact: true }), null);
  fireEvent.click(screen.getByRole('button', { name: 'Play Chess' }));
  const setup = within(await screen.findByRole('dialog', { name: 'Set up Chess' }));
  await setup.findByRole('radio', { name: 'Meera' });
  assert.equal(within(setup.getByRole('group', { name: 'Choose a companion' })).getAllByRole('radio').length, 7);
  assert.equal(setup.queryByRole('radio', { name: 'Kiara' }), null);
  assert.equal(setup.queryByRole('radio', { name: 'Aditya' }), null);
});

test('desktop Enter sends multiline text and typing matches only the pending turn', async () => {
  let reply;
  holdReply = { persona: 'aarav', promise: new Promise(resolve => { reply = resolve; }) };
  render(React.createElement(App));
  await enterChat();
  assert.equal(messages().queryByRole('status'), null);
  const input = screen.getByRole('textbox', { name: 'Your message' });
  fireEvent.change(input, { target: { value: 'First line\nSecond line' } });
  fireEvent.keyDown(input, { key: 'Enter', shiftKey: true });
  assert.equal(requests.length, 0);
  fireEvent.keyDown(input, { key: 'Enter' });
  await messages().findByRole('status', { name: 'Aarav is typing…' });
  assert.equal(requests[0].message, 'First line\nSecond line');
  await enterChat('Meera');
  assert.equal(messages().queryByRole('status'), null);
  await enterChat();
  assert.ok(messages().getByRole('status', { name: 'Aarav is typing…' }));
  reply();
  await messages().findByText('I hear you. Tell me more.');
  assert.equal(messages().queryByRole('status'), null);
});

// The record panel shows one game at a time: choose it, then read that record.
async function recordOf(name) {
  const panel = await screen.findByRole('region', { name: 'Your game record' });
  const picker = within(panel).getByRole('combobox', { name: 'Game' });
  fireEvent.change(picker, { target: { value: within(picker).getByRole('option', { name }).value } });
  assert.equal(picker.selectedOptions[0].textContent, name);
  return within(panel);
}

test('Play Together lists all eight games as ready to play, and shows real history', async () => {
  window.history.replaceState(null, '', '/play-together');
  render(React.createElement(App));
  await screen.findByRole('heading', { name: 'Play Together' });
  const catalogue = within(screen.getByRole('region', { name: 'All games' }));
  const names = ['Ludo', 'Chess', 'Tic-Tac-Toe', 'Quiz Battle', 'Truth or Dare', 'Would You Rather', '20 Questions', 'Love Talk'];
  assert.deepEqual(catalogue.getAllByRole('heading', { level: 3 }).map(heading => heading.textContent), names);
  assert.ok(screen.getByText('Every game is ready to play.'));
  for (const name of names) {
    const card = catalogue.getByRole('heading', { name, exact: true }).closest('article');
    assert.match(card.querySelector('img').getAttribute('src'), /\/images\/.*\.jpg$/);
    assert.match(card.textContent, name === 'Love Talk' ? /You & your partner/ : /players/);
    assert.ok(within(card).getByRole('button', { name: `Play ${name}` }));
    assert.equal(Boolean(within(card).queryByText('Preview', { exact: true })), false, `${name} is no longer a preview`);
  }
  assert.ok(within(catalogue.getByRole('heading', { name: 'Ludo', exact: true }).closest('article')).getByText('2–4 players', { exact: true }));
  const recommended = within(screen.getByRole('region', { name: 'Recommended games' }));
  assert.ok(recommended.getByText('Sample data', { exact: true }));
  assert.deepEqual(recommended.getAllByRole('listitem').map(item => item.querySelector('strong').textContent), ['Would You Rather']);
  for (const [label, empty] of [['Recently played', 'Finished matches appear here.'], ['Saved matches', 'Matches you pause or leave unfinished appear here.']]) {
    const section = within(screen.getByRole('region', { name: label }));
    assert.ok(await section.findByText(empty));
    assert.equal(section.queryByText('Sample data', { exact: true }), null);
  }

  // One record panel, after the whole catalogue and before the lists, showing one game at a time.
  const panel = screen.getByRole('region', { name: 'Your game record' });
  const { DOCUMENT_POSITION_FOLLOWING: after, DOCUMENT_POSITION_PRECEDING: before } = window.Node;
  assert.ok(panel.compareDocumentPosition(screen.getByRole('region', { name: 'All games' })) & before);
  assert.ok(panel.compareDocumentPosition(screen.getByRole('region', { name: 'Recently played' })) & after);
  assert.equal(screen.getAllByRole('region', { name: /record$/ }).length, 1);
  const picker = within(panel).getByRole('combobox', { name: 'Game' });
  assert.deepEqual([...picker.options].map(option => option.textContent), names, 'Love Talk has a record too');
  assert.equal(picker.value, 'ludo', 'the first playable game');
  assert.ok(within(panel).getByText('Your wins and losses will show here after your first game.'));
  for (const name of names) {
    const record = await recordOf(name);
    const unscored = ['Truth or Dare', 'Would You Rather', 'Love Talk'].includes(name);
    assert.ok(record.getByText(unscored ? 'No finished games yet' : 'No finished matches yet'));
    assert.equal(Boolean(record.queryByText(new RegExp(`Nobody wins ${name}`))), unscored);
    assert.equal(document.querySelectorAll('.play-record, .play-record-stats, .play-record-empty').length, 2, 'one record at a time');
    assert.equal(window.location.pathname + window.location.search, '/play-together');
  }
  assert.deepEqual(games.state.calls.map(call => call.path).sort(), ['/', '/matches', '/matches', '/stats', '/stats', '/stats', '/stats', '/stats', '/stats', '/stats', '/stats']);
  assert.ok(games.state.calls.every(call => call.account === testAccount.id));
  assert.equal(requests.length, 0);
});

test('Carrom and Word Games are no longer offered, and a recommended game sets up only its own player counts', async () => {
  window.history.replaceState(null, '', '/play-together');
  render(React.createElement(App));
  const catalogue = within(await screen.findByRole('region', { name: 'All games' }));
  // Booleans, because a failure message that prints a jsdom element can exhaust memory.
  assert.equal(Boolean(catalogue.queryByRole('heading', { name: 'Carrom' })), false);
  assert.equal(Boolean(screen.queryByRole('button', { name: /Carrom/ })), false);
  assert.equal(Boolean(document.querySelector('img[src*="carrom"]')), false);
  assert.equal(Boolean(catalogue.queryByRole('heading', { name: 'Word Games' })), false);
  assert.equal(Boolean(screen.queryByRole('button', { name: /Word Games/ })), false, 'no card or recommendation');
  assert.equal(Boolean(document.querySelector('img[src*="word-games"]')), false);
  const recommended = within(screen.getByRole('region', { name: 'Recommended games' }));
  assert.equal(Boolean(recommended.queryByText(/Word Games/i)), false);
  const picker = within(await screen.findByRole('region', { name: 'Your game record' })).getByRole('combobox', { name: 'Game' });
  assert.equal(Boolean(within(picker).queryByRole('option', { name: 'Word Games' })), false);
  assert.equal(Boolean(screen.queryByText(/Word Games|setup preview|More games in preview/i)), false);
  fireEvent.click(recommended.getByRole('button', { name: 'Preview Would You Rather setup from Recommended games' }));
  const group = within(await screen.findByRole('dialog', { name: 'Set up Would You Rather' }));
  assert.deepEqual(group.getAllByRole('radio', { name: /players$/ }).map(radio => radio.value), ['2', '3', '4']);
  assert.equal(group.getByRole('radio', { name: '2 players' }).checked, true, 'the recommendation’s count');
  fireEvent.click(group.getByRole('radio', { name: '4 players' }));
  assert.equal(group.getByRole('radio', { name: '4 players' }).checked, true);
  assert.equal(group.getByRole('button', { name: 'Start match' }).disabled, true, 'until three companions are chosen');
});

// --- Love Talk --------------------------------------------------------------------------------

async function openLoveTalk() {
  render(React.createElement(App));
  const recent = within(await screen.findByRole('region', { name: 'Recently played' }));
  await recent.findByText('Finished matches appear here.');   // the library has loaded
  return within(screen.getByRole('region', { name: 'All games' })).getByRole('heading', { name: 'Love Talk' }).closest('article');
}

async function openLove(match) {
  window.history.replaceState(null, '', `/play-together?match=${match.id}`);
  render(React.createElement(App));
  await screen.findByRole('heading', { name: 'Love Talk', level: 1 });
}

const MODE_NAMES = ['Bare Minimum or Special Treatment', 'Red Flag or Green Flag', 'Cute or Cringe', 'Romantic or Overrated',
  'Sweet or Too Much', 'Love Language'];
const loveMatch = (mode = 'bare_minimum', companion = 'kiara') => games.createLove({ companion, love_talk: { mode } });
const loveCalls = action => games.state.calls.filter(call => call.path.endsWith(action));
const loveStatus = () => document.querySelector('.love-talk-stage .tod-status h2')?.textContent;
const loveDetail = () => document.querySelector('.love-talk-stage .tod-status p')?.textContent ?? '';
const loveCard = () => within(document.querySelector('.love-talk-card'));
const loveSeats = () => [...document.querySelectorAll('.tod-seat')].map(seat => seat.querySelector('small')?.textContent ?? '');
// Who has picked each option on the card, as its chips say.
const lovePicks = () => [...document.querySelectorAll('.love-talk-option')].map(option =>
  [...option.querySelectorAll('.love-talk-pick')].map(pick => pick.textContent));

test('Love Talk opens straight to its six modes with the user’s own partner, and starts a saved game in the chosen mode', async () => {
  window.history.replaceState(null, '', '/play-together');
  const article = await openLoveTalk();
  const gameCard = within(article);
  assert.match(article.querySelector('img').getAttribute('src'), /\/images\/games\/love-talk\.jpg$/);
  assert.equal(Boolean(gameCard.queryByText('Preview', { exact: true })), false);
  assert.ok(gameCard.getByText('You & your partner'));
  fireEvent.click(gameCard.getByRole('button', { name: 'Play Love Talk' }));
  assert.ok(await screen.findByRole('heading', { level: 1, name: 'Love Talk' }));
  assert.equal(Boolean(screen.queryByRole('dialog')), false, 'no setup dialog');
  assert.equal(screen.queryAllByRole('combobox').length, 0, 'no participant dropdown');
  assert.equal(screen.queryAllByRole('radio', { name: /players$|^Aarav$|^Kiara$|^Aditya$/ }).length, 0, 'no player or companion choice');
  assert.equal(Boolean(screen.queryByText('Preview', { exact: true })), false);
  const players = within(screen.getByRole('group', { name: 'Players' }));
  assert.ok(players.getByText('Dev'));
  assert.ok(players.getByText('Kiara'), 'the partner the app already chose');
  assert.equal(Boolean(screen.queryByText('Aditya')), false);

  const modes = within(screen.getByRole('group', { name: 'Choose a game mode' }));
  const radios = modes.getAllByRole('radio');
  assert.deepEqual(radios.map(radio => radio.getAttribute('aria-label')), MODE_NAMES);
  const art = radios.map(radio => radio.closest('label').querySelector('img'));
  assert.deepEqual(art.map(img => img.getAttribute('src').match(/\/images\/games\/love-talk\/([\w-]+)\.webp$/)?.[1]),
    radios.map(radio => radio.value), 'each card shows its own picture');
  const start = screen.getByRole('button', { name: /Start Game/ });
  assert.equal(start.disabled, true);
  assert.equal(games.state.calls.filter(call => call.method === 'POST').length, 0, 'choosing a mode sends nothing');
  fireEvent.click(modes.getByRole('radio', { name: 'Love Language' }));
  fireEvent.click(start);

  assert.ok(await screen.findByRole('button', { name: /Show the first scenario/ }));
  const [create] = games.state.calls.filter(call => call.method === 'POST');
  assert.deepEqual({ ...create.body, request_id: undefined }, { game: 'love-talk', companion: 'kiara', difficulty: 'standard',
    love_talk: { mode: 'love_language' }, request_id: undefined }, 'the server decides the content language');
  assert.equal(create.account, testAccount.id);
  assert.equal(loveStatus(), 'Ready when you are');
  assert.ok(screen.getByText(/Love Language, with Kiara\./));
  assert.equal(loveCalls('/speak').length, 0, 'nothing is asked of the partner before a scenario shows');
  assert.equal(requests.length, 0, 'no chat turn');
});

test('both choose without seeing the other, the partner’s answer follows a pause, and the two can talk it over', async () => {
  choicePace([300, 300]);
  games.state.lovePicks = ['B'];
  games.state.loveLines = ['That’s sweet, but I’d still call it the basics.', 'Fair enough, you win this one.'];
  await openLove(loveMatch());
  assert.ok(screen.getByText('Just the two of you'));
  fireEvent.click(screen.getByRole('button', { name: /Show the first scenario/ }));
  await screen.findByRole('heading', { name: 'Love Talk scenario 1.' });
  await waitFor(() => assert.deepEqual(loveSeats(), ['Choosing', 'Ready']));
  assert.equal(loveCalls('/speak').length, 1, 'one request for the partner’s choice');
  assert.deepEqual(loveCalls('/speak')[0].body, { version: 2 }, 'the request carries no choice of the user’s');
  assert.equal(screen.queryByText('Kiara picks B.'), null, 'the partner’s choice stays hidden');
  assert.equal(loveStatus(), 'Your turn to choose');
  assert.deepEqual(lovePicks(), [[], []]);
  assert.equal(screen.getByRole('button', { name: /Next question/ }).disabled, true, 'nothing moves on while a choice is open');
  assert.ok(screen.getByText('You can talk about it once both answers are in.'));
  assert.equal(screen.queryByRole('textbox', { name: 'Message Kiara' }), null);

  fireEvent.click(loveCard().getByRole('button', { name: 'Bare Minimum' }));
  await screen.findByText('Kiara is typing…');
  assert.equal(loveStatus(), 'Kiara is thinking…', 'the reveal waits for the partner’s line');
  assert.ok(screen.getByText(/Kiara is choosing/, { selector: '.love-talk-thinking' }));
  assert.deepEqual(lovePicks(), [['You'], []], 'only the user’s own choice shows');
  assert.equal(screen.queryByText('Kiara picks B.'), null);

  await screen.findByText('Kiara picks B.');
  assert.equal(loveStatus(), 'Both answers are in');
  assert.match(loveDetail(), /^You said Bare Minimum, and Kiara said Special Treatment\./);
  assert.deepEqual(lovePicks(), [['You'], ['Kiara']]);
  assert.deepEqual(loveSeats(), ['Answered', 'Answered']);
  await screen.findByText('That’s sweet, but I’d still call it the basics.');
  const box = await screen.findByRole('textbox', { name: 'Message Kiara' });
  fireEvent.change(box, { target: { value: 'Okay, special then.' } });
  fireEvent.click(screen.getByRole('button', { name: 'Send' }));
  await screen.findByText('Fair enough, you win this one.');
  assert.deepEqual(loveCalls('/moves').at(-1).body.action, { type: 'say', text: 'Okay, special then.' });

  const log = screen.getByRole('log', { name: 'Conversation with Kiara' });
  assert.deepEqual([...log.querySelectorAll('.game-table-message strong')].map(name => name.firstChild.textContent),
    ['You', 'Kiara', 'Kiara', 'You', 'Kiara'], 'in the order they were said');
  assert.ok(within(log).getByText('A: Bare Minimum · B: Special Treatment'));
  const said = document.querySelector('.love-talk-stage').textContent + log.textContent;
  assert.equal(said.match(/agree|compatib|score|winner|percent|%/i)?.[0] ?? null, null, 'nothing is scored or judged');
  assert.equal(loveCalls('/speak').length, 3, 'the choice, the reaction and the reply, one request each');
  assert.equal(requests.length, 0, 'never a /chat turn');
});

test('Love Talk moves on only when the user asks, and a choice the partner couldn’t make is retried, never guessed', async () => {
  games.state.lovePicks = [null, 'A'];
  await openLove(loveMatch('love_language'));
  fireEvent.click(screen.getByRole('button', { name: /Show the first scenario/ }));
  await screen.findByRole('heading', { name: 'Love Talk scenario 1.' });
  assert.deepEqual([...document.querySelectorAll('.love-talk-option')].map(button => button.textContent), ['Kind words 1', 'Time together 1'],
    'Love Language shows the scenario’s own two options');
  fireEvent.click(loveCard().getByRole('button', { name: 'Time together 1' }));
  await waitFor(() => assert.equal(loveStatus(), 'Kiara couldn’t answer'));
  assert.equal(screen.queryByText(/Kiara picks/), null, 'no choice is made up');
  assert.equal(screen.getByRole('button', { name: /Next question/ }).disabled, true);
  fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
  await screen.findByText('Kiara picks A.');
  assert.match(loveDetail(), /^You said Time together 1, and Kiara said Kind words 1\./);

  await screen.findByText('Kiara line 1');
  fireEvent.click(screen.getByRole('button', { name: /Next question/ }));
  await screen.findByRole('heading', { name: 'Love Talk scenario 2.' });
  fireEvent.click(screen.getByRole('button', { name: 'Skip' }));
  await waitFor(() => assert.equal(loveStatus(), 'Skipped'));
  assert.equal(document.querySelector('.love-talk-card'), null);
  fireEvent.click(screen.getByRole('button', { name: /Next question/ }));
  await screen.findByRole('heading', { name: 'Love Talk scenario 3.' });
  assert.deepEqual(loveCalls('/moves').map(call => call.body.action.type), ['next', 'vote', 'retry', 'next', 'skip', 'next']);
});

test('when a Love Talk game has used all its replies, it says so, asks nothing more by itself, and Skip and End still work', async () => {
  const limit = { path: '/speak', status: 429, body: { detail: 'This game has used all its replies. Skip ahead, or start a new game.', code: 'game_chat_limit' } };
  games.state.failures.push(limit, limit, limit);
  await openLove(loveMatch());
  fireEvent.click(screen.getByRole('button', { name: /Show the first scenario/ }));
  assert.ok(await screen.findByText('This game has used all its replies. Skip ahead, or start a new game.'));
  await new Promise(resolve => setTimeout(resolve, 50));
  assert.equal(loveCalls('/speak').length, 1, 'not asked again by itself');
  assert.equal(screen.queryByText(/Kiara picks/), null, 'no choice is made up');
  assert.equal(screen.getByRole('button', { name: /Next question/ }).disabled, true);

  fireEvent.click(screen.getByRole('button', { name: 'Skip' }));
  await waitFor(() => assert.equal(loveStatus(), 'Skipped'));
  assert.equal(Boolean(screen.queryByRole('alert')), false, 'the message goes once the user moves on');
  fireEvent.click(screen.getByRole('button', { name: 'End game' }));
  fireEvent.click(within(await screen.findByRole('dialog', { name: 'End the game?' })).getByRole('button', { name: 'End game' }));
  await screen.findByRole('heading', { name: 'Thanks for playing' });
  assert.equal(loveCalls('/speak').length, 1);
  assert.deepEqual(loveCalls('/moves').map(call => call.body.action.type), ['next', 'skip', 'end']);
});

test('Love Talk pauses, resumes, and ends with a summary of the mode, scenarios and time, and nothing that was said', async () => {
  await openLove(loveMatch());
  fireEvent.click(screen.getByRole('button', { name: /Show the first scenario/ }));
  fireEvent.click(await screen.findByRole('button', { name: 'Special Treatment' }));
  await screen.findByText('Kiara line 1');

  fireEvent.click(screen.getByRole('button', { name: 'Pause' }));
  await waitFor(() => assert.equal(loveStatus(), 'Paused'));
  assert.equal(screen.queryByRole('textbox', { name: 'Message Kiara' }), null);
  fireEvent.click(screen.getAllByRole('button', { name: 'Resume' })[0]);
  await screen.findByRole('textbox', { name: 'Message Kiara' });

  fireEvent.click(screen.getByRole('button', { name: 'End game' }));
  const dialog = within(await screen.findByRole('dialog', { name: 'End the game?' }));
  fireEvent.click(dialog.getByRole('button', { name: 'End game' }));
  await screen.findByRole('heading', { name: 'Thanks for playing' });
  const summary = document.querySelector('.love-talk-result');
  assert.deepEqual([...summary.querySelectorAll('dt')].map(term => term.textContent), ['Mode', 'Scenarios explored', 'Time together']);
  assert.match(summary.textContent, /Bare Minimum or Special Treatment/);
  assert.match(summary.textContent, /1 scenario, 1 answered/);
  assert.match(summary.textContent, /no right answers and no winners/);
  assert.equal(document.querySelector('.love-talk-log'), null, 'nothing chosen or said is shown once the game ends');
  assert.equal(summary.textContent.match(/agree|compatib|score/i), null);

  fireEvent.click(screen.getByRole('button', { name: 'Play again' }));
  await screen.findByRole('button', { name: /Show the first scenario/ });
  assert.ok(screen.getByText(/Bare Minimum or Special Treatment, with Kiara\./), 'a new game in the same mode');
  assert.equal(loveCalls('/restart').length, 1);
});

test('changing mode ends the game early and goes back to the modes with the old one chosen', async () => {
  const match = loveMatch('cute_or_cringe');
  await openLove(match);
  fireEvent.click(screen.getByRole('button', { name: /Show the first scenario/ }));
  await screen.findByRole('heading', { name: 'Love Talk scenario 1.' });
  fireEvent.click(screen.getByRole('button', { name: 'Change mode' }));
  const dialog = within(await screen.findByRole('dialog', { name: 'Change mode?' }));
  assert.ok(dialog.getByText(/won’t be kept/));
  fireEvent.click(dialog.getByRole('button', { name: 'Change mode' }));
  const modes = within(await screen.findByRole('group', { name: 'Choose a game mode' }));
  assert.equal(modes.getByRole('radio', { name: 'Cute or Cringe' }).checked, true, 'the mode is kept');
  assert.equal(loveCalls('/abandon').length, 1);
  const saved = games.state.matches.get(match.id);
  assert.equal(saved.status, 'abandoned');
  assert.deepEqual([saved.love.events, saved.love.round.text, saved.love.round.my], [[], '', null], 'what was said and chosen is erased');
  fireEvent.click(modes.getByRole('radio', { name: 'Sweet or Too Much' }));
  fireEvent.click(screen.getByRole('button', { name: /Start Game/ }));
  await screen.findByText(/Sweet or Too Much, with Kiara\./);
});

test('a finished Love Talk game is in history and the record, unscored', async () => {
  const match = loveMatch('red_flag_green_flag');
  await openLove(match);
  fireEvent.click(screen.getByRole('button', { name: /Show the first scenario/ }));
  fireEvent.click(await screen.findByRole('button', { name: 'Green Flag' }));
  await screen.findByText('Kiara line 1');
  fireEvent.click(screen.getByRole('button', { name: 'End game' }));
  fireEvent.click(within(await screen.findByRole('dialog', { name: 'End the game?' })).getByRole('button', { name: 'End game' }));
  await screen.findByRole('heading', { name: 'Thanks for playing' });

  fireEvent.click(screen.getAllByRole('button', { name: 'Back to games' })[0]);
  const recent = within(await screen.findByRole('region', { name: 'Recently played' }));
  const row = await recent.findByRole('button', { name: 'Open Love Talk with Kiara, Finished' });
  assert.match(row.textContent, /Red Flag or Green Flag, 1 scenario, 1 answered/);
  assert.ok(row.querySelector('.love-talk-mini'));
  const record = await recordOf('Love Talk');
  assert.ok(record.getByText(/Nobody wins Love Talk/));
  assert.equal(record.queryByText('Won'), null);

  fireEvent.click(recent.getByRole('button', { name: 'Delete Love Talk with Kiara' }));
  const confirm = within(screen.getByRole('dialog', { name: 'Delete this match?' }));
  assert.ok(confirm.getByText(/Finished · Red Flag or Green Flag, 1 scenario, 1 answered/));
  fireEvent.click(confirm.getByRole('button', { name: 'Delete match' }));
  await waitFor(() => assert.equal(Boolean(recent.queryByRole('button', { name: /Open Love Talk/ })), false));
  assert.deepEqual(games.state.calls.filter(call => call.method === 'DELETE').map(call => call.path), [`/matches/${match.id}`]);
  assert.equal(games.state.matches.has(match.id), false);
});

test('a saved Love Talk game resumes from the list with the partner’s choice still hidden, and isn’t asked for again', async () => {
  const match = loveMatch('sweet_or_too_much');
  const post = (action, body) => games.handle(`http://localhost:8000/games/matches/${match.id}/${action}`,
    { method: 'POST', body: JSON.stringify(body) }).then(response => response.json());
  const shown = await post('moves', { action: { type: 'next' }, version: 1, action_id: 'next-1' });
  await post('speak', { version: shown.version });
  await post('pause', {});
  const asked = loveCalls('/speak').length;
  window.history.replaceState(null, '', '/play-together');
  render(React.createElement(App));
  const saved = within(await screen.findByRole('region', { name: 'Saved matches' }));
  const row = await saved.findByRole('button', { name: 'Resume Love Talk with Kiara, Paused on scenario 1' });
  assert.match(row.textContent, /Sweet or Too Much, 1 scenario/);
  fireEvent.click(row);
  await screen.findByRole('heading', { name: 'Love Talk scenario 1.' });
  assert.equal(loveStatus(), 'Paused');
  fireEvent.click(screen.getAllByRole('button', { name: 'Resume' })[0]);
  await waitFor(() => assert.equal(loveStatus(), 'Your turn to choose'));
  assert.deepEqual(loveSeats(), ['Choosing', 'Ready']);
  assert.equal(screen.queryByText('Kiara picks A.'), null);
  assert.equal(loveCalls('/speak').length, asked, 'a choice already made is never asked for again');
  fireEvent.click(loveCard().getByRole('button', { name: 'Too Much' }));
  await screen.findByText('Kiara picks A.');
});

test('Love Talk shows who it is for, and no partner, when the user has no eligible partner', async () => {
  window.history.replaceState(null, '', '/play-together');
  profiles.set(testAccount.id, { ...profile, age: 17 });
  const article = await openLoveTalk();
  fireEvent.click(within(article).getByRole('button', { name: 'Play Love Talk' }));
  assert.ok(await screen.findByRole('heading', { level: 1, name: 'Love Talk' }));
  assert.ok(screen.getByText(/Partner companions are available from age 18, based on the age saved in your profile/));
  for (const name of ['Kiara', 'Aditya']) assert.equal(Boolean(screen.queryByText(name)), false);
  assert.equal(screen.queryAllByRole('radio').length, 0);
  assert.equal(Boolean(screen.queryByRole('button', { name: /Start Game/ })), false);
  assert.equal(games.state.calls.filter(call => call.method === 'POST').length, 0);
});

test('a woman’s suggested partner plays Love Talk with her, and a refused start explains itself', async () => {
  window.history.replaceState(null, '', '/play-together');
  profiles.set(testAccount.id, { ...profile, gender: 'woman' });
  const article = await openLoveTalk();
  fireEvent.click(within(article).getByRole('button', { name: 'Play Love Talk' }));
  fireEvent.click(await screen.findByRole('radio', { name: 'Romantic or Overrated' }));
  games.state.failures.push({ path: '/matches', status: 403, body: { detail: 'Partner companions are for adults.', code: 'forbidden' } });
  fireEvent.click(screen.getByRole('button', { name: /Start Game/ }));
  assert.ok(await screen.findByText('Partner companions are for adults.'));
  const [first] = games.state.calls.filter(call => call.method === 'POST');
  assert.equal(first.body.companion, 'aditya', 'the partner the existing rule suggests');
  fireEvent.click(screen.getByRole('button', { name: /Start Game/ }));
  await screen.findByRole('button', { name: /Show the first scenario/ });
  const posts = games.state.calls.filter(call => call.method === 'POST');
  assert.equal(posts.length, 2);
  assert.equal(posts[1].body.request_id, first.body.request_id, 'trying again can’t start two games');
});

async function startTicTacToe({ level = 'Beginner', first = 'You first', companion } = {}) {
  fireEvent.click(await screen.findByRole('button', { name: 'Play Tic-Tac-Toe' }));
  const setup = within(await screen.findByRole('dialog', { name: 'Set up Tic-Tac-Toe' }));
  if (companion) fireEvent.click(await within(setup.getByRole('group', { name: 'Choose a companion' })).findByRole('radio', { name: companion }));
  fireEvent.click(await setup.findByRole('radio', { name: level }));
  fireEvent.click(within(setup.getByRole('group', { name: 'Who goes first' })).getByRole('radio', { name: first }));
  fireEvent.click(setup.getByRole('button', { name: 'Start match' }));
  return within(await screen.findByRole('group', { name: 'Tic-Tac-Toe board, 3 by 3' }));
}

const gameCalls = action => games.state.calls.filter(call => call.path.endsWith(action));

test('Tic-Tac-Toe starts a saved match, plays to a win, and counts it in the record', async () => {
  systemReduceMotion = true;
  window.history.replaceState(null, '', '/play-together?companion=aarav');
  render(React.createElement(App));
  await recordOf('Tic-Tac-Toe');
  fireEvent.click(await screen.findByRole('button', { name: 'Play Tic-Tac-Toe' }));
  const setup = within(await screen.findByRole('dialog', { name: 'Set up Tic-Tac-Toe' }));
  assert.equal(setup.getByRole('radio', { name: 'Aarav' }).checked, true);
  assert.equal((await setup.findByRole('radio', { name: 'Medium' })).checked, true);
  assert.equal(within(setup.getByRole('group', { name: 'Who goes first' })).getByRole('radio', { name: 'You first' }).checked, true);
  fireEvent.click(setup.getByRole('radio', { name: 'Beginner' }));
  fireEvent.click(setup.getByRole('button', { name: 'Start match' }));
  const board = within(await screen.findByRole('group', { name: 'Tic-Tac-Toe board, 3 by 3' }));
  assert.equal(window.location.search, '?companion=aarav&match=match-1');
  const [create] = games.state.calls.filter(call => call.method === 'POST');
  assert.deepEqual({ ...create.body, request_id: undefined }, { game: 'tic-tac-toe', companion: 'aarav', difficulty: 'beginner', first: 'human', request_id: undefined });
  assert.match(create.body.request_id, /^[A-Za-z0-9_-]{8,64}$/);
  assert.ok(screen.getByText('Your turn (X)'));
  assert.ok(await within(screen.getByRole('log', { name: 'Table talk with Aarav' })).findByText('aarav: match_started'));

  fireEvent.click(board.getByRole('button', { name: 'Top left, empty' }));
  await board.findByRole('button', { name: 'Top middle, O' });
  assert.ok(board.getByRole('button', { name: 'Top left, X' }));
  fireEvent.click(board.getByRole('button', { name: 'Middle left, empty' }));
  await board.findByRole('button', { name: 'Top right, O' });
  assert.equal(board.getByRole('button', { name: 'Top middle, O' }).getAttribute('aria-disabled'), 'true');
  fireEvent.click(board.getByRole('button', { name: 'Bottom left, empty' }));
  assert.ok(await screen.findByText('Nicely played. Aarav wants a rematch.'));
  assert.equal(board.getAllByRole('button', { name: /winning line/ }).length, 3);
  assert.ok(board.getAllByRole('button').every(cell => cell.getAttribute('aria-disabled') === 'true'));
  assert.ok(await screen.findByText('aarav: human_won'));
  assert.equal(screen.queryByRole('group', { name: 'Match controls' }), null);
  for (const move of gameCalls('/moves')) {
    assert.deepEqual(Object.keys(move.body).sort(), ['action', 'action_id', 'version']);
    assert.deepEqual(Object.keys(move.body.action), ['cell']);
  }

  fireEvent.click(screen.getAllByRole('button', { name: 'Back to games' })[0]);
  const panel = await screen.findByRole('region', { name: 'Your game record' });
  assert.equal(within(panel).getByRole('combobox', { name: 'Game' }).value, 'tic-tac-toe', 'the game chosen before the match');
  const record = within(panel);
  await waitFor(() => assert.equal(record.getByText('Won').nextSibling.textContent, '1'));
  assert.equal(record.getByText('Win rate').nextSibling.textContent, '100%');
  assert.ok(record.getByText('Aarav'));
  const recent = within(screen.getByRole('region', { name: 'Recently played' }));
  assert.ok(recent.getByRole('button', { name: 'Open Tic-Tac-Toe with Aarav, You won' }));
  assert.ok(within(screen.getByRole('region', { name: 'Saved matches' })).getByText('Matches you pause or leave unfinished appear here.'));
  assert.equal(window.location.search, '?companion=aarav');
  assert.equal(requests.length, 0);
});

test('the companion thinks visibly before its reply, and squares wait while a move is saved', async () => {
  window.history.replaceState(null, '', '/play-together');
  render(React.createElement(App));
  const board = await startTicTacToe({ companion: 'Meera' });
  let release;
  games.state.hold = { path: '/moves', promise: new Promise(resolve => { release = resolve; }) };
  fireEvent.click(board.getByRole('button', { name: 'Centre, empty' }));
  await waitFor(() => assert.ok(screen.getByText('Meera is thinking…')));
  assert.ok(board.getByRole('button', { name: 'Centre, empty' }).classList.contains('ttt-pending'));
  assert.ok(board.getAllByRole('button').every(cell => cell.getAttribute('aria-disabled') === 'true'));
  fireEvent.click(board.getByRole('button', { name: 'Top left, empty' }));
  games.state.hold = null;
  release();
  await board.findByRole('button', { name: 'Centre, X' });
  assert.ok(board.getByRole('button', { name: 'Top left, empty' }), 'the reply is held back for a moment');
  assert.ok(screen.getByText('Meera is thinking…'));
  await board.findByRole('button', { name: 'Top left, O' }, { timeout: 2000 });
  assert.ok(screen.getByText('Your turn (X)'));
  assert.equal(gameCalls('/moves').length, 1);
});

test('a companion who starts opens the match, and a paused match is restored from its link', async () => {
  systemReduceMotion = true;
  window.history.replaceState(null, '', '/play-together?companion=aarav');
  const { unmount } = render(React.createElement(App));
  const board = await startTicTacToe({ first: 'Aarav first' });
  await board.findByRole('button', { name: 'Top left, X' });
  assert.deepEqual(gameCalls('/companion-move').map(call => call.body), [{ version: 1 }]);
  assert.ok(screen.getByText('Your turn (O)'));
  fireEvent.click(board.getByRole('button', { name: 'Centre, empty' }));
  await board.findByRole('button', { name: 'Top middle, X' });
  fireEvent.click(within(screen.getByRole('group', { name: 'Match controls' })).getByRole('button', { name: 'Pause' }));
  await waitFor(() => assert.ok(screen.getByText('Resume when you’re ready. The board is saved.')));
  assert.ok(board.getAllByRole('button').every(cell => cell.getAttribute('aria-disabled') === 'true'));
  const link = window.location.pathname + window.location.search;
  unmount();

  window.history.replaceState(null, '', link);
  render(React.createElement(App));
  const restored = within(await screen.findByRole('group', { name: 'Tic-Tac-Toe board, 3 by 3' }));
  assert.ok(restored.getByRole('button', { name: 'Top left, X' }));
  assert.ok(restored.getByRole('button', { name: 'Centre, O' }));
  assert.ok(screen.getByText('Paused', { selector: '.ttt-headline' }));
  fireEvent.click(within(screen.getByRole('group', { name: 'Match controls' })).getByRole('button', { name: 'Resume' }));
  await waitFor(() => assert.ok(screen.getByText('Your turn (O)')));
  assert.equal(restored.getByRole('button', { name: 'Bottom right, empty' }).getAttribute('aria-disabled'), 'false');
  assert.equal(gameCalls('/companion-move').length, 1);
});

test('a companion who starts opens a new match and a rematch under StrictMode', async () => {
  systemReduceMotion = true;
  window.history.replaceState(null, '', '/play-together?companion=aarav');
  render(React.createElement(React.StrictMode, null, React.createElement(App)));
  await startTicTacToe({ first: 'Aarav first' });
  await screen.findByRole('button', { name: 'Top left, X' });
  async function restart(id) {
    fireEvent.click(within(screen.getByRole('group', { name: 'Match controls' })).getByRole('button', { name: 'Restart' }));
    fireEvent.click(within(await screen.findByRole('dialog', { name: 'Start over?' })).getByRole('button', { name: 'Start over' }));
    await waitFor(() => assert.equal(window.location.search, `?companion=aarav&match=${id}`));
  }
  await restart('match-2');
  assert.ok(await screen.findByText('Your turn (X)'));
  await restart('match-3');
  await screen.findByRole('button', { name: 'Top left, X' });
  assert.ok(screen.getByText('Your turn (O)'));
  assert.deepEqual(gameCalls('/companion-move').map(call => call.path), ['/matches/match-1/companion-move', '/matches/match-3/companion-move']);
});

test('saved matches resume from the library', async () => {
  const match = games.create({ companion: 'meera', difficulty: 'hard', first: 'human' });
  games.place(match, 4, 'human');
  games.place(match, 0, 'companion');
  match.version = 2;
  match.status = 'paused';
  window.history.replaceState(null, '', '/play-together');
  render(React.createElement(App));
  const saved = within(await screen.findByRole('region', { name: 'Saved matches' }));
  fireEvent.click(await saved.findByRole('button', { name: 'Resume Tic-Tac-Toe with Meera, Paused' }));
  const board = within(await screen.findByRole('group', { name: 'Tic-Tac-Toe board, 3 by 3' }));
  assert.equal(window.location.search, `?match=${match.id}`);
  assert.ok(board.getByRole('button', { name: 'Top left, O' }));
  assert.ok(screen.getByText('Hard', { selector: '.game-tag' }));
});

// Finished Tic-Tac-Toe matches, newest last.
function finishedMatches(count, outcome = 'win') {
  return Array.from({ length: count }, () => Object.assign(games.create({ companion: 'aarav', difficulty: 'easy', first: 'human' }),
    { status: 'completed', outcome }));
}

async function openLibrary(section) {
  window.history.replaceState(null, '', '/play-together');
  render(React.createElement(App));
  return within(await screen.findByRole('region', { name: section }));
}

test('match history loads page by page and stays open after visiting a match', async () => {
  finishedMatches(12);
  games.create({ companion: 'meera', difficulty: 'hard', first: 'human' });
  const recent = await openLibrary('Recently played');
  const rows = () => recent.queryAllByRole('button', { name: /^Open Tic-Tac-Toe/ });
  const more = () => recent.queryByRole('button', { name: 'Show more recently played' });
  await waitFor(() => assert.equal(rows().length, 5));
  assert.ok(!screen.queryByRole('button', { name: 'Show more saved matches' }));
  fireEvent.click(more());
  await waitFor(() => assert.equal(rows().length, 10));
  assert.ok(document.activeElement === rows()[5]);

  games.state.failures.push({ path: '/matches', status: 503 });
  fireEvent.click(more());
  assert.ok(await recent.findByText('Couldn’t load more matches. Try again.'));
  assert.equal(rows().length, 10);
  fireEvent.click(more());
  await waitFor(() => assert.equal(rows().length, 12));
  assert.ok(!more());
  assert.ok(!recent.queryByRole('alert'));
  assert.ok(document.activeElement === rows()[10]);

  fireEvent.click(rows()[11]);
  await screen.findByRole('group', { name: 'Tic-Tac-Toe board, 3 by 3' });
  fireEvent.click(screen.getAllByRole('button', { name: 'Back to games' })[0]);
  const again = within(await screen.findByRole('region', { name: 'Recently played' }));
  await waitFor(() => assert.equal(again.getAllByRole('button', { name: /^Open Tic-Tac-Toe/ }).length, 12));
});

test('deleting a match asks first, then takes it out of the list and the record', async () => {
  finishedMatches(1, 'loss');
  finishedMatches(1, 'win');
  const recent = await openLibrary('Recently played');
  const record = await recordOf('Tic-Tac-Toe');
  await waitFor(() => assert.equal(record.getByText('Played').nextSibling.textContent, '2'));
  const remove = () => recent.getAllByRole('button', { name: 'Delete Tic-Tac-Toe with Aarav' })[1];
  const deletes = () => games.state.calls.filter(call => call.method === 'DELETE');

  fireEvent.click(remove());
  let dialog = within(screen.getByRole('dialog', { name: 'Delete this match?' }));
  assert.ok(dialog.getByText(/Aarav won · Easy/));
  assert.ok(dialog.getByText(/no longer counts in your record. This can’t be undone\./));
  fireEvent.click(dialog.getByRole('button', { name: 'Keep it' }));
  assert.equal(screen.queryByRole('dialog'), null);
  assert.ok(document.activeElement === remove());
  assert.equal(deletes().length, 0);

  games.state.failures.push({ path: '/match-1', status: 503 });
  fireEvent.click(remove());
  dialog = within(screen.getByRole('dialog', { name: 'Delete this match?' }));
  fireEvent.click(dialog.getByRole('button', { name: 'Delete match' }));
  assert.ok(await dialog.findByText('JoySide AI couldn’t delete this match just now. Try again.'));
  assert.equal(recent.getAllByRole('listitem').length, 2);
  fireEvent.click(dialog.getByRole('button', { name: 'Delete match' }));
  await waitFor(() => assert.equal(recent.getAllByRole('listitem').length, 1));
  assert.equal(screen.queryByRole('dialog'), null);
  assert.ok(screen.getByText('Match deleted.'));
  assert.ok(document.activeElement === recent.getByRole('heading', { name: 'Recently played' }));
  await waitFor(() => assert.equal(record.getByText('Lost').nextSibling.textContent, '0'));
  assert.equal(record.getByText('Win rate').nextSibling.textContent, '100%');
  assert.deepEqual(deletes().map(call => [call.path, call.account]), Array(2).fill(['/matches/match-1', testAccount.id]));
});

test('deleting a match that is already gone clears it from the list', async () => {
  games.create({ companion: 'meera', difficulty: 'hard', first: 'human' });
  const saved = await openLibrary('Saved matches');
  fireEvent.click(await saved.findByRole('button', { name: 'Delete Tic-Tac-Toe with Meera' }));
  const dialog = within(screen.getByRole('dialog', { name: 'Delete this match?' }));
  assert.ok(dialog.getByText(/You won’t be able to resume it\./));
  games.state.matches.clear();
  fireEvent.click(dialog.getByRole('button', { name: 'Delete match' }));
  assert.ok(await saved.findByText('Matches you pause or leave unfinished appear here.'));
  assert.equal(screen.queryByRole('dialog'), null);
});

test('a failed move is retried with the same action, and a stale board is replaced by the latest one', async () => {
  systemReduceMotion = true;
  window.history.replaceState(null, '', '/play-together');
  render(React.createElement(App));
  const board = await startTicTacToe({ companion: 'Aarav' });
  games.state.failures.push({ path: '/moves', status: 503 });
  fireEvent.click(board.getByRole('button', { name: 'Centre, empty' }));
  const alert = within(await screen.findByRole('alert'));
  assert.ok(alert.getByText('JoySide AI couldn’t save that just now. Try again.'));
  assert.ok(board.getByRole('button', { name: 'Centre, empty' }));
  fireEvent.click(alert.getByRole('button', { name: 'Try again' }));
  await board.findByRole('button', { name: 'Centre, X' });
  const [failed, retried] = gameCalls('/moves');
  assert.equal(failed.body.action_id, retried.body.action_id);
  assert.equal(screen.queryByRole('alert'), null);

  const match = games.state.matches.get('match-1');
  games.place(match, 8, 'human');
  games.place(match, 1, 'companion');
  match.version += 1;
  fireEvent.click(board.getByRole('button', { name: 'Bottom right, empty' }));
  assert.ok(await screen.findByText('This match changed in another tab or window. Here’s the latest board.'));
  assert.ok(board.getByRole('button', { name: 'Bottom right, X' }));
  assert.ok(board.getByRole('button', { name: 'Top middle, O' }));
  assert.equal(board.getByRole('button', { name: 'Middle left, empty' }).getAttribute('aria-disabled'), 'false');
});

test('restarting and ending a match ask first, and an ended match is not counted as a result', async () => {
  systemReduceMotion = true;
  window.history.replaceState(null, '', '/play-together');
  render(React.createElement(App));
  const board = await startTicTacToe({ companion: 'Aarav' });
  fireEvent.click(board.getByRole('button', { name: 'Centre, empty' }));
  await board.findByRole('button', { name: 'Top left, O' });
  const controls = within(screen.getByRole('group', { name: 'Match controls' }));
  fireEvent.click(controls.getByRole('button', { name: 'Restart' }));
  let dialog = within(screen.getByRole('dialog', { name: 'Start over?' }));
  fireEvent.click(dialog.getByRole('button', { name: 'Keep playing' }));
  assert.equal(gameCalls('/restart').length, 0);
  fireEvent.click(controls.getByRole('button', { name: 'Restart' }));
  dialog = within(screen.getByRole('dialog', { name: 'Start over?' }));
  fireEvent.click(dialog.getByRole('button', { name: 'Start over' }));
  await waitFor(() => assert.equal(window.location.search, '?match=match-2'));
  assert.equal(games.state.matches.get('match-1').status, 'abandoned');
  const fresh = within(await screen.findByRole('group', { name: 'Tic-Tac-Toe board, 3 by 3' }));
  await fresh.findByRole('button', { name: 'Top left, X' });
  assert.ok(await screen.findByText('aarav: rematch'));

  fireEvent.click(within(screen.getByRole('group', { name: 'Match controls' })).getByRole('button', { name: 'End match' }));
  dialog = within(screen.getByRole('dialog', { name: 'End this match?' }));
  fireEvent.click(dialog.getByRole('button', { name: 'End match' }));
  assert.ok(await screen.findByText('Match ended early'));
  assert.ok(fresh.getAllByRole('button').every(cell => cell.getAttribute('aria-disabled') === 'true'));
  fireEvent.click(screen.getAllByRole('button', { name: 'Back to games' })[0]);
  const recent = within(await screen.findByRole('region', { name: 'Recently played' }));
  assert.equal((await recent.findAllByRole('button', { name: /Ended early/ })).length, 2);
  assert.ok((await recordOf('Tic-Tac-Toe')).getByText('No finished matches yet'));
});

test('table talk reaches the companion only when the user sends a message', async () => {
  systemReduceMotion = true;
  window.history.replaceState(null, '', '/play-together');
  render(React.createElement(App));
  const board = await startTicTacToe({ companion: 'Aarav' });
  fireEvent.click(board.getByRole('button', { name: 'Centre, empty' }));
  await board.findByRole('button', { name: 'Top left, O' });
  assert.equal(gameCalls('/chat').length, 0);
  const talk = within(screen.getByRole('region', { name: 'Table talk' }));
  games.state.chatReplies.push('That centre move was bold!');
  fireEvent.change(talk.getByRole('textbox', { name: 'Message Aarav' }), { target: { value: 'Your move, friend' } });
  fireEvent.click(talk.getByRole('button', { name: 'Send' }));
  assert.ok(await talk.findByText('That centre move was bold!'));
  const [first] = gameCalls('/chat');
  assert.equal(first.body.message, 'Your move, friend');
  assert.match(first.body.turn_id, /^[A-Za-z0-9_-]{8,64}$/);
  assert.ok(first.body.history.every(item => ['user', 'assistant'].includes(item.role)));
  assert.equal(first.body.board, undefined);

  games.state.failures.push({ path: '/chat', status: 429, body: { detail: 'Start a new match to keep chatting.', code: 'game_chat_limit' } });
  fireEvent.change(talk.getByRole('textbox', { name: 'Message Aarav' }), { target: { value: 'One more?' } });
  fireEvent.click(talk.getByRole('button', { name: 'Send' }));
  assert.ok(await talk.findByText('Start a new match to keep chatting.'));
  fireEvent.click(talk.getByRole('button', { name: 'Retry' }));
  assert.ok(await talk.findByText('Good luck with your next move!'));
  const [, failed, retried] = gameCalls('/chat');
  assert.equal(failed.body.turn_id, retried.body.turn_id);
  assert.equal(talk.getAllByText('One more?').length, 1);
  assert.equal(requests.length, 0);
});

test('table talk never mentions a message limit, and closes politely when it is reached', async () => {
  systemReduceMotion = true;
  games.state.chatLimit = 1;
  await openLudo(ludoMatch());
  const talk = within(screen.getByRole('region', { name: 'Table talk' }));
  const nothingAboutLimits = () => assert.doesNotMatch(screen.getByRole('region', { name: 'Table talk' }).textContent, /limit|messages? left|remaining|\d/i);
  nothingAboutLimits();
  fireEvent.change(talk.getByRole('textbox', { name: 'Message Aarav' }), { target: { value: 'Good game!' } });
  fireEvent.click(talk.getByRole('button', { name: 'Send' }));
  await talk.findByText('Good luck with your next move!');
  nothingAboutLimits();
  const box = talk.getByRole('textbox', { name: 'Message Aarav' });
  assert.ok(box.disabled);
  assert.equal(box.placeholder, 'Start a new match to keep chatting');
});

test('a match that is missing or belongs to another account shows a retryable error', async () => {
  window.history.replaceState(null, '', '/play-together?match=someone-elses');
  render(React.createElement(App));
  assert.ok(await screen.findByText('This match isn’t available.'));
  fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
  assert.ok(await screen.findByText('This match isn’t available.'));
  assert.equal(gameCalls('/someone-elses').length, 2);
  fireEvent.click(screen.getByRole('button', { name: 'Back to games' }));
  assert.ok(await screen.findByRole('heading', { name: 'All games' }));
  assert.equal(window.location.search, '');
});

test('starting a match that fails keeps the setup open and retries with the same request id', async () => {
  window.history.replaceState(null, '', '/play-together');
  render(React.createElement(App));
  fireEvent.click(await screen.findByRole('button', { name: 'Play Tic-Tac-Toe' }));
  const setup = within(await screen.findByRole('dialog', { name: 'Set up Tic-Tac-Toe' }));
  assert.equal(setup.getByRole('button', { name: /Start match/ }).disabled, true);
  fireEvent.click(await setup.findByRole('radio', { name: 'Kabir' }));
  games.state.failures.push('network');
  fireEvent.click(setup.getByRole('button', { name: /Start match/ }));
  assert.ok(await setup.findByText('Couldn’t reach JoySide AI. Check your connection and try again.'));
  fireEvent.click(setup.getByRole('button', { name: /Try again/ }));
  await screen.findByRole('group', { name: 'Tic-Tac-Toe board, 3 by 3' });
  const creates = games.state.calls.filter(call => call.method === 'POST' && call.path === '/matches');
  assert.equal(creates.length, 2);
  assert.equal(creates[0].body.request_id, creates[1].body.request_id);
  assert.equal(creates[1].body.difficulty, 'medium');
});

// --- Ludo ---

const yardRow = () => Array(4).fill(-1);
const ludoPage = () => document.querySelector('.ludo-page');
const boardGroup = () => screen.getByRole('group', { name: 'Ludo board' });
const diceStatus = () => document.querySelector('.game-dice-status')?.textContent;
const tokenAt = name => document.querySelector(`[data-token="${name}"]`);
const movableTokens = () => within(boardGroup()).getAllByRole('button').map(token => token.getAttribute('aria-label'));
const matchButton = name => within(screen.getByRole('group', { name: 'Match controls' })).getByRole('button', { name });

async function openLudoSetup() {
  fireEvent.click(await screen.findByRole('button', { name: 'Play Ludo' }));
  const setup = within(await screen.findByRole('dialog', { name: 'Set up Ludo' }));
  await setup.findByRole('radio', { name: 'Medium' });
  return setup;
}

// Play Ludo's animations at `scale` of their usual length until the test ends.
function ludoPace(scale) { Object.assign(ludoSpeeds.normal, { pauses: scale, motion: scale }); }

// Tests that aren't about animation ask for reduced motion, and get its pauses shortened as well.
async function openLudo(match) {
  if (systemReduceMotion) ludoPace(0.02);
  window.history.replaceState(null, '', `/play-together?match=${match.id}`);
  const view = render(React.createElement(App));
  await screen.findByRole('group', { name: 'Ludo board' });
  return view;
}

function ludoMatch(fields = {}, opponents = [{ companion: 'aarav' }]) {
  const match = games.createLudo({ opponents, difficulty: 'medium', colour: 'red', first: 'human' });
  Object.assign(match.table, fields);
  return match;
}

test('featured Ludo needs exactly the chosen number of eligible companions and starts a saved table', async () => {
  systemReduceMotion = true;
  window.history.replaceState(null, '', '/play-together');
  render(React.createElement(App));
  fireEvent.click(await screen.findByRole('button', { name: 'Play Now' }));
  const setup = within(await screen.findByRole('dialog', { name: 'Set up Ludo' }));
  await setup.findByRole('radio', { name: 'Aarav' });
  await setup.findByRole('radio', { name: 'Medium' });
  const start = () => setup.getByRole('button', { name: /Start match/ });
  assert.equal(start().disabled, true);
  assert.equal(setup.queryByRole('switch', { name: /Set a level for each companion/ }), null);
  fireEvent.click(setup.getByRole('radio', { name: '4 players' }));
  for (const name of ['Aarav', 'Meera', 'Maa']) fireEvent.click(setup.getByRole('checkbox', { name }));
  assert.ok(setup.getByText('3 of 3 companions selected'));
  assert.equal(setup.getByRole('checkbox', { name: 'Kabir' }).disabled, true);
  fireEvent.click(setup.getByRole('radio', { name: '3 players' }));
  assert.ok(setup.getByText('2 of 2 companions selected'));
  assert.equal(setup.getByRole('checkbox', { name: 'Maa' }).checked, false);
  fireEvent.click(setup.getByRole('radio', { name: 'Easy' }));
  fireEvent.click(setup.getByRole('radio', { name: 'Green' }));
  fireEvent.click(setup.getByRole('switch', { name: /Set a level for each companion/ }));
  fireEvent.change(setup.getByRole('combobox', { name: 'Meera’s level' }), { target: { value: 'hard' } });
  fireEvent.click(start());

  await screen.findByRole('group', { name: 'Ludo board' });
  const [create] = games.state.calls.filter(call => call.method === 'POST');
  assert.deepEqual({ ...create.body, request_id: undefined }, { game: 'ludo', difficulty: 'easy', colour: 'green', first: 'human',
    opponents: [{ companion: 'aarav', difficulty: 'easy' }, { companion: 'meera', difficulty: 'hard' }], request_id: undefined });
  assert.equal(window.location.search, '?match=match-1');
  assert.ok(screen.getByText('Mixed', { selector: '.game-tag' }));
  const seats = [...document.querySelectorAll('.table-seat:not(.table-seat-empty)')].map(seat => seat.textContent);
  assert.equal(seats.length, 3);
  assert.ok(seats.some(text => /Dev.*green · You.*0 of 4 home/.test(text)));
  assert.ok(seats.some(text => /Meera.*yellow.*0 of 4 home · Hard/.test(text)));
  assert.equal(document.querySelector('.ludo-yard-empty').classList.contains('ludo-red'), true);
  assert.equal(document.querySelectorAll('.ludo-token').length, 12);
  assert.equal(requests.length, 0);
});

test('a two-player table sends one companion at the match’s own level', async () => {
  systemReduceMotion = true;
  window.history.replaceState(null, '', '/play-together?companion=aarav');
  render(React.createElement(App));
  const setup = await openLudoSetup();
  assert.equal(setup.getByRole('radio', { name: 'Aarav' }).checked, true);
  games.state.failures.push('network');
  fireEvent.click(setup.getByRole('button', { name: /Start match/ }));
  assert.ok(await setup.findByText('Couldn’t reach JoySide AI. Check your connection and try again.'));
  fireEvent.click(setup.getByRole('button', { name: /Try again/ }));
  await screen.findByRole('group', { name: 'Ludo board' });
  const [failed, created] = games.state.calls.filter(call => call.method === 'POST' && call.path === '/matches');
  assert.deepEqual(created.body.opponents, [{ companion: 'aarav' }]);
  assert.equal(created.body.request_id, failed.body.request_id);
  assert.deepEqual(games.state.matches.get('match-1').table.colours, ['red', 'blue']);
});

test('rolling, choosing a token and companions’ turns follow the server', async () => {
  systemReduceMotion = true;
  await openLudo(ludoMatch());
  assert.equal(diceStatus(), 'Your turn');
  assert.ok(ludoPage().querySelector('.table-seat[aria-current]').textContent.includes('Dev'));
  assert.equal(within(boardGroup()).queryAllByRole('button').length, 0, 'no token can move before a roll');

  games.state.dice = [6, 3, 4];
  fireEvent.click(screen.getByRole('button', { name: 'Roll dice' }));
  await waitFor(() => assert.equal(diceStatus(), 'You rolled a 6'));
  assert.equal(document.querySelector('.game-die').dataset.face, '6');
  // Any of the four in the yard can be tapped. They're the same choice, so only one place to land is shown.
  assert.deepEqual(movableTokens(), [1, 2, 3, 4].map(token => `Move token ${token}, comes out of the yard`));
  assert.equal(document.querySelectorAll('.ludo-destination.ludo-red').length, 1);
  assert.equal(screen.queryByRole('button', { name: 'Roll dice' }), null);
  fireEvent.click(within(boardGroup()).getByRole('button', { name: 'Move token 3, comes out of the yard' }));
  await waitFor(() => assert.equal(diceStatus(), 'Roll again'));
  assert.equal(tokenAt('red:2').disabled, true);

  fireEvent.click(screen.getByRole('button', { name: 'Roll dice' }));
  await waitFor(() => assert.equal(diceStatus(), 'You rolled a 3'));
  fireEvent.click(screen.getByRole('button', { name: 'Move token 3, lands 53 from home' }));
  // Aarav rolls a 4 and has nothing to move, so the turn comes straight back.
  await waitFor(() => assert.equal(gameCalls('/companion-move').length, 1));
  await waitFor(() => assert.equal(diceStatus(), 'Your turn'));
  const log = [...document.querySelectorAll('.game-log li')].map(line => line.textContent);
  assert.deepEqual(log, ['You rolled a 6', 'You brought a token out and roll again', 'You rolled a 3', 'You moved 3', 'Aarav rolled a 4 and couldn’t move']);
  assert.deepEqual(games.state.matches.get('match-1').table.tokens[0], [-1, -1, 3, -1]);

  const bodies = gameCalls('/moves').map(call => call.body);
  assert.deepEqual(bodies.map(body => body.action), [{ type: 'roll' }, { type: 'move', token: 2 }, { type: 'roll' }, { type: 'move', token: 2 }]);
  for (const body of bodies) assert.deepEqual(Object.keys(body).sort(), ['action', 'action_id', 'version']);
  assert.equal(new Set(bodies.map(body => body.action_id)).size, 4);
  assert.deepEqual(gameCalls('/companion-move').map(call => Object.keys(call.body)), [['version']]);
  assert.equal(requests.length, 0);
});

test('the die rolls only until the server answers, controls wait, and tokens walk to where they landed', async () => {
  await openLudo(ludoMatch({ tokens: [[2, -1, -1, -1], yardRow()] }));
  let release;
  games.state.hold = { path: '/moves', promise: new Promise(resolve => { release = resolve; }) };
  games.state.dice = [4];
  const rollButton = screen.getByRole('button', { name: 'Roll dice' });
  fireEvent.click(rollButton);
  fireEvent.click(rollButton);
  await waitFor(() => assert.equal(diceStatus(), 'Rolling the dice…'));
  assert.ok(document.querySelector('.game-die-rolling'));
  assert.equal(rollButton.disabled, true);
  assert.equal(matchButton('Pause').disabled, true);
  games.state.hold = null;
  release();
  await screen.findByRole('button', { name: 'Move token 1, lands 50 from home' }, { timeout: 3000 });
  assert.equal(diceStatus(), 'You rolled a 4');
  assert.equal(document.querySelector('.game-die-rolling'), null);
  assert.equal(gameCalls('/moves').length, 1, 'a double click rolls once');

  const start = tokenAt('red:0').style.left;
  fireEvent.click(tokenAt('red:0'));
  const places = new Set();
  await waitFor(() => {
    places.add(tokenAt('red:0').style.cssText);
    assert.equal(diceStatus(), 'You moved 4');
  }, { timeout: 3000, interval: 20 });
  assert.ok(places.size >= 3, `the token walks square by square, saw ${places.size}`);
  assert.notEqual(tokenAt('red:0').style.left, start);
  await waitFor(() => assert.equal(diceStatus(), 'Your turn'), { timeout: 4000 });
});

test('a table whose earlier steps aren’t on record still animates', async () => {
  await openLudo(ludoMatch({ tokens: [[2, -1, -1, -1], yardRow()], phase: 'move', dice: 4 }));
  fireEvent.click(tokenAt('red:0'));
  await waitFor(() => assert.ok(document.querySelector('.ludo-token-hopping')), { interval: 10 });
  assert.equal(diceStatus(), 'Your turn');
  await waitFor(() => assert.equal(diceStatus(), 'You moved 4'), { timeout: 3000 });
});

test('skipping the animation settles on the server’s position straight away', async () => {
  games.state.dice = [2, 6, 5];
  await openLudo(ludoMatch());
  fireEvent.click(screen.getByRole('button', { name: 'Roll dice' }));
  fireEvent.click(await screen.findByRole('button', { name: 'Skip animation' }));
  await waitFor(() => assert.match(diceStatus(), /Aarav is rolling…|Aarav rolled/));
  fireEvent.click(screen.getByRole('button', { name: 'Skip animation' }));
  assert.equal(diceStatus(), 'Your turn');
  // Aarav's six, token out and five were all committed by one request.
  assert.deepEqual(games.state.matches.get('match-1').table.tokens[1], [5, -1, -1, -1]);
  assert.equal(tokenAt('blue:0').style.cssText.includes('left'), true);
  assert.equal(gameCalls('/companion-move').length, 1);
});

test('a capture sends the token back, reacts once and earns another roll', async () => {
  systemReduceMotion = true;
  games.state.dice = [3];
  games.state.ludoReactions = [{}, { event: 'ludo_captured', speaker: 'aarav' }];
  await openLudo(ludoMatch({ tokens: [[1, -1, -1, -1], [30, -1, -1, -1]] }));
  const home = tokenAt('blue:1').style.cssText;
  fireEvent.click(screen.getByRole('button', { name: 'Roll dice' }));
  fireEvent.click(await screen.findByRole('button', { name: 'Move token 1, captures a token' }));
  await waitFor(() => assert.equal(diceStatus(), 'Roll again'));
  assert.ok(screen.getByText('You moved 3, captured Aarav’s token and roll again'));
  assert.notEqual(tokenAt('blue:0').style.cssText, home, 'each yard token has its own place');
  const log = within(screen.getByRole('log', { name: 'Table talk with Aarav' }));
  assert.equal((await log.findAllByText('aarav: ludo_captured')).length, 1);
  assert.equal(gameCalls('/chat').length, 0);
});

test('a finished match shows every place, counts once in the record and can be replayed', async () => {
  systemReduceMotion = true;
  games.state.dice = [1];
  await openLudo(ludoMatch({ tokens: [[56, 56, 56, 55], [10, -1, -1, -1]], stats: [{ rolls: 40, sixes: 1, captures: 2, lost: 0 }, { rolls: 39, sixes: 7, captures: 0, lost: 2 }] }));
  fireEvent.click(screen.getByRole('button', { name: 'Roll dice' }));
  fireEvent.click(await screen.findByRole('button', { name: 'Move token 4, gets home' }));
  assert.ok(await screen.findByRole('heading', { name: 'You won!' }));
  const places = within(screen.getByRole('list', { name: 'Final places' })).getAllByRole('listitem').map(item => item.textContent);
  assert.deepEqual(places, ['1stDev (you)1 six · 2 captured · 0 lost', '2ndAarav7 sixes · 0 captured · 2 lost']);
  assert.equal(screen.queryByRole('button', { name: 'Roll dice' }), null);
  assert.equal(screen.queryByRole('button', { name: 'Pause' }), null);
  assert.equal(gameCalls('/companion-move').length, 0);

  fireEvent.click(screen.getAllByRole('button', { name: 'Back to games' })[0]);
  const record = await recordOf('Ludo');
  await waitFor(() => assert.equal(record.getByText('Won').nextSibling.textContent, '1'));
  assert.equal(record.queryByText('Drawn'), null);
  assert.ok((await recordOf('Tic-Tac-Toe')).getByText('No finished matches yet'));
  const recent = within(screen.getByRole('region', { name: 'Recently played' }));
  fireEvent.click(recent.getByRole('button', { name: 'Open Ludo with Aarav, You won' }));
  await screen.findByRole('heading', { name: 'You won!' });
  fireEvent.click(screen.getByRole('button', { name: 'Rematch' }));
  await waitFor(() => assert.equal(window.location.search, '?match=match-2'));
  await waitFor(() => assert.equal(diceStatus(), 'Your turn'));
  assert.equal(gameCalls('/match-2/companion-move').length, 1, 'the companion opens the rematch');
});

test('a losing place is shown with who came first', async () => {
  systemReduceMotion = true;
  const match = ludoMatch({ tokens: [[56, 56, 56, 55], Array(4).fill(56), [56, 56, 56, 50], [4, -1, -1, -1]], ranking: [1] },
    [{ companion: 'aarav' }, { companion: 'meera' }, { companion: 'maa' }]);
  games.state.dice = [1, 6];
  await openLudo(match);
  fireEvent.click(screen.getByRole('button', { name: 'Roll dice' }));
  fireEvent.click(await screen.findByRole('button', { name: 'Move token 4, gets home' }));
  assert.ok(await screen.findByRole('heading', { name: 'You came 2nd' }));
  const places = within(screen.getByRole('list', { name: 'Final places' })).getAllByRole('listitem').map(item => item.querySelector('strong').textContent);
  assert.deepEqual(places, ['Aarav', 'Dev (you)', 'Meera', 'Maa']);
});

test('after finishing, the user can watch or skip to the result, a bounded request at a time', async () => {
  games.state.companionSteps = 3;
  const match = ludoMatch({ tokens: [[56, 56, 56, 55], [56, 56, 56, 40], [56, 56, 56, 20]] }, [{ companion: 'aarav' }, { companion: 'maa' }]);
  games.state.dice = [1];
  await openLudo(match);
  fireEvent.click(screen.getByRole('button', { name: 'Roll dice' }));
  fireEvent.click(await screen.findByRole('button', { name: 'Move token 4, gets home' }, { timeout: 3000 }));
  const skip = await screen.findByRole('button', { name: 'Skip to the result' });
  assert.equal(screen.queryByRole('button', { name: 'Roll dice' }), null);
  fireEvent.click(skip);
  assert.ok(await screen.findByRole('heading', { name: 'You won!' }, { timeout: 8000 }));
  assert.equal(match.table.ranking[0], 0);
  const versions = gameCalls('/companion-move').map(call => call.body.version);
  assert.ok(versions.length > 3);
  assert.equal(new Set(versions).size, versions.length, 'each version is asked for once');
});

test('a refresh after a committed roll shows that roll, and an interrupted companion turn carries on', async () => {
  systemReduceMotion = true;
  const waiting = ludoMatch({ phase: 'move', dice: 5, tokens: [[4, 20, -1, -1], yardRow()] });
  const { unmount } = await openLudo(waiting);
  assert.equal(diceStatus(), 'You rolled a 5');
  assert.equal(document.querySelector('.game-die').dataset.face, '5');
  assert.equal(screen.queryByRole('button', { name: 'Roll dice' }), null);
  assert.deepEqual(movableTokens(), ['Move token 1, lands 47 from home', 'Move token 2, lands 31 from home']);
  assert.equal(gameCalls('/moves').length, 0);
  unmount();

  const halfway = ludoMatch({ turn: 1, phase: 'move', dice: 6 });
  games.state.dice = [2];
  await openLudo(halfway);
  await waitFor(() => assert.equal(diceStatus(), 'Your turn'));
  assert.deepEqual(gameCalls('/companion-move').map(call => call.path), [`/matches/${halfway.id}/companion-move`]);
  assert.deepEqual(halfway.table.tokens[1], [2, -1, -1, -1]);
});

test('a companion opens a Ludo match and a rematch under StrictMode, asking once each', async () => {
  systemReduceMotion = true;
  ludoPace(0.02);
  const match = ludoMatch({ turn: 1 });
  window.history.replaceState(null, '', `/play-together?match=${match.id}`);
  render(React.createElement(React.StrictMode, null, React.createElement(App)));
  await screen.findByRole('group', { name: 'Ludo board' });
  await waitFor(() => assert.equal(diceStatus(), 'Your turn'));
  fireEvent.click(matchButton('Restart'));
  fireEvent.click(within(await screen.findByRole('dialog', { name: 'Start over?' })).getByRole('button', { name: 'Start over' }));
  await waitFor(() => assert.equal(window.location.search, '?match=match-2'));
  await waitFor(() => assert.equal(diceStatus(), 'Your turn'));
  assert.deepEqual(gameCalls('/companion-move').map(call => call.path), ['/matches/match-1/companion-move', '/matches/match-2/companion-move']);
  assert.equal(games.state.matches.get('match-1').status, 'abandoned');
});

test('a failed roll is retried with the same action, and a stale table is replaced by the latest one', async () => {
  systemReduceMotion = true;
  const match = ludoMatch({ tokens: [[4, -1, -1, -1], yardRow()] });
  await openLudo(match);
  games.state.dice = [3, 1];
  games.state.failures.push('network');
  fireEvent.click(screen.getByRole('button', { name: 'Roll dice' }));
  const alert = within(await screen.findByRole('alert'));
  assert.ok(alert.getByText('Couldn’t reach JoySide AI. Check your connection and try again.'));
  assert.equal(diceStatus(), 'Your turn');
  fireEvent.click(alert.getByRole('button', { name: 'Try again' }));
  await waitFor(() => assert.equal(diceStatus(), 'You rolled a 3'));
  const [failed, retried] = gameCalls('/moves');
  assert.equal(failed.body.action_id, retried.body.action_id);
  assert.equal(screen.queryByRole('alert'), null);

  // Another tab moves this token and plays on.
  Object.assign(match.table, { tokens: [[7, -1, -1, -1], [0, -1, -1, -1]], phase: 'roll', dice: null });
  match.version += 2;
  fireEvent.click(screen.getByRole('button', { name: 'Move token 1, lands 49 from home' }));
  assert.ok(await screen.findByText('This match changed in another tab or window. Here’s the latest board.'));
  assert.equal(diceStatus(), 'Your turn');
  assert.deepEqual(match.table.tokens[0], [7, -1, -1, -1], 'the stale move was not applied');
});

test('a companion turn that fails waits for Try again', async () => {
  systemReduceMotion = true;
  games.state.failures.push({ path: '/companion-move', status: 503 });
  await openLudo(ludoMatch({ turn: 1 }));
  const alert = within(await screen.findByRole('alert'));
  assert.equal(diceStatus(), 'Aarav’s turn');
  assert.equal(gameCalls('/companion-move').length, 1);
  fireEvent.click(alert.getByRole('button', { name: 'Try again' }));
  await waitFor(() => assert.equal(diceStatus(), 'Your turn'));
  assert.equal(gameCalls('/companion-move').length, 2);
});

test('Ludo pauses with the die kept, stops companions, and ends without a result', async () => {
  systemReduceMotion = true;
  const match = ludoMatch({ phase: 'move', dice: 2, tokens: [[4, 9, -1, -1], yardRow()] });
  const { unmount } = await openLudo(match);
  fireEvent.click(matchButton('Pause'));
  await waitFor(() => assert.equal(diceStatus(), 'Paused'));
  assert.equal(within(boardGroup()).queryAllByRole('button').length, 0);
  fireEvent.click(matchButton('Resume'));
  await waitFor(() => assert.equal(diceStatus(), 'You rolled a 2'));
  assert.ok(screen.getByRole('button', { name: 'Move token 2, lands 45 from home' }));
  unmount();

  match.table.turn = 1;
  match.status = 'paused';
  await openLudo(match);
  assert.equal(gameCalls('/companion-move').length, 0, 'a paused table plays nothing');
  fireEvent.click(matchButton('End match'));
  fireEvent.click(within(screen.getByRole('dialog', { name: 'End this match?' })).getByRole('button', { name: 'Keep playing' }));
  assert.equal(gameCalls('/abandon').length, 0);
  fireEvent.click(matchButton('End match'));
  fireEvent.click(within(screen.getByRole('dialog', { name: 'End this match?' })).getByRole('button', { name: 'End match' }));
  assert.ok(await screen.findByText('Match ended early'));
  assert.equal(gameCalls('/companion-move').length, 0);
});

test('a saved Ludo table resumes from the library with everyone’s names', async () => {
  systemReduceMotion = true;
  const match = ludoMatch({}, [{ companion: 'aarav' }, { companion: 'maa' }]);
  match.status = 'paused';
  games.create({ companion: 'meera', difficulty: 'hard', first: 'human' });
  window.history.replaceState(null, '', '/play-together');
  render(React.createElement(App));
  const saved = within(await screen.findByRole('region', { name: 'Saved matches' }));
  assert.ok(await saved.findByRole('button', { name: 'Resume Tic-Tac-Toe with Meera, In progress' }));
  fireEvent.click(saved.getByRole('button', { name: 'Resume Ludo with Aarav and Maa, Paused' }));
  await screen.findByRole('group', { name: 'Ludo board' });
  assert.equal(window.location.search, '?match=match-1');
  assert.ok(screen.getByText(/With Aarav and Maa\./));
});

const tableTalk = () => within(screen.getByRole('region', { name: 'Table talk' }));

// Write to whoever is selected.
function write(text) {
  const talk = tableTalk();
  fireEvent.change(talk.getByRole('textbox', { name: /^Message / }), { target: { value: text } });
  fireEvent.click(talk.getByRole('button', { name: 'Send' }));
}

// The table talk on screen, as [who said it, what they said].
const said = () => [...document.querySelectorAll('.game-table-message')].map(message =>
  [message.querySelector('strong').textContent, message.querySelector('p').textContent]);

test('table talk at a full table can go to one companion, who hears what everyone has said', async () => {
  systemReduceMotion = true;
  games.state.dice = [2];
  games.state.ludoReactions = [{}, { event: 'ludo_six', speaker: 'maa' }];
  await openLudo(ludoMatch({}, [{ companion: 'aarav' }, { companion: 'maa' }]));
  fireEvent.click(screen.getByRole('button', { name: 'Roll dice' }));
  const talk = tableTalk();
  const reaction = await talk.findByText('maa: ludo_six');
  assert.ok(within(reaction.closest('.game-table-message')).getByText('Maa'));
  fireEvent.click(talk.getByRole('radio', { name: 'Maa' }));
  games.state.chatReplies.push('Keep going, beta.');
  fireEvent.change(talk.getByRole('textbox', { name: 'Message Maa' }), { target: { value: 'Nice six!' } });
  fireEvent.click(talk.getByRole('button', { name: 'Send' }));
  assert.ok(await talk.findByText('Keep going, beta.'));
  assert.ok(talk.getByText('You to Maa'));
  fireEvent.click(talk.getByRole('radio', { name: 'Aarav' }));
  fireEvent.change(talk.getByRole('textbox', { name: 'Message Aarav' }), { target: { value: 'What did Maa say?' } });
  fireEvent.click(talk.getByRole('button', { name: 'Send' }));
  await talk.findByText('Good luck with your next move!');
  const [toMaa, toAarav] = gameCalls('/chat').map(call => call.body);
  const opening = [{ role: 'assistant', speaker: 'aarav', reaction: true, text: 'aarav: match_started' },
    { role: 'assistant', speaker: 'maa', reaction: true, text: 'maa: ludo_six' }];
  const lines = body => body.history.map(({ id, ...line }) => line);
  assert.deepEqual([toMaa.companion, toMaa.everyone, toMaa.message], ['maa', undefined, 'Nice six!']);
  assert.deepEqual(lines(toMaa), opening);
  assert.deepEqual([toAarav.companion, lines(toAarav)], ['aarav', [...opening,
    { role: 'user', to: 'maa', text: 'Nice six!' },
    { role: 'assistant', speaker: 'maa', reaction: false, text: 'Keep going, beta.' }]]);
  assert.equal(new Set(toAarav.history.map(line => line.id)).size, 4);
  assert.equal(requests.length, 0);
});

test('at a full table a message goes to everyone unless the user picks someone', async () => {
  systemReduceMotion = true;
  await openLudo(ludoMatch({}, trio));
  const talk = tableTalk();
  assert.deepEqual(talk.getAllByRole('radio').map(radio => [radio.value, radio.checked]), [['everyone', true], ['aarav', false], ['maa', false]]);
  assert.equal(talk.getByRole('textbox').placeholder, 'Say something to everyone');
  assert.ok(talk.getByText('Whoever you write to, everyone at the table can read it. Messages you send here aren’t saved.'));
  write('Ready to lose?');
  await talk.findByText('Good luck with your next move!');
  assert.ok(talk.getByText('You to everyone'));
  const [{ body }] = gameCalls('/chat');
  assert.deepEqual([body.everyone, body.companion], [true, undefined]);
});

test('a message shows who it turned out to be for', async () => {
  systemReduceMotion = true;
  await openLudo(ludoMatch({}, trio));
  const talk = tableTalk();
  fireEvent.click(talk.getByRole('radio', { name: 'Aarav' }));
  games.state.chatReplies.push({ to: 'maa', replies: [{ companion: 'maa', text: 'Yes, beta?' }] });
  write('Hi Maa');
  assert.ok(await talk.findByText('Yes, beta?'));
  assert.ok(talk.getByText('You to Maa'));
  assert.deepEqual(said().at(-1), ['Maa', 'Yes, beta?']);
  assert.equal(talk.getByRole('radio', { name: 'Aarav' }).checked, true, 'the choice stays where the user left it');
});

test('companions answer one after another, each under their own name and portrait', async () => {
  systemReduceMotion = true;
  await openLudo(ludoMatch({}, trio));
  const talk = tableTalk();
  games.state.chatReplies.push({ to: 'everyone', replies: [{ companion: 'maa', text: 'I was here first.' }, { companion: 'aarav', text: 'Says who?' }] });
  write('Who was here first?');
  assert.ok(talk.getByText('Someone is typing…'));
  assert.ok(await talk.findByText('I was here first.'));
  assert.ok(talk.getByText('Aarav is typing…'));
  assert.ok(!talk.queryByText('Says who?'), 'the second waits its turn');
  assert.ok(await talk.findByText('Says who?', {}, { timeout: 4000 }));
  await waitFor(() => assert.ok(!talk.queryByText(/is typing/)));
  assert.deepEqual(said().slice(-3), [['You to everyone', 'Who was here first?'], ['Maa', 'I was here first.'], ['Aarav', 'Says who?']]);
  const [maa, aarav] = [...document.querySelectorAll('.game-table-message img')].slice(-2).map(image => image.src);
  assert.notEqual(maa, aarav);

  write('Settle it, then');
  await talk.findByText('Good luck with your next move!');
  assert.deepEqual(gameCalls('/chat').at(-1).body.history.slice(-3).map(line => [line.speaker ?? line.role, line.text]),
    [['user', 'Who was here first?'], ['maa', 'I was here first.'], ['aarav', 'Says who?']]);
});

test('a message that fails leaves no trace in what companions are told, and is retried as itself', async () => {
  systemReduceMotion = true;
  await openLudo(ludoMatch({}, trio));
  const talk = tableTalk();
  games.state.failures.push({ path: '/chat', status: 503 });
  write('Can you hear me?');
  assert.ok(await talk.findByRole('button', { name: 'Retry' }));
  fireEvent.click(talk.getByRole('radio', { name: 'Aarav' }));
  write('Just you, Aarav');
  await talk.findByText('Good luck with your next move!');
  games.state.chatReplies.push('Loud and clear.');
  fireEvent.click(talk.getByRole('button', { name: 'Retry' }));
  assert.ok(await talk.findByText('Loud and clear.'));
  const [failed, other, retried] = gameCalls('/chat').map(call => call.body);
  assert.ok(other.history.every(line => line.text !== 'Can you hear me?'));
  assert.deepEqual([retried.turn_id, retried.message, retried.everyone], [failed.turn_id, 'Can you hear me?', true]);
  assert.ok(retried.history.every(line => line.text !== 'Can you hear me?'));
});

test('answers still on their way when the user leaves never turn up at another table', async () => {
  systemReduceMotion = true;
  const first = ludoMatch({}, trio);
  const second = ludoMatch({}, trio);
  const { unmount } = await openLudo(first);
  let answer;
  games.state.hold = { path: '/chat', promise: new Promise(resolve => { answer = resolve; }) };
  games.state.chatReplies.push({ replies: [{ companion: 'aarav', text: 'Old news' }, { companion: 'maa', text: 'Older news' }] });
  write('Hello?');
  unmount();
  games.state.hold = null;
  await openLudo(second);
  answer();
  write('New table');
  await tableTalk().findByText('Good luck with your next move!');
  assert.ok(!tableTalk().queryByText('Old news'));
  const { body, path } = gameCalls('/chat').at(-1);
  assert.equal(path, `/matches/${second.id}/chat`);
  assert.ok(body.history.every(line => line.role === 'assistant'), 'nothing the user said at the first table');
});

test('companions stop joking about the game after a crisis reply', async () => {
  systemReduceMotion = true;
  games.state.dice = [6];
  games.state.ludoReactions = [{ event: 'ludo_six', speaker: 'aarav' }];
  await openLudo(ludoMatch({}, trio));
  const talk = tableTalk();
  games.state.chatReplies.push({ replies: [{ companion: 'aarav', text: 'Please reach out to someone now.', crisis: true }] });
  write('Something worrying');
  const support = await talk.findByText('Please reach out to someone now.');
  assert.ok(support.closest('.ttt-talk-crisis'));
  fireEvent.click(dieOf('red'));
  await waitFor(() => assert.equal(movableTokens().length, 4));
  assert.ok(!talk.queryByText('aarav: ludo_six'));
});

test('a table for two keeps its simpler table talk', async () => {
  systemReduceMotion = true;
  await openLudo(ludoMatch());
  const talk = tableTalk();
  assert.equal(talk.queryAllByRole('radio').length, 0);
  assert.ok(talk.getByText('Messages you send here aren’t saved.'));
  write('Hello');
  assert.ok(talk.getByText('Aarav is typing…'));
  await talk.findByText('Good luck with your next move!');
  assert.deepEqual(said().at(-2), ['You', 'Hello']);
  const [{ body }] = gameCalls('/chat');
  assert.deepEqual([body.companion, body.everyone, body.history], ['aarav', undefined, [{ role: 'assistant', text: 'aarav: match_started' }]]);
});

// --- Ludo: each player's own die, and companions' turns shown one at a time ---

const seatOf = colour => document.querySelector(`.table-seat.ludo-${colour}`);
const dieOf = colour => seatOf(colour).querySelector('.seat-die');
const faceOf = colour => seatOf(colour).querySelector('.game-die').dataset.face ?? null;
const seatNames = () => [...document.querySelectorAll('.table-seat[aria-current] strong')].map(name => name.textContent);
const trio = [{ companion: 'aarav' }, { companion: 'maa' }];

// Everything the table shows from now on, as `look` describes it, without repeats.
function watch(look) {
  const seen = [];
  const observer = new window.MutationObserver(() => {
    const now = look();
    if (JSON.stringify(now) !== JSON.stringify(seen.at(-1))) seen.push(now);
  });
  observer.observe(document.body, { subtree: true, childList: true, attributes: true, characterData: true });
  return { seen, stop() { observer.disconnect(); return seen; } };
}

// Keeps companions from moving until the test is watching, however long the page takes to open.
function holdCompanions() {
  let release;
  games.state.hold = { path: '/companion-move', promise: new Promise(resolve => { release = resolve; }) };
  return () => { games.state.hold = null; release(); };
}

for (const colour of ['red', 'green', 'blue', 'yellow']) {
  for (const cast of [['aarav'], ['aarav', 'maa'], ['aarav', 'maa', 'meera']]) {
    test(`at a table for ${cast.length + 1} with the user on ${colour}, everyone has a die in their own corner`, async () => {
      systemReduceMotion = true;
      await openLudo(games.createLudo({ opponents: cast.map(companion => ({ companion })), difficulty: 'medium', colour, first: 'human' }));
      const { table, participants } = games.state.matches.get('match-1');
      const [top, bottom] = document.querySelectorAll('.table-seats');
      assert.deepEqual([...top.children, ...bottom.children].map(seat => ['red', 'green', 'blue', 'yellow'].find(name => seat.classList.contains(`ludo-${name}`))),
        ['red', 'green', 'blue', 'yellow']);
      assert.equal(document.querySelectorAll('.seat-die').length, cast.length + 1);
      for (const name of ['red', 'green', 'blue', 'yellow']) {
        const seat = table.colours.indexOf(name);
        if (seat < 0) {
          assert.ok(!dieOf(name), `nobody plays ${name}`);
          continue;
        }
        const { companion } = participants[seat];
        assert.equal(dieOf(name).tagName, companion ? 'SPAN' : 'BUTTON');
        assert.ok(seatOf(name).textContent.startsWith(companion ? { aarav: 'Aarav', maa: 'Maa', meera: 'Meera' }[companion] : 'Dev'));
        assert.equal(faceOf(name), null, 'no roll is shown before there is one');
      }
      assert.ok(screen.getByRole('button', { name: 'Roll dice' }) === dieOf(colour));
      assert.ok(!screen.queryByRole('heading', { name: 'The roll' }));
      assert.ok(!document.querySelector('.game-table-controls'));
      assert.deepEqual([...document.querySelector('.game-table-conversation').children].map(panel => panel.getAttribute('aria-labelledby')), ['ttt-talk-title']);
    });
  }
}

test('the user rolls from their own die, and everyone’s die keeps their own last roll', async () => {
  systemReduceMotion = true;
  games.state.dice = [3, 5, 2];
  await openLudo(ludoMatch({ tokens: [[4, -1, -1, -1], yardRow(), yardRow()] }, trio));
  assert.deepEqual(seatNames(), ['Dev']);
  assert.ok(within(seatOf('red')).getByText('Your turn'));
  fireEvent.click(dieOf('green'));
  assert.equal(gameCalls('/moves').length, 0, 'another player’s die does nothing');
  // Two clicks before the screen has had a chance to disable it.
  act(() => { dieOf('red').click(); dieOf('red').click(); });
  await screen.findByRole('button', { name: 'Move token 1, lands 49 from home' });
  assert.equal(faceOf('red'), '3');
  assert.equal(dieOf('red').disabled, true);
  assert.equal(dieOf('red').getAttribute('aria-label'), 'Your die, showing 3');
  fireEvent.click(dieOf('red'));
  assert.equal(gameCalls('/moves').length, 1);
  fireEvent.click(tokenAt('red:0'));
  await waitFor(() => assert.equal(diceStatus(), 'Your turn'));
  assert.deepEqual(['red', 'green', 'blue', 'yellow'].map(colour => seatOf(colour).querySelector('.game-die')?.dataset.face), ['3', '5', '2', undefined]);
  assert.equal(dieOf('green').getAttribute('aria-label'), 'Aarav’s die, showing 5');
  assert.ok(screen.getByRole('button', { name: 'Roll dice' }) === dieOf('red'));
});

test('companions’ turns saved together are shown one player, one roll and one move at a time', async () => {
  ludoPace(0.1);
  games.state.dice = [6, 3, 2];
  const match = ludoMatch({ turn: 1 }, trio);
  const letThemPlay = holdCompanions();
  await openLudo(match);
  const { stop } = watch(() => [seatNames().join('+'), diceStatus(), faceOf('green'), faceOf('blue')]);
  letThemPlay();
  await waitFor(() => assert.equal(diceStatus(), 'Your turn'), { timeout: 5000 });
  const seen = stop();
  const story = seen.map(([who, status]) => `${who}: ${status}`).filter((line, index, all) => line !== all[index - 1]);
  assert.deepEqual(story.slice(story.indexOf('Aarav: Aarav is rolling…')), ['Aarav: Aarav is rolling…', 'Aarav: Aarav rolled a 6', 'Aarav: Aarav brought a token out and rolls again',
    'Aarav: Aarav rolls again', 'Aarav: Aarav is rolling…', 'Aarav: Aarav rolled a 3', 'Aarav: Aarav moved 3',
    'Maa: Maa’s turn', 'Maa: Maa is rolling…', 'Maa: Maa rolled a 2 and couldn’t move', 'Dev: Your turn']);
  for (const [who, status, aarav, maa] of seen) {
    if (status === 'Aarav is rolling…') assert.notEqual(aarav, '3', 'the number shows only once the die has landed');
    if (who === 'Aarav' || /Maa’s turn|Maa is rolling/.test(status)) assert.equal(maa, null, 'Maa’s die is blank until it lands');
  }
  assert.deepEqual(['green', 'blue'].map(faceOf), ['3', '2']);
  assert.equal(gameCalls('/companion-move').length, 1, 'one saved answer, played back');
  assert.equal(gameCalls('/moves').length + gameCalls('/chat').length + requests.length, 0);
});

test('the user’s die waits until companions’ turns have been shown, or skipped', async () => {
  games.state.dice = [3, 6, 5];
  await openLudo(ludoMatch({ tokens: [[4, -1, -1, -1], yardRow()], turn: 1 }));
  await waitFor(() => assert.equal(diceStatus(), 'Aarav is rolling…'), { timeout: 3000 });
  assert.equal(games.state.matches.get('match-1').table.turn, 0, 'the server has already passed the turn');
  assert.ok(!screen.queryByRole('button', { name: 'Roll dice' }));
  assert.ok(dieOf('blue').querySelector('.game-die-rolling'));
  assert.equal(document.querySelectorAll('.game-die-rolling').length, 1);
  fireEvent.click(dieOf('red'));
  assert.equal(gameCalls('/moves').length, 0);
  fireEvent.click(screen.getByRole('button', { name: 'Skip animation' }));
  assert.equal(faceOf('blue'), '3');
  fireEvent.click(screen.getByRole('button', { name: 'Roll dice' }));
  await waitFor(() => assert.equal(gameCalls('/moves').length, 1));
});

test('a companion is shown thinking only when they have a choice of tokens', async () => {
  ludoPace(0.15);
  games.state.dice = [3, 2];
  const letThemPlay = holdCompanions();
  await openLudo(ludoMatch({ tokens: [yardRow(), [2, 20, -1, -1], yardRow()], turn: 1 }, trio));
  const { stop } = watch(diceStatus);
  letThemPlay();
  await waitFor(() => assert.equal(diceStatus(), 'Your turn'), { timeout: 4000 });
  const seen = stop();
  assert.deepEqual(seen.slice(seen.indexOf('Aarav rolled a 3')).slice(0, 4), ['Aarav rolled a 3', 'Aarav is choosing a token…', 'Aarav rolled a 3', 'Aarav moved 3']);
  assert.ok(!seen.some(status => /^Maa is (?!rolling)/.test(status)), 'Maa had nothing to choose');
});

test('a captured token goes back to its yard after the one that took it lands', async () => {
  ludoPace(0.2);
  games.state.dice = [3, 1];
  const letThemPlay = holdCompanions();
  // Aarav plays blue, so 23 on his path and 49 on the user's are the same square.
  await openLudo(ludoMatch({ tokens: [[49, -1, -1, -1], [20, -1, -1, -1]], turn: 1 }));
  const place = key => tokenAt(key).style.cssText.match(/[\d.]+(?=%)/g).map(Number);
  // Tokens sharing a square sit a little apart, so this is "within one square", a fifteenth of the board.
  const together = (a, b) => a.every((at, axis) => Math.abs(at - b[axis]) < 100 / 15);
  const { stop } = watch(() => [place('blue:0'), place('red:0'), tokenAt('red:0').className.includes('captured')]);
  letThemPlay();
  await waitFor(() => assert.equal(faceOf('blue'), '1'), { timeout: 5000 });
  const seen = stop();
  const sentHome = seen.findIndex(([, , captured]) => captured);
  const landed = seen.findIndex(([walker, taken]) => together(walker, taken));
  assert.ok(landed > 1 && landed < sentHome, 'the capturing token walks to the square first');
  for (const [, taken] of seen.slice(0, sentHome)) assert.ok(together(taken, seen[0][1]), 'the captured one waits there');
  assert.ok(!together(seen[sentHome][1], seen[0][1]), 'then goes back to its yard');
});

test('pausing freezes a companion’s turn and resuming carries on from there', async () => {
  games.state.dice = [2];
  const match = ludoMatch({ turn: 1 });
  await openLudo(match);
  await waitFor(() => assert.equal(diceStatus(), 'Aarav is rolling…'), { timeout: 3000 });
  fireEvent.click(matchButton('Pause'));
  await waitFor(() => assert.equal(diceStatus(), 'Paused'));
  assert.ok(!document.querySelector('.game-die-rolling'));
  await act(() => new Promise(resolve => setTimeout(resolve, 1200)));
  assert.equal(faceOf('blue'), null, 'the roll stays hidden while paused');
  assert.equal(match.status, 'paused');
  fireEvent.click(matchButton('Resume'));
  await waitFor(() => assert.equal(diceStatus(), 'Aarav is rolling…'));
  await waitFor(() => assert.equal(diceStatus(), 'Aarav rolled a 2 and couldn’t move'), { timeout: 3000 });
  await waitFor(() => assert.equal(diceStatus(), 'Your turn'), { timeout: 3000 });
  assert.equal(gameCalls('/companion-move').length, 1);
});

test('leaving during a companion’s turn cancels it, and coming back shows the saved table at once', async () => {
  games.state.dice = [6, 4];
  const match = ludoMatch({ turn: 1 });
  const { unmount } = await openLudo(match);
  await waitFor(() => assert.equal(diceStatus(), 'Aarav is rolling…'), { timeout: 3000 });
  unmount();
  const { setTimeout: later } = globalThis;
  let timers = 0;
  globalThis.setTimeout = (...rest) => { timers += 1; return later(...rest); };
  try {
    await new Promise(resolve => later(resolve, 1000));
  } finally {
    globalThis.setTimeout = later;
  }
  assert.equal(timers, 0, 'the turn doesn’t keep running off screen');
  await openLudo(match);
  assert.equal(diceStatus(), 'Your turn');
  assert.equal(faceOf('blue'), '4');
  const { stop } = watch(() => [diceStatus(), tokenAt('blue:0')?.style.cssText]);
  await act(() => new Promise(resolve => setTimeout(resolve, 900)));
  assert.deepEqual(stop().slice(1), [], 'nothing is replayed');
  assert.equal(gameCalls('/companion-move').length, 1);
  assert.equal(gameCalls('/moves').length, 0);
});

test('restarting during a companion’s turn leaves nothing of it behind', async () => {
  games.state.dice = [6, 4, 2];
  const match = ludoMatch({ turn: 1 });
  await openLudo(match);
  await waitFor(() => assert.equal(diceStatus(), 'Aarav is rolling…'), { timeout: 3000 });
  fireEvent.click(matchButton('Restart'));
  fireEvent.click(within(await screen.findByRole('dialog', { name: 'Start over?' })).getByRole('button', { name: 'Start over' }));
  await waitFor(() => assert.equal(window.location.search, '?match=match-2'));
  assert.equal(faceOf('blue'), null);
  const { stop } = watch(diceStatus);
  await waitFor(() => assert.equal(diceStatus(), 'Your turn'), { timeout: 4000 });
  assert.ok(stop().every(status => !/6|4/.test(status)), 'only the new match’s roll is shown');
  assert.equal(faceOf('blue'), '2');
});

test('ending a match during a companion’s turn shows the result straight away', async () => {
  await openLudo(ludoMatch({ turn: 1 }));
  await waitFor(() => assert.equal(diceStatus(), 'Aarav is rolling…'), { timeout: 3000 });
  fireEvent.click(matchButton('End match'));
  fireEvent.click(within(screen.getByRole('dialog', { name: 'End this match?' })).getByRole('button', { name: 'End match' }));
  assert.ok(await screen.findByText('Match ended early'));
  assert.ok(!document.querySelector('.game-die-rolling'));
  assert.ok(!screen.queryByRole('button', { name: 'Skip animation' }));
});

test('an answer that arrives late doesn’t undo a newer one', async () => {
  systemReduceMotion = true;
  const match = ludoMatch({ tokens: [[4, 10, -1, -1], yardRow()] });
  const stale = games.view(match);
  await openLudo(match);
  games.state.dice = [3, 1];
  fireEvent.click(dieOf('red'));
  await screen.findByRole('button', { name: 'Move token 1, lands 49 from home' });
  games.state.failures.push({ path: '/moves', status: 200, body: stale });
  fireEvent.click(screen.getByRole('button', { name: 'Move token 1, lands 49 from home' }));
  await waitFor(() => assert.equal(gameCalls('/moves').length, 2));
  assert.equal(diceStatus(), 'You rolled a 3', 'the saved roll stays');
  fireEvent.click(await screen.findByRole('button', { name: 'Move token 1, lands 49 from home' }));
  await waitFor(() => assert.deepEqual(match.table.tokens[0], [7, 10, -1, -1]));
  await waitFor(() => assert.equal(diceStatus(), 'Your turn'));
});

test('a companion’s line appears with the step it is about, and the table keeps talking during turns', async () => {
  ludoPace(0.5);
  games.state.dice = [6, 3, 2];
  games.state.ludoReactions = [{ event: 'ludo_six', speaker: 'aarav', seq: 1 }];
  const letThemPlay = holdCompanions();
  await openLudo(ludoMatch({ turn: 1 }, trio));
  const talk = within(screen.getByRole('region', { name: 'Table talk' }));
  const { stop } = watch(() => [diceStatus(), Boolean(talk.queryByText('aarav: ludo_six'))]);
  letThemPlay();
  await waitFor(() => assert.equal(diceStatus(), 'Aarav is rolling…'), { timeout: 3000 });
  fireEvent.change(talk.getByRole('textbox', { name: 'Message everyone' }), { target: { value: 'Come on, Aarav' } });
  fireEvent.click(talk.getByRole('button', { name: 'Send' }));
  await talk.findByText('Good luck with your next move!');
  assert.notEqual(diceStatus(), 'Your turn', 'the reply didn’t wait for the turn, or hold it up');
  await waitFor(() => assert.equal(diceStatus(), 'Your turn'), { timeout: 6000 });
  const seen = stop();
  const spoken = seen.findIndex(([, said]) => said);
  assert.ok(seen.slice(0, spoken).some(([status]) => status === 'Aarav rolled a 6'), 'not before the six is seen');
  assert.ok(seen.slice(spoken).some(([status]) => status === 'Aarav moved 3'), 'and not held back to the end');
  assert.equal(talk.getAllByText('aarav: ludo_six').length, 1);
  assert.equal(gameCalls('/chat').length, 1, 'only the message the user sent');
});

test('the speed is kept on this device and changes only how long things take', async () => {
  games.state.dice = [2, 3];
  const match = ludoMatch();
  const { unmount } = await openLudo(match);
  const speed = () => screen.getByRole('combobox', { name: 'Speed' });
  assert.equal(speed().value, 'normal');
  const calls = games.state.calls.length;
  fireEvent.change(speed(), { target: { value: 'fast' } });
  assert.equal(JSON.parse(localStorage.getItem(`saathi_preferences:${testAccount.id}`)).gameSpeed, 'fast');
  assert.equal(games.state.calls.length, calls, 'nothing is sent about speed');

  // The durations asked for, rather than the time taken, which depends on how busy the machine is.
  const { stop } = watch(() => [diceStatus(), parseInt(document.querySelector('.ludo-board-frame').style.getPropertyValue('--step'), 10)]);
  const { setTimeout: later } = globalThis;
  const waits = [];
  globalThis.setTimeout = (done, ms, ...rest) => { waits.push(ms); return later(done, ms, ...rest); };
  try {
    fireEvent.click(dieOf('red'));
    await waitFor(() => assert.equal(gameCalls('/companion-move').length, 1));
    await waitFor(() => assert.equal(diceStatus(), 'Your turn'));
  } finally {
    globalThis.setTimeout = later;
  }
  const [, rolling] = stop().find(([status]) => status === 'Aarav is rolling…');
  assert.ok(rolling < 600, `rolling takes at least 600 ms at Normal, and took ${rolling}`);
  assert.ok(waits.includes(rolling), 'the turn moves on when its animation ends');
  assert.deepEqual(match.moves.map(move => move.action.value), [2, 3], 'the dice are the same');
  unmount();
  await openLudo(match);
  assert.equal(speed().value, 'fast');
  fireEvent.change(speed(), { target: { value: 'relaxed' } });
  assert.equal(speed().value, 'relaxed');
});

test('with reduced motion companions still take turns, with nothing spinning or walking', async () => {
  systemReduceMotion = true;
  games.state.dice = [6, 3, 2];
  window.history.replaceState(null, '', `/play-together?match=${ludoMatch({ turn: 1 }, trio).id}`);
  ludoPace(0.1);
  const letThemPlay = holdCompanions();
  render(React.createElement(App));
  await screen.findByRole('group', { name: 'Ludo board' });
  const { stop } = watch(() => [seatNames().join('+'), diceStatus(), Boolean(document.querySelector('.game-die-rolling, .ludo-token-hopping, .ludo-token-captured'))]);
  letThemPlay();
  await waitFor(() => assert.equal(diceStatus(), 'Your turn'), { timeout: 4000 });
  const seen = stop();
  assert.ok(seen.every(([, , motion]) => !motion));
  assert.deepEqual([...new Set(seen.map(([who]) => who))], ['Aarav', 'Maa', 'Dev']);
  for (const status of ['Aarav rolled a 6', 'Aarav moved 3', 'Maa rolled a 2 and couldn’t move']) assert.ok(seen.some(([, shown]) => shown === status), status);
});

test('the keyboard is given the user’s die again when their turn comes round', async () => {
  systemReduceMotion = true;
  games.state.dice = [2, 3];
  await openLudo(ludoMatch());
  dieOf('red').focus();
  fireEvent.click(dieOf('red'));
  dieOf('red').blur();   // browsers drop focus from a disabled button
  await waitFor(() => assert.equal(gameCalls('/companion-move').length, 1));
  await waitFor(() => assert.ok(document.activeElement === dieOf('red')));
  assert.equal(dieOf('red').getAttribute('aria-label'), 'Roll dice');
});

// --- Ludo: the board and table talk, without the turn and move panels ---

const tablePanel = () => document.querySelector('.game-board-panel');
const sidebar = () => document.querySelector('.game-table-conversation');
const destinations = () => [...document.querySelectorAll('.ludo-destination')].map(cell => cell.dataset.cell);
const turnDetail = () => document.querySelector('.ludo-turn-status p + p')?.textContent;

test('the sidebar holds table talk alone, and everything a turn needs is at the table', async () => {
  games.state.dice = [6, 2];
  await openLudo(ludoMatch({}, trio));
  const onlyTalk = () => {
    assert.equal(sidebar().children.length, 1);
    assert.ok(sidebar().firstChild === screen.getByRole('region', { name: 'Table talk' }));
    assert.ok(!document.querySelector('.game-table-controls'));
  };
  onlyTalk();
  assert.ok(!screen.queryByRole('heading', { name: 'Recent moves' }));
  assert.ok(!screen.queryByRole('group', { name: 'Tokens you can move' }));
  assert.equal(turnDetail(), 'Tap your die to roll.');
  for (const part of ['.ludo-turn', '.seat-die:enabled', '.ludo-board']) assert.ok(tablePanel().querySelector(part), part);

  fireEvent.click(dieOf('red'));
  fireEvent.click(await within(tablePanel()).findByRole('button', { name: 'Skip animation' }));
  await waitFor(() => assert.equal(diceStatus(), 'You rolled a 6'));
  onlyTalk();
  fireEvent.click(tokenAt('red:1'));
  await waitFor(() => assert.equal(diceStatus(), 'Roll again'));
  assert.deepEqual(games.state.matches.get('match-1').moves.map(step => step.action.type), ['roll', 'move'], 'the match keeps its history');
  // Hidden from view, but still there for anyone who can't see the board.
  const moves = screen.getByRole('region', { name: 'Recent moves' });
  assert.ok(moves.classList.contains('sr-only'));
  assert.deepEqual(within(moves).getAllByRole('listitem').map(item => item.textContent), ['You rolled a 6', 'You brought a token out and roll again']);
});

test('the speed is with the match controls, and works while the match is paused', async () => {
  systemReduceMotion = true;
  const match = ludoMatch();
  const { unmount } = await openLudo(match);
  const controls = () => within(screen.getByRole('group', { name: 'Match controls' }));
  const speed = () => controls().getByRole('combobox', { name: 'Speed' });
  assert.deepEqual([...speed().options].map(option => option.textContent), ['Relaxed', 'Normal', 'Fast']);
  assert.equal(screen.getAllByRole('combobox').length, 1);
  fireEvent.click(matchButton('Pause'));
  await waitFor(() => assert.equal(diceStatus(), 'Paused'));
  fireEvent.change(speed(), { target: { value: 'fast' } });
  unmount();
  await openLudo(match);
  assert.equal(diceStatus(), 'Paused');
  assert.equal(speed().value, 'fast');
  fireEvent.click(matchButton('End match'));
  fireEvent.click(within(screen.getByRole('dialog', { name: 'End this match?' })).getByRole('button', { name: 'End match' }));
  await screen.findByText('Match ended early');
  assert.ok(!controls().queryByRole('combobox'), 'there is nothing left to speed up');
});

test('every token that can move is chosen on the board, and shows where it would land', async () => {
  systemReduceMotion = true;
  const match = ludoMatch({ phase: 'move', dice: 3, tokens: [[4, 20, -1, 56], yardRow()] });
  await openLudo(match);
  assert.deepEqual(movableTokens(), ['Move token 1, lands 49 from home', 'Move token 2, lands 33 from home']);
  for (const token of ['red:2', 'red:3', 'blue:0']) assert.ok(tokenAt(token).disabled, token);
  const both = destinations();
  assert.equal(both.length, 2, 'with nothing pointed at, every choice is shown');
  assert.equal(turnDetail(), 'Choose a token to move.');

  fireEvent.mouseEnter(tokenAt('red:1'));
  const [second] = destinations();
  assert.deepEqual(destinations(), [second]);
  assert.equal(turnDetail(), 'Choose a token to move. This one lands 33 from home.');
  fireEvent.mouseLeave(tokenAt('red:1'));
  fireEvent.mouseEnter(tokenAt('red:0'));
  assert.deepEqual([...destinations(), second].sort(), both.sort());
  assert.equal(turnDetail(), 'Choose a token to move. This one lands 49 from home.');
  fireEvent.mouseLeave(tokenAt('red:0'));
  fireEvent.mouseEnter(tokenAt('blue:0'));
  assert.deepEqual(destinations().sort(), both.sort(), 'someone else’s token is not a choice');

  fireEvent.click(tokenAt('red:1'));
  await waitFor(() => assert.deepEqual(match.table.tokens[0], [4, 23, -1, 56]));
  assert.deepEqual(gameCalls('/moves').map(call => call.body.action), [{ type: 'move', token: 1 }]);
  assert.deepEqual(destinations(), []);
});

test('tokens sharing a square with others can each be chosen', async () => {
  systemReduceMotion = true;
  // Blue's path crosses the user's safe square 8 at its own 34, so four tokens share it.
  for (const token of [0, 2]) {
    games = createGameServer();
    const match = ludoMatch({ phase: 'move', dice: 2, tokens: [[8, 30, 8, -1], [34, 34, -1, -1]] });
    const { unmount } = await openLudo(match);
    const shared = ['red:0', 'red:2', 'blue:0', 'blue:1'].map(tokenAt);
    assert.ok(shared.every(item => item.classList.contains('ludo-token-stacked')));
    assert.equal(new Set(shared.map(item => item.style.cssText)).size, 4, 'all four can be seen');
    assert.deepEqual(shared.map(item => item.disabled), [false, false, true, true]);
    assert.equal(destinations().length, 2, 'the two that share a square land together');
    fireEvent.click(tokenAt(`red:${token}`));
    await waitFor(() => assert.equal(match.table.tokens[0][token], 10));
    unmount();
  }
});

test('a tap just beside a token moves it, and a tap further off does nothing', async () => {
  systemReduceMotion = true;
  const match = ludoMatch({ phase: 'move', dice: 2, tokens: [[4, 20, -1, -1], yardRow()] });
  await openLudo(match);
  const place = (token, x) => { tokenAt(token).getBoundingClientRect = () => ({ left: x - 10, top: 90, width: 20, height: 20 }); };
  place('red:0', 100);
  place('red:1', 140);
  const board = document.querySelector('.ludo-board');
  const tap = (clientX, clientY = 100) => fireEvent.click(board.querySelector('.ludo-cell'), { clientX, clientY });
  tap(100, 130);
  tap(170);
  assert.equal(gameCalls('/moves').length, 0);
  tap(122);   // within reach of both, and nearer the second
  await waitFor(() => assert.deepEqual(match.table.tokens[0], [4, 22, -1, -1]));
  tap(122);
  assert.equal(gameCalls('/moves').length, 1, 'nothing can move until the next roll');
});

test('the keyboard rolls, then is given the first token that can move', async () => {
  systemReduceMotion = true;
  games.state.dice = [3];
  await openLudo(ludoMatch({ tokens: [[-1, 4, 20, -1], yardRow()] }));
  dieOf('red').focus();
  fireEvent.click(dieOf('red'));
  dieOf('red').blur();   // browsers drop focus from a disabled button
  await waitFor(() => assert.ok(document.activeElement === tokenAt('red:1')));
  assert.deepEqual(movableTokens(), ['Move token 2, lands 49 from home', 'Move token 3, lands 33 from home']);
});

test('a problem, and the result, are shown at the table rather than in the sidebar', async () => {
  systemReduceMotion = true;
  games.state.dice = [1];
  await openLudo(ludoMatch({ tokens: [[56, 56, 56, 55], yardRow()] }));
  games.state.failures.push('network');
  fireEvent.click(dieOf('red'));
  const alert = within(await within(tablePanel()).findByRole('alert'));
  fireEvent.click(alert.getByRole('button', { name: 'Try again' }));
  const shown = [];
  const { scrollIntoView } = HTMLElement.prototype;
  HTMLElement.prototype.scrollIntoView = function () { shown.push(this.className); };
  try {
    fireEvent.click(await screen.findByRole('button', { name: 'Move token 4, gets home' }));
    assert.ok(await within(tablePanel()).findByRole('heading', { name: 'You won!' }));
    assert.equal(shown.filter(name => name.includes('ludo-result')).length, 1, 'the result is brought into view');
  } finally {
    HTMLElement.prototype.scrollIntoView = scrollIntoView;
  }
  assert.ok(!document.querySelector('.ludo-turn'));
  assert.equal(sidebar().children.length, 1);
  assert.ok(within(tablePanel()).getByRole('button', { name: 'Rematch' }));
});

test('table talk follows new lines, unless the user is reading older ones', async () => {
  systemReduceMotion = true;
  games.state.dice = [6, 2];
  games.state.ludoReactions = [{ event: 'ludo_six', speaker: 'aarav' }, { event: 'ludo_safe', speaker: 'aarav' }];
  await openLudo(ludoMatch());
  const log = screen.getByRole('log', { name: 'Table talk with Aarav' });
  await within(log).findByText('aarav: match_started');
  Object.defineProperty(log, 'scrollHeight', { value: 900 });
  Object.defineProperty(log, 'clientHeight', { value: 300 });
  fireEvent.click(dieOf('red'));
  await within(log).findByText('aarav: ludo_six');
  assert.equal(log.scrollTop, 900);

  log.scrollTop = 120;
  fireEvent.scroll(log);
  fireEvent.click(tokenAt('red:0'));
  await within(log).findByText('aarav: ludo_safe');
  assert.equal(log.scrollTop, 120, 'stays with what the user is reading');

  fireEvent.change(screen.getByRole('textbox', { name: 'Message Aarav' }), { target: { value: 'Ready?' } });
  fireEvent.click(screen.getByRole('button', { name: 'Send' }));
  await within(log).findByText('Ready?');
  assert.equal(log.scrollTop, 900, 'their own message brings it back');
});

test('sound settings start off and belong to the table', async () => {
  systemReduceMotion = true;
  await openLudo(ludoMatch());
  fireEvent.click(screen.getByRole('button', { name: 'Sound and voice settings' }));
  const settings = within(screen.getByRole('dialog', { name: 'Sound and voice' }));
  assert.equal(settings.getByRole('switch', { name: /Game sounds/ }).checked, false);
  assert.equal(settings.getByRole('switch', { name: /Read companion reactions/ }).checked, false);
  fireEvent.click(settings.getByRole('button', { name: 'Done', exact: true }));
  assert.equal(screen.queryByRole('dialog', { name: 'Sound and voice' }), null);
});

async function recordLoungeNote() {
  fireEvent.click(await screen.findByRole('button', { name: 'Record voice note' }));
  await screen.findByText('Listening · recording a voice note');
  fireEvent.click(screen.getByRole('button', { name: 'Stop recording' }));
  await screen.findByText('Voice note ready to send');
}

test('Voice Lounge records, transcribes and plays one note in the existing conversation', async () => {
  features.voiceLounge = true;
  window.history.replaceState(null, '', '/voice-lounge');
  seedChats([savedChat('voice-existing', 'friend', 'Our previous conversation')]);
  let release;
  holdReply = { persona: 'aarav', promise: new Promise(resolve => { release = resolve; }) };
  loungeAudio = 'dGVzdA==';
  render(React.createElement(App));
  await screen.findByRole('heading', { name: 'Aarav' });
  assert.ok(screen.getByText('Voice-message mode'));
  assert.equal(screen.queryByText(/is speaking/), null);
  fireEvent.click(screen.getByRole('button', { name: 'Voice settings' }));
  const settings = within(screen.getByRole('dialog', { name: 'Voice settings' }));
  assert.equal(settings.getByRole('combobox', { name: 'Reply voice' }).value, 'companion');
  fireEvent.change(settings.getByRole('combobox', { name: 'Speaking speed' }), { target: { value: '0.85' } });
  fireEvent.click(settings.getByRole('button', { name: 'Done' }));
  await recordLoungeNote();
  assert.equal(trackStops, 1);
  fireEvent.click(screen.getByRole('button', { name: 'Send voice note' }));
  await screen.findByText('Processing your voice note…');
  assert.equal(requests[0].voice_mode, 'companion');
  assert.equal(requests[0].conversation_id, 'voice-existing');
  release();
  const transcript = within(screen.getByRole('region', { name: 'Transcript' }));
  await transcript.findByText('My recorded thought');
  assert.ok(transcript.getByText('I hear you. Tell me more.'));
  const player = transcript.getByRole('button', { name: 'Play voice note' }).closest('.audio-player').querySelector('audio');
  assert.equal(player.playbackRate, 0.85);
  fireEvent.play(player);
  fireEvent.playing(player);
  await screen.findByText('Aarav is speaking');
  fireEvent.click(screen.getByRole('button', { name: 'Mute speaker' }));
  assert.equal(player.muted, true);
  assert.equal(screen.queryByText('Aarav is speaking'), null);
  fireEvent.change(screen.getByRole('slider', { name: /Speaker volume/ }), { target: { value: '35' } });
  assert.equal(player.volume, 0.35);
  const history = screen.getByText('Conversation history').closest('details');
  history.open = true;
  fireEvent(history, new window.Event('toggle'));
  assert.ok(within(history).getByText('Our previous conversation'));
});

test('Voice Lounge mutes the microphone and releases it when the companion changes', async () => {
  features.voiceLounge = true;
  window.history.replaceState(null, '', '/voice-lounge');
  render(React.createElement(App));
  fireEvent.click(await screen.findByRole('button', { name: 'Record voice note' }));
  await screen.findByText('Listening · recording a voice note');
  fireEvent.click(screen.getByRole('button', { name: 'Mute microphone' }));
  assert.equal(microphoneTrack.enabled, false);
  assert.ok(screen.getByText('Microphone muted · recording continues'));
  fireEvent.click(screen.getByRole('button', { name: 'Mute microphone' }));
  assert.equal(microphoneTrack.enabled, true);
  fireEvent.change(screen.getByRole('combobox', { name: 'Switch companion' }), { target: { value: 'kabir' } });
  await screen.findByRole('heading', { name: 'Kabir' });
  assert.equal(trackStops, 1);
  assert.equal(requests.length, 0);
  fireEvent.click(screen.getByRole('button', { name: 'Voice settings' }));
  const settings = within(screen.getByRole('dialog', { name: 'Voice settings' }));
  assert.equal(settings.getByRole('combobox', { name: 'Reply voice' }).value, 'text');
  assert.equal(settings.getAllByRole('option').filter(option => option.closest('select').value === 'text').length, 1);
});

test('ending Voice Lounge during processing keeps the sent turn in history without reopening the session', async () => {
  features.voiceLounge = true;
  window.history.replaceState(null, '', '/voice-lounge');
  let release;
  holdReply = { persona: 'aarav', promise: new Promise(resolve => { release = resolve; }) };
  loungeAudio = 'dGVzdA==';
  render(React.createElement(App));
  await recordLoungeNote();
  fireEvent.click(screen.getByRole('button', { name: 'Send voice note' }));
  await screen.findByText('Processing your voice note…');
  fireEvent.click(screen.getByRole('button', { name: 'End conversation' }));
  assert.ok(screen.getByText('Voice session ended'));
  release();
  await waitFor(() => assert.match(localStorage.getItem(`saathi_chats:${testAccount.id}`), /My recorded thought/));
  assert.equal(within(screen.getByRole('region', { name: 'Transcript' })).queryByRole('button', { name: 'Play voice note' }), null);
  assert.ok(screen.getByText('Voice session ended'));
});


// Turn reliability: ids, retries, cancellation, interrupted turns and recovery -------------

function storedMessages() {
  return JSON.parse(localStorage.getItem(`saathi_chats:${testAccount.id}`))[0].messages;
}

test('a failed reply can be retried once with the same turn id and no duplicate message', async () => {
  chatFailures = [{ status: 502, body: { detail: 'Groq could not complete the request. Please try again later.', code: 'provider_error' } }];
  render(React.createElement(App));
  await enterChat();
  send('Exams worry me');
  const alert = await messages().findByRole('alert');
  assert.match(alert.textContent, /Groq could not complete the request/);
  assert.equal(storedMessages().filter(item => item.from === 'me').length, 1);
  fireEvent.click(messages().getByRole('button', { name: 'Retry' }));
  await messages().findByText('I hear you. Tell me more.');
  assert.equal(messages().queryByRole('alert'), null);
  assert.equal(requests.length, 2);
  assert.match(requests[0].turn_id, /^[A-Za-z0-9_-]{8,64}$/);
  assert.equal(requests[1].turn_id, requests[0].turn_id);
  assert.equal(requests[1].message, 'Exams worry me');
  assert.deepEqual(storedMessages().slice(1).map(item => [item.from, item.text, item.status]), [
    ['me', 'Exams worry me', undefined], ['bot', 'I hear you. Tell me more.', undefined]]);
  send('Another thought');
  await waitFor(() => assert.equal(requests.length, 3));
  assert.notEqual(requests[2].turn_id, requests[0].turn_id);
});

test('limits that retrying cannot fix offer only removal', async () => {
  chatFailures = [{ status: 429, body: { detail: 'You’ve reached today’s message limit. It resets at midnight UTC.', code: 'usage_limit_reached' }, headers: { 'Retry-After': '3600' } }];
  render(React.createElement(App));
  await enterChat();
  send('One more message');
  assert.match((await messages().findByRole('alert')).textContent, /today’s message limit/);
  assert.equal(messages().queryByRole('button', { name: 'Retry' }), null);
  fireEvent.click(messages().getByRole('button', { name: 'Remove' }));
  assert.equal(messages().queryByText('One more message'), null);
  assert.equal(storedMessages().some(item => item.text === 'One more message'), false);
});

test('stopping a slow reply frees the conversation, and a retry keeps the turn id', async () => {
  let reply;
  holdReply = { persona: 'aarav', promise: new Promise(resolve => { reply = resolve; }) };
  render(React.createElement(App));
  await enterChat();
  send('Are you there?');
  await messages().findByRole('status', { name: 'Aarav is typing…' });
  fireEvent.click(messages().getByRole('button', { name: 'Stop waiting' }));
  assert.match((await messages().findByRole('alert')).textContent, /You stopped waiting for this reply/);
  assert.equal(messages().queryByRole('status'), null);
  fireEvent.click(messages().getByRole('button', { name: 'Retry' }));
  await messages().findByRole('status', { name: 'Aarav is typing…' });
  reply();
  await messages().findByText('I hear you. Tell me more.');
  await waitFor(() => assert.equal(messages().queryByRole('status'), null));
  assert.equal(messages().getAllByText('I hear you. Tell me more.').length, 1);
  assert.equal(requests.length, 2);
  assert.equal(requests[1].turn_id, requests[0].turn_id);
});

test('a turn interrupted by closing the page can be retried after reopening', async () => {
  let reply;
  holdReply = { persona: 'aarav', promise: new Promise(resolve => { reply = resolve; }) };
  const view = render(React.createElement(App));
  await enterChat();
  send('Sent just before closing');
  await messages().findByRole('status', { name: 'Aarav is typing…' });
  view.unmount();
  reply();
  holdReply = undefined;
  assert.equal(storedMessages().find(item => item.from === 'me').status, 'sending');
  replyExtras = { reply: 'The reply I already wrote.', replayed: true };
  render(React.createElement(App));
  await enterChat();
  assert.match((await messages().findByRole('alert')).textContent, /page closed or reloaded/);
  fireEvent.click(messages().getByRole('button', { name: 'Retry' }));
  await messages().findByText('The reply I already wrote.');
  assert.equal(requests.at(-1).turn_id, requests[0].turn_id);
  assert.equal(messages().queryByText('I hear you. Tell me more.'), null);
});

test('an interrupted voice note explains it must be recorded again', async () => {
  seedChats([{ id: 'voice-thread', personaKey: 'aarav', updatedAt: Date.now(), messages: [
    { id: 'note', from: 'me', text: 'Voice note', voice: true, turnId: 'turn-voice-1', status: 'sending', createdAt: Date.now() }] }]);
  render(React.createElement(App));
  await enterChat();
  assert.match((await messages().findByRole('alert')).textContent, /Record it again/);
  assert.equal(messages().queryByRole('button', { name: 'Retry' }), null);
});

test('a busy conversation is retried automatically after Retry-After', async () => {
  chatFailures = [{ status: 409, body: { detail: 'Your previous message in this conversation is still being answered.', code: 'turn_in_progress' }, headers: { 'Retry-After': '1' } }];
  render(React.createElement(App));
  await enterChat();
  send('Second message');
  await messages().findByText('I hear you. Tell me more.', {}, { timeout: 3000 });
  assert.equal(requests.length, 2);
  assert.equal(requests[1].turn_id, requests[0].turn_id);
  assert.equal(messages().queryByRole('alert'), null);
});

test('messages written offline wait for the connection, then send once', async () => {
  online = false;
  render(React.createElement(App));
  await enterChat();
  send('Written on the train');
  await messages().findByRole('status', { name: 'Waiting for your connection…' });
  assert.equal(requests.length, 0);
  online = true;
  window.dispatchEvent(new window.Event('online'));
  await messages().findByText('I hear you. Tell me more.');
  assert.equal(requests.length, 1);
});

test('temporary chats send recent turns from this device because nothing is saved on the server', async () => {
  localStorage.setItem(`saathi_preferences:${testAccount.id}`, JSON.stringify({ remember: false }));
  render(React.createElement(App));
  await enterChat();
  send('My sister’s wedding is next week');
  await messages().findByText('I hear you. Tell me more.');
  send('I’m nervous about my speech');
  await waitFor(() => assert.equal(requests.length, 2));
  assert.equal(requests[0].remember, false);
  assert.deepEqual(requests[1].history.slice(-2), [
    { role: 'user', text: 'My sister’s wedding is next week' }, { role: 'assistant', text: 'I hear you. Tell me more.' }]);
});

test('simultaneous turns with different companions keep separate ids and threads', async () => {
  let reply;
  holdReply = { persona: 'aarav', promise: new Promise(resolve => { reply = resolve; }) };
  render(React.createElement(App));
  await enterChat();
  send('For Aarav');
  await messages().findByRole('status', { name: 'Aarav is typing…' });
  await enterChat('Meera');
  send('For Meera');
  await messages().findByText('I hear you. Tell me more.');
  reply();
  await within(companions().getByRole('button', { name: /^Aarav / })).findByText('Unread reply');
  assert.notEqual(requests[0].turn_id, requests[1].turn_id);
  assert.notEqual(requests[0].conversation_id, requests[1].conversation_id);
  const chats = JSON.parse(localStorage.getItem(`saathi_chats:${testAccount.id}`));
  for (const [persona, text] of [['aarav', 'For Aarav'], ['meera', 'For Meera']]) {
    const thread = chats.find(chat => chat.personaKey === persona);
    assert.deepEqual(thread.messages.slice(1).map(item => item.text), [text, 'I hear you. Tell me more.']);
  }
});

test('a Voice Lounge note that failed is re-sent with the same turn and replaces its failed entry', async () => {
  features.voiceLounge = true;
  window.history.replaceState(null, '', '/voice-lounge');
  seedChats([savedChat('voice-existing', 'friend', 'Our previous conversation')]);
  chatFailures = [{ status: 504, body: { detail: 'Groq took too long to respond. Please try again.', code: 'provider_timeout' } }];
  render(React.createElement(App));
  await screen.findByRole('heading', { name: 'Aarav' });
  await recordLoungeNote();
  fireEvent.click(screen.getByRole('button', { name: 'Send voice note' }));
  assert.match((await screen.findByRole('alert')).textContent, /Groq took too long/);
  fireEvent.click(screen.getByRole('button', { name: 'Send voice note' }));
  const transcript = within(screen.getByRole('region', { name: 'Transcript' }));
  await transcript.findByText('My recorded thought');
  assert.equal(requests.length, 2);
  assert.equal(requests[1].turn_id, requests[0].turn_id);
  const voiceNotes = storedMessages().filter(item => item.voice);
  assert.deepEqual(voiceNotes.map(item => [item.text, item.status]), [['My recorded thought', undefined]]);
});

// --- Chess ---

const square = name => document.querySelector(`[data-square="${name}"]`);
const pieceOn = name => document.querySelector(`.chess-man:not(.chess-man-leaving)[data-man$=" ${name}"]`)?.dataset.man.slice(0, -3) ?? null;
const movesListed = () => [...document.querySelectorAll('.chess-moves li')].map(row => row.textContent);
const marked = kind => [...document.querySelectorAll(`.chess-square.chess-${kind}`)].map(node => node.dataset.square).sort();
const cardOf = name => [...document.querySelectorAll('.table-seat')].find(seat => seat.querySelector('strong').textContent === name);
const yourTurn = () => waitFor(() => assert.equal(diceStatus(), 'Your turn'));
const dialogButton = (dialog, name) => within(screen.getByRole('dialog', { name: dialog })).getByRole('button', { name });

function chessMatch(fields = {}) {
  return games.createChess({ companion: 'aarav', difficulty: 'medium', first: 'human', ...fields });
}

// As for Ludo, tests that aren't about animation ask for reduced motion and get its pauses shortened.
async function openChess(match) {
  if (systemReduceMotion) ludoPace(0.02);
  window.history.replaceState(null, '', `/play-together?match=${match.id}`);
  const view = render(React.createElement(App));
  await screen.findByRole('group', { name: /^Chess board/ });
  return view;
}

function playPiece(from, to) {
  fireEvent.click(square(from));
  fireEvent.click(square(to));
}

// A promise and the function that settles it, for holding a request back.
function gate() {
  let release;
  const promise = new Promise(resolve => { release = resolve; });
  return { promise, release };
}

test('choosing Black in chess setup starts a saved match that the companion opens', async () => {
  systemReduceMotion = true;
  ludoPace(0.02);
  window.history.replaceState(null, '', '/play-together?companion=aarav');
  render(React.createElement(React.StrictMode, null, React.createElement(App)));
  fireEvent.click(await screen.findByRole('button', { name: 'Play Chess' }));
  const setup = within(await screen.findByRole('dialog', { name: 'Set up Chess' }));
  assert.equal((await setup.findByRole('radio', { name: 'Medium' })).checked, true);
  assert.deepEqual(within(setup.getByRole('group', { name: 'Difficulty' })).getAllByRole('radio').map(level => level.value), ['easy', 'medium', 'hard', 'expert']);
  assert.equal(setup.queryByRole('group', { name: 'Who goes first' }), null);
  const colour = within(setup.getByRole('group', { name: 'Your colour' }));
  assert.deepEqual(colour.getAllByRole('radio').map(option => option.checked), [true, false, false]);
  fireEvent.click(setup.getByRole('radio', { name: 'Expert' }));
  fireEvent.click(colour.getByRole('radio', { name: 'Black' }));
  fireEvent.click(setup.getByRole('button', { name: 'Start match' }));

  await screen.findByRole('group', { name: 'Chess board, with black at the bottom' });
  const [create] = games.state.calls.filter(call => call.method === 'POST' && call.path === '/matches');
  assert.deepEqual({ ...create.body, request_id: undefined }, { game: 'chess', companion: 'aarav', difficulty: 'expert', first: 'companion', request_id: undefined });
  await yourTurn();
  assert.deepEqual(gameCalls('/companion-move').map(call => call.body), [{ version: 1 }], 'asked once, even under StrictMode');
  assert.equal(pieceOn('e4'), 'white pawn');
  assert.deepEqual(movesListed(), ['1. e4']);
  assert.equal(document.querySelector('.chess-square').dataset.square, 'h1', 'turned round for Black');
  assert.ok(screen.getByText('Expert', { selector: '.game-tag' }));
  assert.equal(requests.length, 0);
});

test('a chess game is played by tapping squares, and only the move is sent', async () => {
  systemReduceMotion = true;
  await openChess(chessMatch());
  assert.equal(diceStatus(), 'Your turn');
  assert.equal(document.querySelectorAll('.chess-man').length, 32);
  assert.ok(screen.getByText('You have the white pieces.'));

  fireEvent.click(square('e7'));
  assert.deepEqual(marked('selected'), [], 'the companion’s pieces can’t be picked up');
  fireEvent.click(square('e2'));
  assert.deepEqual(marked('selected'), ['e2']);
  assert.deepEqual(marked('target'), ['e3', 'e4']);
  assert.equal(screen.getByRole('button', { name: 'e4, empty, can move here' }).getAttribute('aria-disabled'), 'false');
  fireEvent.click(square('e2'));
  assert.deepEqual(marked('selected'), [], 'tapping again puts it down');
  fireEvent.click(square('e2'));
  fireEvent.click(square('e5'));
  assert.deepEqual([marked('selected'), gameCalls('/moves').length], [[], 0]);

  playPiece('e2', 'e4');
  assert.equal(pieceOn('e4'), 'white pawn', 'shown before the server answers');
  assert.equal(diceStatus(), 'Aarav is plotting something…');
  await yourTurn();
  assert.equal(pieceOn('e5'), 'black pawn');
  assert.deepEqual(marked('last'), ['e5', 'e7']);
  assert.ok(cardOf('Dev').getAttribute('aria-current'));
  playPiece('f1', 'c4');
  await waitFor(() => assert.deepEqual(movesListed(), ['1. e4 e5', '2. Bc4 Nc6']));
  await yourTurn();
  playPiece('d1', 'h5');
  await waitFor(() => assert.equal(pieceOn('f6'), 'black knight'));
  await yourTurn();
  fireEvent.click(square('h5'));
  assert.ok(marked('capture').includes('f7'));
  fireEvent.click(square('f7'));
  assert.ok(await screen.findByRole('heading', { name: 'You won!' }));
  assert.ok(screen.getByText('Checkmate in 4 moves. Nicely played.'));
  assert.equal(pieceOn('f7'), 'white queen');
  assert.ok(cardOf('Dev').textContent.includes('+1'));
  assert.ok(within(cardOf('Dev')).getByRole('img', { name: 'Taken: pawn' }));
  assert.deepEqual(marked('checked'), ['e8']);
  assert.ok(await screen.findByText('aarav: chess_win'));

  const sent = gameCalls('/moves').map(call => call.body);
  assert.deepEqual(sent.map(body => body.action), ['e2e4', 'f1c4', 'd1h5', 'h5f7'].map(uci => ({ uci })));
  for (const body of sent) assert.deepEqual(Object.keys(body).sort(), ['action', 'action_id', 'version']);
  assert.equal(gameCalls('/companion-move').length, 3);
  fireEvent.click(square('f7'));
  assert.deepEqual(marked('selected'), []);
  assert.equal(screen.queryByRole('button', { name: 'Resign' }), null);
  assert.equal(requests.length, 0);

  fireEvent.click(screen.getAllByRole('button', { name: 'Back to games' })[0]);
  const record = await recordOf('Chess');
  await waitFor(() => assert.equal(record.getByText('Won').nextSibling.textContent, '1'));
  assert.equal(record.getByText('Drawn').nextSibling.textContent, '0');
  assert.ok(within(screen.getByRole('region', { name: 'Recently played' })).getByRole('button', { name: 'Open Chess with Aarav, You won' }));
});

test('the chess board works from the keyboard', async () => {
  systemReduceMotion = true;
  await openChess(chessMatch());
  const focusable = [...document.querySelectorAll('.chess-square')].filter(node => node.tabIndex === 0);
  assert.deepEqual(focusable.map(node => node.dataset.square), ['e1'], 'one stop for the whole board');
  act(() => focusable[0].focus());
  const press = key => fireEvent.keyDown(document.activeElement, { key });
  press('ArrowDown');
  assert.equal(document.activeElement.dataset.square, 'e1', 'stays on the board');
  press('ArrowUp');
  assert.equal(document.activeElement.dataset.square, 'e2');
  assert.equal(document.activeElement.tabIndex, 0);
  fireEvent.click(document.activeElement);
  assert.equal(document.activeElement.getAttribute('aria-label'), 'e2, white pawn, selected');
  press('Escape');
  assert.deepEqual(marked('selected'), []);
  fireEvent.click(document.activeElement);
  press('ArrowUp');
  press('ArrowUp');
  press('ArrowRight');
  press('ArrowLeft');
  fireEvent.click(document.activeElement);
  await yourTurn();
  assert.deepEqual(gameCalls('/moves').map(call => call.body.action), [{ uci: 'e2e4' }]);
  assert.equal(document.activeElement.dataset.square, 'e4', 'focus stays where the move was made');
  assert.equal(screen.getByRole('status').textContent, 'Aarav moved the pawn to e5. Your turn. ');
});

test('a chess piece can be dragged, and an illegal drop goes back', async () => {
  systemReduceMotion = true;
  await openChess(chessMatch());
  const board = document.querySelector('.chess-board');
  board.getBoundingClientRect = () => ({ left: 0, top: 0, width: 800, height: 800 });
  const point = name => ({ clientX: 'abcdefgh'.indexOf(name[0]) * 100 + 50, clientY: (8 - name[1]) * 100 + 50, button: 0, pointerType: 'mouse', bubbles: true });
  function drag(from, to, pointerType = 'mouse') {
    const pointer = (type, where, buttons) => fireEvent(square(from), Object.assign(new window.MouseEvent(type, { ...point(where), buttons }), { pointerType, pointerId: 1 }));
    pointer('pointerdown', from, 1);
    pointer('pointermove', to, 1);
    const dragging = document.querySelector('.chess-man-dragged')?.dataset.man ?? null;
    pointer('pointerup', to, 0);
    return dragging;
  }
  assert.equal(drag('e2', 'e6'), 'white pawn e2');
  assert.equal(pieceOn('e2'), 'white pawn');
  assert.equal(document.querySelector('.chess-man-dragged'), null);
  assert.equal(drag('e7', 'e5'), null, 'not the companion’s piece');
  assert.equal(drag('e2', 'e4', 'touch'), null, 'a finger scrolls instead');
  assert.equal(gameCalls('/moves').length, 0);
  assert.equal(drag('e2', 'e4'), 'white pawn e2');
  assert.equal(pieceOn('e4'), 'white pawn');
  await yourTurn();
  assert.deepEqual(gameCalls('/moves').map(call => call.body.action), [{ uci: 'e2e4' }]);
});

test('en passant, castling and promotion each show on the board', async () => {
  systemReduceMotion = true;
  await openChess(chessMatch({ script: 'endgame' }));
  fireEvent.click(square('e5'));
  assert.deepEqual(marked('capture'), ['d6'], 'taken in passing, onto an empty square');
  fireEvent.click(square('d6'));
  assert.equal(pieceOn('d5'), null);
  assert.equal(pieceOn('d6'), 'white pawn');
  await yourTurn();
  playPiece('e1', 'g1');
  assert.deepEqual([pieceOn('g1'), pieceOn('f1'), pieceOn('h1')], ['white king', 'white rook', null]);
  await yourTurn();

  playPiece('a7', 'a8');
  assert.equal(gameCalls('/moves').length, 2, 'waits for a choice');
  assert.deepEqual(within(screen.getByRole('dialog', { name: 'Choose a piece' })).getAllByRole('button').map(button => button.textContent), ['', 'queen', 'rook', 'bishop', 'knight']);
  fireEvent.click(dialogButton('Choose a piece', 'Close dialog'));
  assert.equal(pieceOn('a7'), 'white pawn', 'changing your mind leaves the pawn where it was');
  playPiece('a7', 'a8');
  fireEvent.click(dialogButton('Choose a piece', 'queen'));
  assert.equal(screen.queryByRole('dialog', { name: 'Choose a piece' }), null);
  assert.equal(pieceOn('a8'), 'white queen');
  await yourTurn();
  assert.deepEqual(gameCalls('/moves').map(call => call.body.action.uci), ['e5d6', 'e1g1', 'a7a8q']);
});

test('a companion’s chess move is thought about, lifted and slid into place', async () => {
  ludoPace(0.12);
  const held = gate();
  games.state.hold = { path: '/companion-move', promise: held.promise };
  games.state.chessReactions = [{}, { event: 'chess_took', seq: 2 }];
  const match = chessMatch({ script: 'lost' });
  await openChess(match);
  playPiece('f2', 'f3');
  await waitFor(() => assert.equal(gameCalls('/companion-move').length, 1));
  assert.equal(diceStatus(), 'Aarav is plotting something…');
  assert.ok(cardOf('Aarav').getAttribute('aria-current'));
  assert.equal(cardOf('Dev').getAttribute('aria-current'), null);
  fireEvent.click(square('e2'));
  assert.deepEqual(marked('selected'), [], 'nothing can be moved out of turn');

  games.state.hold = null;
  held.release();
  await waitFor(() => assert.ok(screen.getByRole('button', { name: 'Skip animation' })));
  assert.equal(pieceOn('e7'), 'black pawn', 'the move isn’t shown while it’s being thought about');
  assert.deepEqual(movesListed(), ['1. f3']);
  assert.equal(screen.queryByText('aarav: chess_took'), null);
  await waitFor(() => assert.ok(document.querySelector('.chess-man-picked')));
  assert.equal(document.querySelector('.chess-man-picked').dataset.man, 'black pawn e7');
  const id = document.querySelector('.chess-man-picked');
  await waitFor(() => assert.equal(diceStatus(), 'Aarav moved the pawn to e5.'));
  assert.equal(id.dataset.man, 'black pawn e5', 'the same element moves, so it slides');
  assert.ok(await screen.findByText('aarav: chess_took'));
  await yourTurn();
  assert.equal(screen.queryByRole('button', { name: 'Skip animation' }), null);
});

test('a companion’s checkmate isn’t given away before it’s played', async () => {
  ludoPace(0.12);
  await openChess(chessMatch({ script: 'lost', ply: 2 }));
  playPiece('g2', 'g4');
  await screen.findByRole('button', { name: 'Skip animation' });
  assert.equal(diceStatus(), 'Aarav is plotting something…');
  assert.equal(matchButton('Resign').disabled, true, 'still there, though the saved match is over');
  assert.equal(screen.queryByRole('heading', { name: 'Aarav won' }), null);
  assert.deepEqual(movesListed(), ['1. f3 e5', '2. g4']);
  assert.ok(await screen.findByRole('heading', { name: 'Aarav won' }));
  assert.equal(pieceOn('h4'), 'black queen');
  assert.deepEqual(marked('checked'), ['e1']);
  assert.ok(await screen.findByText('aarav: chess_loss'));
  assert.equal(screen.queryByRole('button', { name: 'Resign' }), null);
});

test('skipping or pausing a companion’s chess move loses nothing', async () => {
  const match = chessMatch();
  await openChess(match);
  playPiece('e2', 'e4');
  fireEvent.click(await screen.findByRole('button', { name: 'Skip animation' }));
  assert.equal(diceStatus(), 'Your turn');
  assert.equal(pieceOn('e5'), 'black pawn');

  playPiece('f1', 'c4');
  await screen.findByRole('button', { name: 'Skip animation' });
  fireEvent.click(matchButton('Pause'));
  await waitFor(() => assert.equal(diceStatus(), 'Paused'));
  assert.equal(match.status, 'paused');
  assert.equal(pieceOn('b8'), 'black knight', 'held part way');
  fireEvent.click(matchButton('Resume'));
  fireEvent.click(await screen.findByRole('button', { name: 'Skip animation' }));
  assert.equal(pieceOn('c6'), 'black knight');
  assert.equal(gameCalls('/companion-move').length, 2);
});

test('a match paused while the companion thinks keeps its board, and resuming asks again', async () => {
  systemReduceMotion = true;
  const held = gate();
  games.state.hold = { path: '/companion-move', promise: held.promise };
  const match = chessMatch();
  await openChess(match);
  playPiece('e2', 'e4');
  await waitFor(() => assert.equal(gameCalls('/companion-move').length, 1));
  fireEvent.click(matchButton('Pause'));
  await waitFor(() => assert.equal(diceStatus(), 'Paused'));
  games.state.hold = null;
  held.release();
  await waitFor(() => assert.equal(match.status, 'paused'));
  assert.equal(match.moves.length, 1, 'the late answer changes nothing');
  assert.equal(screen.queryByRole('alert'), null);
  fireEvent.click(matchButton('Resume'));
  await yourTurn();
  assert.equal(pieceOn('e5'), 'black pawn');
  assert.deepEqual(gameCalls('/companion-move').map(call => call.body.version), [2, 4]);
});

test('a chess engine that can’t answer is explained and can be asked again', async () => {
  systemReduceMotion = true;
  const detail = 'Your companion can’t think of a move right now. Your game is saved, so try again in a moment.';
  games.state.failures.push({ path: '/companion-move', status: 503, body: { detail, code: 'chess_engine_unavailable' } });
  await openChess(chessMatch());
  playPiece('e2', 'e4');
  const alert = within(await screen.findByRole('alert'));
  assert.ok(alert.getByText(detail));
  assert.equal(diceStatus(), 'Aarav’s turn');
  assert.equal(pieceOn('e4'), 'white pawn');
  assert.equal(gameCalls('/companion-move').length, 1);
  fireEvent.click(alert.getByRole('button', { name: 'Try again' }));
  await yourTurn();
  assert.equal(screen.queryByRole('alert'), null);
  assert.equal(pieceOn('e5'), 'black pawn');
});

test('a chess move that fails goes back, retries once, and gives way to a newer board', async () => {
  systemReduceMotion = true;
  const match = chessMatch();
  await openChess(match);
  games.state.failures.push({ path: '/moves', network: true });
  playPiece('e2', 'e4');
  const alert = within(await screen.findByRole('alert'));
  assert.equal(pieceOn('e2'), 'white pawn', 'nothing on the board is made up');
  fireEvent.click(alert.getByRole('button', { name: 'Try again' }));
  await waitFor(() => assert.equal(pieceOn('e5'), 'black pawn'));
  await yourTurn();
  const [failed, retried] = gameCalls('/moves').map(call => call.body);
  assert.equal(failed.action_id, retried.action_id);

  match.version += 1;      // another tab
  playPiece('f1', 'c4');
  assert.ok(await screen.findByText('This match changed in another tab or window. Here’s the latest board.'));
  assert.equal(pieceOn('f1'), 'white bishop');
  assert.equal(match.moves.length, 2, 'the stale move was not applied');
});

test('resigning asks first, works while the companion thinks, and counts as a loss', async () => {
  systemReduceMotion = true;
  const held = gate();
  games.state.hold = { path: '/companion-move', promise: held.promise };
  const match = chessMatch();
  await openChess(match);
  playPiece('e2', 'e4');
  await waitFor(() => assert.equal(gameCalls('/companion-move').length, 1));
  fireEvent.click(matchButton('Resign'));
  fireEvent.click(dialogButton('Resign this game?', 'Keep playing'));
  assert.equal(gameCalls('/moves').length, 1);
  match.version += 1;      // the companion's move landed just before
  fireEvent.click(matchButton('Resign'));
  assert.ok(screen.getByText('It counts as a win for Aarav. To stop without a result, choose End match instead.'));
  fireEvent.click(dialogButton('Resign this game?', 'Resign'));
  assert.ok(await screen.findByRole('heading', { name: 'Aarav won' }));
  assert.ok(screen.getByText('You resigned. There’s always another game.'));
  held.release();
  assert.equal(match.outcome, 'loss');
  assert.deepEqual(gameCalls('/moves').slice(1).map(call => [call.body.action.type, call.body.version]), [['resign', 2], ['resign', 3]]);
  await waitFor(() => assert.equal(screen.queryByRole('alert'), null));
  assert.equal(matchButton('Sound and voice settings').disabled, false);
});

test('a draw is offered once, and the companion’s answer is shown', async () => {
  systemReduceMotion = true;
  const match = chessMatch({ ply: 2 });
  await openChess(match);
  fireEvent.click(screen.getByRole('button', { name: 'Offer draw' }));
  fireEvent.click(dialogButton('Offer a draw?', 'Offer draw'));
  assert.ok(await screen.findByText('Aarav would rather play on.', { selector: '.ludo-turn-status p' }));
  assert.equal(diceStatus(), 'Your turn');
  assert.equal(screen.queryByRole('button', { name: 'Offer draw' }), null, 'not again straight away');
  assert.equal(match.status, 'active');

  cleanup();
  games.state.drawAgreed = true;
  await openChess(chessMatch({ ply: 2 }));
  fireEvent.click(screen.getByRole('button', { name: 'Offer draw' }));
  fireEvent.click(dialogButton('Offer a draw?', 'Offer draw'));
  assert.ok(await screen.findByRole('heading', { name: 'It’s a draw' }));
  assert.ok(screen.getByText('You both agreed to call it even.'));
  assert.deepEqual(gameCalls('/moves').map(call => call.body.action), [{ type: 'offer_draw' }, { type: 'offer_draw' }]);
});

test('a repeated position can be claimed as a draw, now or by announcing the move', async () => {
  systemReduceMotion = true;
  await openChess(chessMatch({ script: 'repeat', ply: 8 }));
  assert.ok(screen.getByText('You can claim a draw.'));
  assert.equal(screen.queryByRole('button', { name: 'Offer draw' }), null);
  fireEvent.click(screen.getByRole('button', { name: 'Claim draw' }));
  fireEvent.click(dialogButton('Claim a draw?', 'Claim draw'));
  assert.ok(await screen.findByText('The same position came up three times.'));

  cleanup();
  await openChess(chessMatch({ script: 'repeat', first: 'companion', ply: 7 }));
  fireEvent.click(screen.getByRole('button', { name: 'Claim draw' }));
  assert.equal(within(screen.getByRole('dialog', { name: 'Claim a draw?' })).getByRole('combobox', { name: 'Move' }).value, 'f6g8');
  fireEvent.click(dialogButton('Claim a draw?', 'Claim draw'));
  assert.ok(await screen.findByRole('heading', { name: 'It’s a draw' }));
  assert.deepEqual(gameCalls('/moves').map(call => call.body.action), [{ type: 'claim_draw' }, { type: 'claim_draw', uci: 'f6g8' }]);
});

test('a chess match survives a reload, ends without a result, and restarts with colours swapped', async () => {
  systemReduceMotion = true;
  const match = chessMatch({ companion: 'meera' });
  const { unmount } = await openChess(match);
  playPiece('e2', 'e4');
  await yourTurn();
  unmount();
  await openChess(match);
  assert.deepEqual(movesListed(), ['1. e4 e5']);
  assert.equal(diceStatus(), 'Your turn');
  fireEvent.click(matchButton('End match'));
  fireEvent.click(dialogButton('End this match?', 'End match'));
  assert.ok(await screen.findByRole('heading', { name: 'Match ended early' }));
  assert.equal(match.outcome, null);
  fireEvent.click(screen.getByRole('button', { name: 'Play again' }));
  await screen.findByRole('group', { name: 'Chess board, with black at the bottom' });
  await yourTurn();
  assert.equal(window.location.search, '?match=match-2');
  assert.equal(pieceOn('e4'), 'white pawn', 'Meera opens this time');

  fireEvent.click(matchButton('Restart'));
  assert.ok(screen.getByText(/a new one starts with Meera\. You’ll have the white pieces\./));
  fireEvent.click(dialogButton('Start over?', 'Keep playing'));
  assert.equal(games.state.matches.size, 2);
});

test('a page reopened on the companion’s chess turn asks for its move, and a paused one waits', async () => {
  systemReduceMotion = true;
  const match = chessMatch({ ply: 1 });
  match.status = 'paused';
  const { unmount } = await openChess(match);
  assert.equal(diceStatus(), 'Paused');
  assert.equal(gameCalls('/companion-move').length, 0);
  unmount();
  match.status = 'active';
  window.history.replaceState(null, '', '/play-together');
  render(React.createElement(App));
  const saved = within(await screen.findByRole('region', { name: 'Saved matches' }));
  const resume = await saved.findByRole('button', { name: 'Resume Chess with Aarav, In progress' });
  assert.ok(resume.querySelector('.chess-mini'));
  fireEvent.click(resume);
  await yourTurn();
  assert.deepEqual(movesListed(), ['1. e4 e5']);
  assert.equal(gameCalls('/companion-move').length, 1);
});

test('a finished chess game can be saved as a PGN file', async () => {
  systemReduceMotion = true;
  let saved;
  const { createObjectURL, revokeObjectURL } = URL;
  Object.assign(URL, { createObjectURL: blob => { saved = blob; return 'blob:chess'; }, revokeObjectURL() {} });
  const click = window.HTMLAnchorElement.prototype.click;
  let link;
  window.HTMLAnchorElement.prototype.click = function () { link = this; };
  try {
    await openChess(chessMatch({ ply: 2 }));
    fireEvent.click(matchButton('Resign'));
    fireEvent.click(dialogButton('Resign this game?', 'Resign'));
    fireEvent.click(await screen.findByRole('button', { name: 'Save game (PGN)' }));
    await waitFor(() => assert.ok(link));
    assert.equal(link.download, 'joyside-ai-chess-2026-12-01.pgn');
    assert.match(await saved.text(), /1\. e4 e5/);
    assert.equal(requests.length, 0);
  } finally {
    Object.assign(URL, { createObjectURL, revokeObjectURL });
    window.HTMLAnchorElement.prototype.click = click;
  }
});

test('chess table talk goes to the one companion and stays off the board', async () => {
  systemReduceMotion = true;
  games.state.chatReplies = ['I was hoping you’d miss that.'];
  await openChess(chessMatch());
  assert.equal(document.querySelectorAll('.game-conversation').length, 1);
  assert.equal(document.querySelector('.game-table-controls'), null, 'table talk is the only panel beside the board');
  assert.equal(screen.queryByRole('group', { name: 'Who to write to' }), null);
  write('Did you see that coming?');
  assert.ok(await screen.findByText('I was hoping you’d miss that.'));
  const [chat] = gameCalls('/chat');
  assert.deepEqual(Object.keys(chat.body).sort(), ['history', 'message', 'turn_id']);
  assert.deepEqual(chat.body.history, [{ role: 'assistant', text: 'aarav: match_started' }]);
  assert.equal(diceStatus(), 'Your turn');
  playPiece('e2', 'e4');
  await yourTurn();
  assert.deepEqual(said().map(([who]) => who), ['Aarav', 'You', 'Aarav']);

  games.state.failures.push({ path: '/chat', network: true });
  write('One more thing');
  const failed = within((await screen.findByText(/Couldn’t reach JoySide AI/)).closest('.game-table-message'));
  fireEvent.click(failed.getByRole('button', { name: 'Retry' }));
  await waitFor(() => assert.equal(said().length, 5));
  const turns = gameCalls('/chat').slice(1).map(call => call.body.turn_id);
  assert.equal(turns[0], turns[1]);
});

async function openQuiz(match) {
  window.history.replaceState(null, '', `/play-together?match=${match.id}`);
  render(React.createElement(App));
  await screen.findByRole('heading', { name: 'Quiz Battle', level: 1 });
}

function quizMatch(setup = {}, companions = ['aarav']) {
  return games.createQuiz({ opponents: companions.map(companion => ({ companion })), quiz: { category: 'mixed', length: 2, ...setup } });
}

const answerList = () => within(screen.getByRole('list', { name: 'Answers' }));
const quizHeadline = () => document.querySelector('.quiz-status .game-dice-status')?.textContent;
// Each seat as [name, points, what it shows under the name].
const quizScores = () => [...document.querySelectorAll('.quiz-seat')].map(seat =>
  [seat.querySelector('strong').textContent, seat.querySelector('.quiz-points').textContent, seat.querySelector('small')?.textContent ?? '']);

// Opens every question in turn and answers it with `option`, until the result shows.
async function answerEvery(length, option = 'b') {
  for (let number = 1; number <= length; number += 1) {
    fireEvent.click(screen.getByRole('button', { name: number === 1 ? /Start the quiz/ : /Next question/ }));
    fireEvent.click(await screen.findByRole('button', { name: new RegExp(`^${option.toUpperCase()}: Choice ${option.toUpperCase()} for ${number}$`) }));
    await waitFor(() => assert.ok(document.querySelector('.quiz-option[data-right], .quiz-result')));
  }
  await waitFor(() => assert.ok(document.querySelector('.quiz-result')));
}

test('Quiz Battle sets up with a category and a length instead of a difficulty', async () => {
  window.history.replaceState(null, '', '/play-together');
  render(React.createElement(App));
  fireEvent.click(await screen.findByRole('button', { name: 'Play Quiz Battle' }));
  const setup = within(await screen.findByRole('dialog', { name: 'Set up Quiz Battle' }));
  await setup.findByRole('radio', { name: 'Aarav' });
  for (const legend of ['Difficulty', 'Who goes first', 'Your colour']) assert.equal(setup.queryByRole('group', { name: legend }), null);
  assert.deepEqual(within(setup.getByRole('group', { name: 'Category' })).getAllByRole('radio').map(radio => radio.getAttribute('aria-label')),
    ['Surprise Me', 'Movie Trivia', 'Guess the Movie', 'Guess the Object', 'Back to Childhood', 'Brain Teasers']);
  assert.equal(setup.getByRole('radio', { name: 'Surprise Me' }).checked, true);
  assert.equal(setup.getByRole('radio', { name: 'Classic, 10 questions' }).checked, true);
  fireEvent.click(setup.getByRole('radio', { name: '3 players' }));
  for (const name of ['Aarav', 'Meera']) fireEvent.click(setup.getByRole('checkbox', { name }));
  fireEvent.click(setup.getByRole('radio', { name: 'Brain Teasers' }));
  fireEvent.click(setup.getByRole('radio', { name: 'Quick, 5 questions' }));
  fireEvent.click(setup.getByRole('button', { name: /Start match/ }));

  await screen.findByRole('heading', { name: '5 questions from Brain Teasers' });
  const [create] = games.state.calls.filter(call => call.method === 'POST');
  assert.deepEqual({ ...create.body, request_id: undefined }, { game: 'quiz-battle', difficulty: 'standard',
    opponents: [{ companion: 'aarav' }, { companion: 'meera' }], quiz: { category: 'brain-teasers', length: 5 }, request_id: undefined });
  assert.equal(window.location.search, '?match=match-1');
  assert.deepEqual(quizScores(), [['Dev (you)', '0', ''], ['Aarav', '0', ''], ['Meera', '0', '']]);
  assert.ok(screen.getByRole('button', { name: /Start the quiz/ }));
  assert.equal(requests.length, 0);
});

test('everyone answers the same quiz question, and the reveal, scores and result come from the server', async () => {
  games.state.quizPicks = [['b', 'c'], ['a', null]];
  await openQuiz(quizMatch({}, ['aarav', 'meera']));
  assert.ok(await tableTalk().findByText('aarav: match_started'));
  fireEvent.click(screen.getByRole('button', { name: /Start the quiz/ }));
  await screen.findByRole('heading', { name: 'Movie Trivia question 1?' });
  assert.equal(screen.getByRole('timer').getAttribute('aria-label'), '30 seconds left');
  assert.equal(quizHeadline(), 'Choose an answer');
  assert.equal(matchButton('Pause').disabled, true);
  assert.equal(document.querySelector('.quiz-option[data-right]'), null, 'nothing marks the answer while the question is open');
  fireEvent.click(answerList().getByRole('button', { name: 'B: Choice B for 1' }));

  await waitFor(() => assert.equal(quizHeadline(), 'Right answer!'));
  assert.equal(screen.queryByRole('timer'), null);
  assert.equal(document.querySelector('.quiz-option[data-right]').textContent, 'Choice B for 1, the right answer, chosen by you and Aarav');
  assert.ok(screen.getByText('The answer was B: Choice B for 1. You got it right. Aarav got it right. Meera chose C.'));
  assert.deepEqual(quizScores(), [['Dev (you)', '100', '+100'], ['Aarav', '100', '+100'], ['Meera', '0', 'Wrong']]);

  fireEvent.click(screen.getByRole('button', { name: /Next question/ }));
  await screen.findByRole('heading', { name: 'Guess the Movie question 2?' });
  fireEvent.keyDown(window, { key: '3' });
  const title = await screen.findByRole('heading', { name: 'You tied with Aarav' });
  await waitFor(() => assert.equal(document.activeElement, title));
  assert.ok(screen.getByText('You answered 1 of 2 right.'));
  assert.deepEqual([...document.querySelectorAll('.quiz-ranking .ludo-place')].map(place => place.textContent), ['1st', '1st', '3rd']);
  assert.equal(document.querySelectorAll('.quiz-review li').length, 2);
  assert.ok(await tableTalk().findByText('aarav: draw'));
  assert.deepEqual(gameCalls('/moves').map(call => call.body.action),
    [{ type: 'next' }, { type: 'answer', option: 'b' }, { type: 'next' }, { type: 'answer', option: 'c' }]);
  for (const move of gameCalls('/moves')) assert.deepEqual(Object.keys(move.body).sort(), ['action', 'action_id', 'version']);

  fireEvent.click(screen.getByRole('button', { name: 'Change companions' }));
  const setup = within(await screen.findByRole('dialog', { name: 'Set up Quiz Battle' }));
  await waitFor(() => assert.equal(document.activeElement, setup.getByRole('checkbox', { name: 'Aarav' })));
  assert.ok(['Aarav', 'Meera'].every(name => setup.getByRole('checkbox', { name }).checked));
  assert.equal(setup.getByRole('radio', { name: 'Surprise Me' }).checked, true);
  fireEvent.click(setup.getByRole('button', { name: 'Cancel' }));

  const record = await recordOf('Quiz Battle');
  await waitFor(() => assert.equal(record.getByText('Drawn').nextSibling.textContent, '1'));
  assert.ok(record.getByText(/Sharing first place counts as a draw\./));
  const recent = within(screen.getByRole('region', { name: 'Recently played' }));
  assert.ok(recent.getByRole('button', { name: 'Open Quiz Battle with Aarav and Meera, Shared first place · 100 points' }));
  assert.equal(requests.length, 0);
});

test('a quiz question that runs out of time is closed by the server, without the user’s answer', async () => {
  await openQuiz(quizMatch());
  games.state.quizDeadline = 0;
  fireEvent.click(screen.getByRole('button', { name: /Start the quiz/ }));
  await waitFor(() => assert.equal(quizHeadline(), 'Time ran out'));
  assert.ok(screen.getByText('Time ran out before you answered. The answer was B: Choice B for 1.'));
  assert.deepEqual(quizScores(), [['Dev (you)', '0', 'No answer'], ['Aarav', '100', '+100']]);
  assert.equal(gameCalls('/moves').filter(call => call.body.action.type === 'answer').length, 0);
  assert.equal(gameCalls('/companion-move').length, 1);
});

test('quiz table talk waits while a question is open, and pausing waits for the reveal', async () => {
  games.state.chatReplies = ['Good luck!', 'Not telling.'];
  await openQuiz(quizMatch({ length: 3 }));
  fireEvent.click(screen.getByRole('button', { name: /Start the quiz/ }));
  await screen.findByRole('heading', { name: 'Movie Trivia question 1?' });
  assert.equal(matchButton('Pause').disabled, true);
  assert.ok(tableTalk().getByText('While a question is open, messages wait until it closes.'));
  write('Is it B?');
  assert.ok(await tableTalk().findByText('Sends when this question closes'));
  assert.equal(gameCalls('/chat').length, 0);
  fireEvent.click(answerList().getByRole('button', { name: 'A: Choice A for 1' }));
  assert.ok(await tableTalk().findByText('Good luck!'));
  assert.equal(tableTalk().queryByText('Sends when this question closes'), null);
  assert.equal(gameCalls('/chat')[0].body.message, 'Is it B?');

  // Another tab has opened the next question: the message waits for the match to move on.
  games.state.failures.push({ path: '/chat', status: 409, body: { detail: 'Table talk opens again once this question closes.', code: 'question_open' } });
  write('Was it B?');
  await waitFor(() => assert.equal(gameCalls('/companion-move').length, 1));
  for (let turn = 0; turn < 20; turn += 1) await act(() => new Promise(setImmediate));
  assert.ok(tableTalk().getByText('Sends when this question closes'));
  assert.equal(gameCalls('/chat').length, 2);

  assert.equal(matchButton('Pause').disabled, false);
  fireEvent.click(matchButton('Pause'));
  assert.ok(await tableTalk().findByText('Not telling.'));
  assert.equal(gameCalls('/chat').length, 3);
  assert.ok(screen.getByText('Paused', { selector: '.ttt-paused p' }));
  fireEvent.click(matchButton('Resume'));
  fireEvent.click(await screen.findByRole('button', { name: /Next question/ }));
  await screen.findByRole('heading', { name: 'Guess the Movie question 2?' });
});

test('after a quiz, Play again keeps the setup and Change category reopens it with everything chosen', async () => {
  games.state.quizPicks = Array(5).fill(['a', 'c']);
  await openQuiz(quizMatch({ category: 'nostalgia', length: 5 }, ['aarav', 'meera']));
  await answerEvery(5);
  const won = await screen.findByRole('heading', { name: 'You won!' });
  await waitFor(() => assert.equal(document.activeElement, won));
  assert.ok(screen.getByText('You answered 5 of 5 right, with a best run of 5.'));
  fireEvent.click(screen.getByRole('button', { name: 'Play again' }));
  await screen.findByRole('heading', { name: '5 questions from Back to Childhood' });
  assert.deepEqual(Object.keys(gameCalls('/restart')[0].body), ['request_id']);
  assert.equal(window.location.search, '?match=match-2');
  assert.deepEqual(quizScores().map(([name]) => name), ['Dev (you)', 'Aarav', 'Meera']);

  await answerEvery(5);
  await screen.findByRole('heading', { name: 'You tied with Aarav' });
  fireEvent.click(screen.getByRole('button', { name: 'Change category' }));
  const setup = within(await screen.findByRole('dialog', { name: 'Set up Quiz Battle' }));
  const chosen = setup.getByRole('radio', { name: 'Back to Childhood' });
  await waitFor(() => assert.equal(document.activeElement, chosen));
  assert.equal(chosen.checked, true);
  assert.equal(setup.getByRole('radio', { name: 'Quick, 5 questions' }).checked, true);
  assert.equal(setup.getByRole('radio', { name: '3 players' }).checked, true);
  fireEvent.click(setup.getByRole('radio', { name: 'Brain Teasers' }));
  fireEvent.click(setup.getByRole('button', { name: /Start match/ }));
  await screen.findByRole('heading', { name: '5 questions from Brain Teasers' });
  const create = games.state.calls.filter(call => call.path === '/matches' && call.method === 'POST').at(-1);
  assert.deepEqual({ ...create.body, request_id: undefined }, { game: 'quiz-battle', difficulty: 'standard',
    opponents: [{ companion: 'aarav' }, { companion: 'meera' }], quiz: { category: 'brain-teasers', length: 5 }, request_id: undefined });
});

test('a paused quiz is listed with its category and progress, and resumes at the reveal', async () => {
  const match = quizMatch({ category: 'movie-clue', length: 5 }, ['aarav', 'meera']);
  fakeQuiz.openNext(match.quiz, 30000);
  fakeQuiz.answer(match.quiz, 'b');
  fakeQuiz.close(match.quiz);
  match.status = 'paused';
  window.history.replaceState(null, '', '/play-together');
  render(React.createElement(App));
  const saved = within(await screen.findByRole('region', { name: 'Saved matches' }));
  const row = await saved.findByRole('button', { name: 'Resume Quiz Battle with Aarav and Meera, Paused · question 1 of 5' });
  assert.match(row.textContent, /Guess the Movie/);
  fireEvent.click(row);
  await screen.findByRole('heading', { name: 'Guess the Movie question 1?' });
  assert.ok(screen.getByText('Paused', { selector: '.ttt-paused p' }));
  assert.equal(screen.queryByRole('button', { name: /Next question/ }), null);
  fireEvent.click(matchButton('Resume'));
  assert.ok(await screen.findByRole('button', { name: /Next question/ }));
  assert.deepEqual(quizScores().map(([, points]) => points), ['100', '100', '0']);
});


// --- Truth or Dare --------------------------------------------------------------------------

async function openTruth(match) {
  window.history.replaceState(null, '', `/play-together?match=${match.id}`);
  render(React.createElement(App));
  await screen.findByRole('heading', { name: 'Truth or Dare', level: 1 });
}

const truthMatch = (companions = ['papa', 'maa']) => games.createTruth({ opponents: companions.map(companion => ({ companion })) });
// Each line of the conversation as [speaker, text].
const truthLines = () => [...document.querySelectorAll('.tod-log .game-table-message')].map(item =>
  [item.querySelector('strong').firstChild.textContent, item.querySelector('p:last-of-type').textContent]);
const truthStatus = () => document.querySelector('.tod-status h2')?.textContent;

function challenge(label, text) {
  return screen.findByLabelText(label).then(box => {
    fireEvent.change(box, { target: { value: text } });
    fireEvent.click(screen.getByRole('button', { name: /^Give (Truth|Dare)$/ }));
  });
}

test('Truth or Dare sets up with companions only: no difficulty, colour or first move', async () => {
  window.history.replaceState(null, '', '/play-together');
  render(React.createElement(App));
  fireEvent.click(await screen.findByRole('button', { name: 'Play Truth or Dare' }));
  const setup = within(await screen.findByRole('dialog', { name: 'Set up Truth or Dare' }));
  await setup.findByRole('radio', { name: 'Aarav' });
  for (const legend of ['Difficulty', 'Who goes first', 'Your colour', 'Category']) assert.equal(setup.queryByRole('group', { name: legend }), null);
  fireEvent.click(setup.getByRole('radio', { name: '3 players' }));
  for (const name of ['Papa', 'Maa']) fireEvent.click(setup.getByRole('checkbox', { name }));
  fireEvent.click(setup.getByRole('button', { name: /Start match/ }));

  await screen.findByRole('heading', { name: 'Truth or Dare', level: 1 });
  const [create] = games.state.calls.filter(call => call.method === 'POST');
  assert.deepEqual({ ...create.body, request_id: undefined }, { game: 'truth-or-dare', difficulty: 'standard',
    opponents: [{ companion: 'papa' }, { companion: 'maa' }], request_id: undefined });
  assert.equal(truthStatus(), 'Ready when you are');
  assert.ok(screen.getByRole('button', { name: /Start the first turn/ }));
  assert.equal(document.querySelector('.quiz-points, .play-record-stats'), null, 'no scores anywhere');
  assert.equal(requests.length, 0);
});

test('on the user’s turn a companion asks from the bank without a model, then answers the answer', async () => {
  games.state.truthTurns = [0];
  games.state.truthLines = ['Waah, that was honest!'];
  await openTruth(truthMatch());
  fireEvent.click(screen.getByRole('button', { name: /Start the first turn/ }));
  fireEvent.click(await screen.findByRole('button', { name: 'Truth' }));
  await screen.findByText('Prompt 1: tell us something?');
  assert.ok(screen.getByText('Here’s one for you.'));
  assert.equal(truthStatus(), 'Your turn');
  assert.equal(gameCalls('/speak').length, 0, 'a bank prompt needs no model');

  fireEvent.change(screen.getByLabelText('Your answer'), { target: { value: 'I sing in the shower' } });
  fireEvent.click(screen.getByRole('button', { name: 'Answer' }));
  await screen.findByText('Waah, that was honest!');
  assert.deepEqual(truthLines().slice(-3), [['Papa', 'Prompt 1: tell us something?'], ['You', 'I sing in the shower'],
    ['Papa', 'Waah, that was honest!']]);
  assert.equal(gameCalls('/speak').length, 1);
  assert.equal(truthStatus(), 'Turn done');
  assert.ok(screen.getByRole('button', { name: /Next turn/ }));
  assert.ok(screen.getByLabelText('Keep talking'));
});

test('a dare that names another companion gets their reaction, each line asked for in turn', async () => {
  games.state.truthTurns = [1];
  games.state.truthPick = 'dare';
  games.state.truthLines = ['Sunti ho ji, umar ho chali hai.', 'Achha ji! Aaj chai khud bana lena.'];
  await openTruth(truthMatch());
  fireEvent.click(screen.getByRole('button', { name: /Start the first turn/ }));
  await screen.findByText('Papa picks Dare.');
  assert.equal(truthStatus(), 'Papa’s turn');
  await challenge('Your dare for Papa', 'Tell Maa she is getting old');
  await screen.findByText('Achha ji! Aaj chai khud bana lena.');
  assert.deepEqual(truthLines().slice(-3), [['You', 'Tell Maa she is getting old'], ['Papa', 'Sunti ho ji, umar ho chali hai.'],
    ['Maa', 'Achha ji! Aaj chai khud bana lena.']]);
  assert.deepEqual(gameCalls('/speak').map(call => call.body.version), [3, 4], 'one line at a time, each from the latest match');
});

test('the user can let another companion write the challenge', async () => {
  games.state.truthTurns = [1];
  games.state.truthLines = ['Papa, apni pehli cycle ki kahani sunao?', 'Woh toh lambi kahani hai.', 'Phir bhi sunao!'];
  await openTruth(truthMatch());
  fireEvent.click(screen.getByRole('button', { name: /Start the first turn/ }));
  fireEvent.click(await screen.findByRole('button', { name: 'Let Maa ask' }));
  await screen.findByText('Phir bhi sunao!');
  const asked = screen.getByText('Papa, apni pehli cycle ki kahani sunao?').closest('.game-table-message');
  assert.equal(asked.querySelector('.tod-tag').textContent, 'Truth for Papa');
  assert.deepEqual(truthLines().slice(-3).map(([name]) => name), ['Maa', 'Papa', 'Maa']);
});

test('a line that fails can be tried again, and Skip never waits for a line', async () => {
  games.state.truthTurns = [1, 2];
  await openTruth(truthMatch());
  fireEvent.click(screen.getByRole('button', { name: /Start the first turn/ }));
  games.state.failures.push({ path: '/speak', status: 503,
    body: { detail: 'They couldn’t answer just now. Try again, or skip ahead.', code: 'companion_unavailable' } });
  await challenge('Your truth for Papa', 'Favourite song?');
  const failed = await screen.findByText('They couldn’t answer just now. Try again, or skip ahead.');
  fireEvent.click(within(failed.closest('.ttt-failure')).getByRole('button', { name: 'Try again' }));
  await screen.findByText('Papa line 1');

  fireEvent.click(screen.getByRole('button', { name: /Next turn/ }));
  let release;
  games.state.hold = { path: '/speak', promise: new Promise(resolve => { release = resolve; }) };
  await challenge('Your truth for Maa', 'Favourite festival?');
  await screen.findByText('Maa is answering…');
  fireEvent.click(screen.getByRole('button', { name: 'Skip' }));
  await waitFor(() => assert.equal(truthStatus(), 'Skipped'));
  games.state.hold = null;
  release();
  await waitFor(() => assert.equal(screen.queryByText('Maa is answering…'), null));
  assert.equal(screen.queryByText(/Maa line/), null, 'the late line never shows');
  assert.ok(screen.getByRole('button', { name: /Next turn/ }));
});

test('ending shows a summary with nobody ranked, and the game lands in history with what was played', async () => {
  games.state.truthTurns = [0];
  await openTruth(truthMatch(['aarav']));
  fireEvent.click(screen.getByRole('button', { name: /Start the first turn/ }));
  fireEvent.click(await screen.findByRole('button', { name: 'Dare' }));
  fireEvent.change(await screen.findByLabelText('How you did the dare'), { target: { value: 'Done, in a funny voice' } });
  fireEvent.click(screen.getByRole('button', { name: 'Answer' }));
  await screen.findByText('Aarav line 1');

  fireEvent.click(screen.getByRole('button', { name: 'End game' }));
  const dialog = within(await screen.findByRole('dialog', { name: 'End the game?' }));
  fireEvent.click(dialog.getByRole('button', { name: 'End game' }));
  await screen.findByRole('heading', { name: 'Thanks for playing' });
  assert.match(document.querySelector('.tod-result').textContent, /One turn with Aarav: 1 dare/);
  assert.equal(document.querySelector('.tod-log'), null, 'nothing said is shown once the game ends');
  assert.ok(screen.getByRole('button', { name: 'Play again' }));
  assert.ok(screen.getByRole('button', { name: 'Change companions' }));

  fireEvent.click(screen.getAllByRole('button', { name: 'Back to games' })[0]);
  const recent = within(await screen.findByRole('region', { name: 'Recently played' }));
  assert.ok(await recent.findByRole('button', { name: 'Open Truth or Dare with Aarav, Finished' }));
  const record = await recordOf('Truth or Dare');
  assert.ok(record.getByText(/Nobody wins Truth or Dare/));
  assert.equal(record.queryByText('Won'), null);
});

test('a reopened game shows everything said so far and carries on a planned line', async () => {
  const match = truthMatch();
  games.state.truthTurns = [1];
  const first = await games.handle(`http://localhost:8000/games/matches/${match.id}/moves`,
    { method: 'POST', body: JSON.stringify({ action: { type: 'spin' }, version: 1, action_id: 'spin-1' }) }).then(response => response.json());
  await games.handle(`http://localhost:8000/games/matches/${match.id}/moves`,
    { method: 'POST', body: JSON.stringify({ action: { type: 'challenge', text: 'Sing for Maa' }, version: first.version, action_id: 'dare-1' }) });
  games.state.truthLines = ['La la la!', 'Bahut sundar, ji.'];
  await openTruth(match);
  await screen.findByText('Bahut sundar, ji.');
  assert.deepEqual(truthLines().map(([name]) => name), ['Papa', 'You', 'Papa', 'Maa']);
});


// --- Would You Rather -----------------------------------------------------------------------

async function openChoice(match) {
  window.history.replaceState(null, '', `/play-together?match=${match.id}`);
  render(React.createElement(App));
  await screen.findByRole('heading', { name: 'Would You Rather', level: 1 });
}

// Would You Rather's companions' lines go up without a pause unless a test is about their pacing.
function choicePace(gap) { choicePaceSettings.gap = gap; }

const choiceMatch = (companions = ['papa', 'maa']) => games.createChoice({ opponents: companions.map(companion => ({ companion })) });
const choiceStatus = () => document.querySelector('.wyr-stage .tod-status h2')?.textContent;
// What each seat says about the round, the user's first.
const seatNotes = () => [...document.querySelectorAll('.tod-seat')].map(seat => seat.querySelector('small')?.textContent ?? '');
const shares = () => [...document.querySelectorAll('.wyr-count')].map(item => item.textContent);

test('Would You Rather sets up with companions and a category, never a difficulty', async () => {
  window.history.replaceState(null, '', '/play-together');
  render(React.createElement(App));
  fireEvent.click(await screen.findByRole('button', { name: 'Play Would You Rather' }));
  const setup = within(await screen.findByRole('dialog', { name: 'Set up Would You Rather' }));
  await setup.findByRole('radio', { name: 'Aarav' });
  for (const legend of ['Difficulty', 'Who goes first', 'Your colour', 'Length']) assert.equal(setup.queryByRole('group', { name: legend }), null);
  const categories = within(setup.getByRole('group', { name: 'Category' }));
  assert.equal(categories.getByRole('radio', { name: 'Surprise Me' }).checked, true);
  fireEvent.click(setup.getByRole('radio', { name: '3 players' }));
  assert.equal(categories.getByRole('radio', { name: 'Love & romance' }).disabled, true, 'only for one companion');
  for (const name of ['Papa', 'Maa']) fireEvent.click(setup.getByRole('checkbox', { name }));
  fireEvent.click(categories.getByRole('radio', { name: 'Family & parents' }));
  fireEvent.click(setup.getByRole('button', { name: /Start match/ }));

  await screen.findByRole('heading', { name: 'Would You Rather', level: 1 });
  const [create] = games.state.calls.filter(call => call.method === 'POST');
  assert.deepEqual({ ...create.body, request_id: undefined }, { game: 'would-you-rather', difficulty: 'standard',
    opponents: [{ companion: 'papa' }, { companion: 'maa' }], would_you_rather: { category: 'family_parents' }, request_id: undefined });
  assert.equal(choiceStatus(), 'Ready when you are');
  assert.ok(screen.getByRole('button', { name: /Show the first question/ }));
  assert.equal(gameCalls('/speak').length, 0);
});

test('companions choose at once, nobody’s choice shows until the user has chosen, then all are revealed together', async () => {
  games.state.choicePicks = { papa: 'A', maa: 'B' };
  games.state.choiceLines = ['Maa ko toh pata tha!'];
  await openChoice(choiceMatch());
  fireEvent.click(screen.getByRole('button', { name: /Show the first question/ }));
  await screen.findByRole('heading', { name: 'Question 1: which would you pick?' });
  await waitFor(() => assert.deepEqual(seatNotes(), ['Choosing', 'Ready', 'Ready']));
  assert.equal(gameCalls('/speak').length, 1, 'one request asks everyone at once');
  assert.equal(screen.queryByText('Papa picks A.'), null, 'nobody’s choice shows before the reveal');
  assert.equal(choiceStatus(), 'Your choice');
  assert.deepEqual(shares(), []);

  fireEvent.click(screen.getByRole('button', { name: 'Second 1' }));
  await screen.findByText('Maa ko toh pata tha!');
  assert.deepEqual(shares(), ['1 vote · 33%', '2 votes · 67%']);
  assert.ok(screen.getByLabelText('Chosen by Papa') && screen.getByLabelText('Chosen by you and Maa'));
  assert.deepEqual(seatNotes(), ['Chose B', 'Chose A', 'Chose B']);
  assert.ok(screen.getByText('Papa picks A.') && screen.getByText('Maa picks B.'));
  assert.equal(choiceStatus(), 'Revealed');
  assert.ok(screen.getByLabelText('Talk it over'));
});

test('Would You Rather is laid out like Ludo: the question and its actions beside a single Table talk panel', async () => {
  games.state.choicePicks = { papa: 'A', maa: 'B' };
  games.state.choiceLines = ['Maa ko toh pata tha!'];
  await openChoice(choiceMatch());
  fireEvent.click(screen.getByRole('button', { name: /Show the first question/ }));
  fireEvent.click(await screen.findByRole('button', { name: 'Second 1' }));
  await screen.findByText('Maa ko toh pata tha!');

  const table = within(screen.getByRole('region', { name: 'Would You Rather table' }));
  const talk = within(screen.getByRole('region', { name: 'Table talk' }));
  assert.ok(table.getByRole('heading', { name: 'Question 1: which would you pick?' }));
  for (const name of [/Next question/, /Ask your own/]) {
    assert.ok(table.getByRole('button', { name }));
    assert.equal(talk.queryByRole('button', { name }), null);
  }
  assert.equal(screen.getAllByRole('log').length, 1, 'the conversation is shown once');
  assert.ok(talk.getByRole('log', { name: 'The game so far' }));
  assert.equal(screen.getAllByText('Maa picks B.').length, 1);
  assert.equal(table.queryByText('Maa picks B.'), null);
  assert.ok(talk.getByLabelText('Talk it over') && talk.getByRole('button', { name: 'Send' }));
  const recipients = within(talk.getByRole('group', { name: 'Who to talk to' }));
  assert.deepEqual(recipients.getAllByRole('radio').map(radio => radio.value), ['everyone', 'papa', 'maa']);
});

test('companions’ explanations go up one at a time, each after a typing pause, with no extra requests', async () => {
  choicePace([400, 400]);
  games.state.choicePicks = { papa: 'A', maa: 'B' };
  games.state.choiceLines = ['Maa ko toh pata tha!'];
  await openChoice(choiceMatch());
  fireEvent.click(screen.getByRole('button', { name: /Show the first question/ }));
  fireEvent.click(await screen.findByRole('button', { name: 'Second 1' }));

  await screen.findByText('Papa is typing…');
  assert.deepEqual(shares(), ['1 vote · 33%', '2 votes · 67%'], 'the card still reveals everyone together');
  assert.equal(screen.queryByText('Papa picks A.'), null);
  await screen.findByText('Papa picks A.');
  assert.ok(screen.getByText('Maa is typing…'));
  assert.equal(screen.queryByText('Maa picks B.'), null);
  await screen.findByText('Maa picks B.');
  await screen.findByText('Maa ko toh pata tha!');
  assert.equal(screen.queryByText(/is typing…/), null);

  const log = screen.getByRole('log', { name: 'The game so far' });
  assert.deepEqual([...log.querySelectorAll('.game-table-message strong')].map(name => name.firstChild.textContent),
    ['Papa', 'You', 'Papa', 'Maa', 'Maa'], 'in the order they were said');
  assert.equal(screen.getAllByText('Papa picks A.').length, 1);
  assert.equal(gameCalls('/speak').length, 2, 'one request for every choice and one for the reaction, as before');
});

test('moving on shows the explanations still waiting at once, each only once', async () => {
  choicePace([5000, 5000]);
  games.state.choicePicks = { papa: 'A', maa: 'B' };
  await openChoice(choiceMatch());
  fireEvent.click(screen.getByRole('button', { name: /Show the first question/ }));
  fireEvent.click(await screen.findByRole('button', { name: 'Second 1' }));
  await screen.findByText('Papa is typing…');
  assert.equal(screen.queryByText('Papa picks A.'), null);

  fireEvent.click(screen.getByRole('button', { name: /Next question/ }));
  await screen.findByRole('heading', { name: 'Question 2: which would you pick?' });
  assert.ok(screen.getByText('Papa picks A.') && screen.getByText('Maa picks B.'), 'nothing said is lost');
  assert.equal(screen.queryByText(/is typing…/), null);
  assert.equal(screen.getAllByText('Papa picks A.').length, 1);
  assert.equal(screen.getAllByText('Maa picks B.').length, 1);
});

test('a paused game holds the next explanation until it resumes', async () => {
  choicePace([300, 300]);
  games.state.choicePicks = { papa: 'A', maa: 'B' };
  await openChoice(choiceMatch());
  fireEvent.click(screen.getByRole('button', { name: /Show the first question/ }));
  fireEvent.click(await screen.findByRole('button', { name: 'Second 1' }));
  await screen.findByText('Papa is typing…');
  fireEvent.click(screen.getByRole('button', { name: 'Pause' }));
  await screen.findByRole('heading', { name: 'Paused' });
  await new Promise(done => setTimeout(done, 500));
  assert.equal(screen.queryByText('Papa picks A.'), null);
  assert.equal(screen.queryByText(/is typing…/), null);

  fireEvent.click(screen.getAllByRole('button', { name: 'Resume' })[0]);
  await screen.findByText('Papa is typing…');
  await screen.findByText('Papa picks A.');
  await screen.findByText('Maa picks B.');
});

test('a companion who couldn’t choose is never guessed: try again, or go on without them', async () => {
  games.state.choicePicks = { papa: 'A', maa: [null, null] };
  await openChoice(choiceMatch());
  fireEvent.click(screen.getByRole('button', { name: /Show the first question/ }));
  await waitFor(() => assert.deepEqual(seatNotes(), ['Choosing', 'Ready', 'Couldn’t choose']));
  fireEvent.click(screen.getByRole('button', { name: 'First 1' }));
  await waitFor(() => assert.equal(choiceStatus(), 'Almost there'));
  fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
  await waitFor(() => assert.equal(gameCalls('/speak').length, 2));
  await waitFor(() => assert.equal(screen.queryByRole('button', { name: 'Try again' }), null));
  fireEvent.click(screen.getByRole('button', { name: 'Go on without them' }));
  await screen.findByText('Couldn’t answer this one.');
  assert.deepEqual(shares(), ['2 votes · 100%', '0 votes · 0%']);
  assert.deepEqual(seatNotes(), ['Chose A', 'Chose A', 'Didn’t choose']);
});

test('the user can ask their own question of one companion, and the form checks it first', async () => {
  games.state.choicePicks = { papa: 'B' };
  await openChoice(choiceMatch());
  fireEvent.click(screen.getByRole('button', { name: 'Ask your own' }));
  const form = within(await screen.findByRole('group', { name: 'Ask your own question' }));
  fireEvent.change(form.getByLabelText('Would you rather…'), { target: { value: 'Papa, chai or coffee forever?' } });
  fireEvent.change(form.getByLabelText('Option A'), { target: { value: 'Chai' } });
  fireEvent.change(form.getByLabelText('Option B'), { target: { value: 'chai' } });
  fireEvent.click(form.getByRole('button', { name: 'Ask' }));
  assert.ok(await form.findByText('Give two different options.'));
  assert.equal(gameCalls('/moves').length, 0);

  fireEvent.change(form.getByLabelText('Option B'), { target: { value: 'Coffee' } });
  fireEvent.click(form.getByRole('radio', { name: 'Just Papa' }));
  fireEvent.click(form.getByRole('button', { name: 'Ask' }));
  await screen.findByRole('heading', { name: 'Papa, chai or coffee forever?' });
  assert.deepEqual(gameCalls('/moves')[0].body.action, { type: 'ask', question: 'Papa, chai or coffee forever?', option_a: 'Chai',
    option_b: 'Coffee', to: 'papa' });
  await screen.findByText('Maa line 1');
  assert.ok(screen.getByText('Papa picks B.') && screen.getByLabelText('Chosen by Papa'));
  assert.equal(screen.queryByRole('button', { name: 'Chai' }), null, 'only Papa chooses on a question for him');
  assert.deepEqual(seatNotes(), ['', 'Chose B', '']);
});

test('Skip never waits for the choices, and a late choice never shows', async () => {
  await openChoice(choiceMatch());
  let release;
  games.state.hold = { path: '/speak', promise: new Promise(resolve => { release = resolve; }) };
  fireEvent.click(screen.getByRole('button', { name: /Show the first question/ }));
  await screen.findByText('Papa and Maa are choosing…');
  fireEvent.click(screen.getByRole('button', { name: 'Skip' }));
  await waitFor(() => assert.equal(choiceStatus(), 'Skipped'));
  games.state.hold = null;
  release();
  await waitFor(() => assert.equal(screen.queryByText('Papa and Maa are choosing…'), null));
  assert.equal(screen.queryByText('Papa picks A.'), null, 'the late choice never shows');
  assert.ok(screen.getByRole('button', { name: /Next question/ }));
});

test('the next question can come from another category', async () => {
  await openChoice(choiceMatch(['papa']));
  fireEvent.change(screen.getByRole('combobox', { name: 'From' }), { target: { value: 'travel_adventure' } });
  fireEvent.click(screen.getByRole('button', { name: /Show the first question/ }));
  await screen.findByRole('heading', { name: 'Question 1: which would you pick?' });
  assert.deepEqual(gameCalls('/moves')[0].body.action, { type: 'next', category: 'travel_adventure' });
  assert.ok(screen.getByText('Travel & adventure', { selector: '.wyr-card-meta span' }));
});

test('a reopened game keeps choices already made hidden and asks for nothing again', async () => {
  const match = choiceMatch();
  const post = (action, body) => games.handle(`http://localhost:8000/games/matches/${match.id}/${action}`,
    { method: 'POST', body: JSON.stringify(body) }).then(response => response.json());
  const shown = await post('moves', { action: { type: 'next' }, version: 1, action_id: 'next-1' });
  await post('speak', { version: shown.version });
  const asked = gameCalls('/speak').length;
  await openChoice(match);
  await screen.findByRole('heading', { name: 'Question 1: which would you pick?' });
  assert.deepEqual(seatNotes(), ['Choosing', 'Ready', 'Ready']);
  assert.equal(gameCalls('/speak').length, asked, 'choices already made are never asked for again');
  assert.equal(screen.queryByText('Papa picks A.'), null);
});

test('ending shows a neutral summary, and the game lands in history unscored', async () => {
  await openChoice(choiceMatch(['aarav']));
  fireEvent.click(screen.getByRole('button', { name: /Show the first question/ }));
  fireEvent.click(await screen.findByRole('button', { name: 'Second 1' }));
  await screen.findByText('Aarav line 1');

  fireEvent.click(screen.getByRole('button', { name: 'End game' }));
  const dialog = within(await screen.findByRole('dialog', { name: 'End the game?' }));
  fireEvent.click(dialog.getByRole('button', { name: 'End game' }));
  await screen.findByRole('heading', { name: 'Thanks for playing' });
  const summary = document.querySelector('.wyr-result-panel').textContent;
  assert.match(summary, /One question with Aarav: 1 answered/);
  assert.match(summary, /The table split once\./);
  assert.match(summary, /no right answers and no winners/);
  assert.equal(document.querySelector('.wyr-log'), null, 'nothing chosen or said is shown once the game ends');
  assert.ok(screen.getByRole('button', { name: 'Play again' }) && screen.getByRole('button', { name: 'Change companions' }));

  fireEvent.click(screen.getAllByRole('button', { name: 'Back to games' })[0]);
  const recent = within(await screen.findByRole('region', { name: 'Recently played' }));
  assert.ok(await recent.findByRole('button', { name: 'Open Would You Rather with Aarav, Finished' }));
  const record = await recordOf('Would You Rather');
  assert.ok(record.getByText(/Nobody wins Would You Rather/));
  assert.equal(record.queryByText('Won'), null);
});


// --- 20 Questions ---------------------------------------------------------------------------

async function openMystery(match) {
  window.history.replaceState(null, '', `/play-together?match=${match.id}`);
  render(React.createElement(App));
  await screen.findByRole('heading', { name: '20 Questions', level: 1 });
}

// 20 Questions' companion lines go up without a pause unless a test is about their pacing.
function cluePace(gap) { cluePaceSettings.gap = gap; }

// A match against Aarav with the user's fridge already locked; Aarav's secret is Tiger.
const FRIDGE = { secret: 'Refrigerator', aliases: ['Fridge'], category: 'everyday_objects' };
const mysteryMatch = (setup = FRIDGE, companion = 'aarav') => games.createMystery({ companion, twenty_questions: setup });
const mysteryStatus = () => document.querySelector('.tq-stage .tod-status h2')?.textContent;
const counters = () => [...document.querySelectorAll('.tq-player-count')].map(item => item.textContent);
const cluesAbout = holder => [...document.querySelectorAll(`.tq-secret-card[data-holder="${holder}"] .tq-clues li`)].map(item => item.textContent);

async function answerAs(question, answer) {
  const buttons = within(await screen.findByRole('group', { name: question }));
  fireEvent.click(buttons.getByRole('button', { name: answer, exact: true }));
  await waitFor(() => assert.equal(Boolean(screen.queryByRole('group', { name: question })), false));
}

async function askAs(text, button = 'Ask question') {
  const box = await screen.findByRole('textbox', { name: /Ask about .*’s secret, or type your guess/ });
  fireEvent.change(box, { target: { value: text } });
  fireEvent.click(screen.getByRole('button', { name: button }));
}

test('20 Questions sets up with one companion and a category below them, never a difficulty or a mode', async () => {
  window.history.replaceState(null, '', '/play-together');
  render(React.createElement(App));
  fireEvent.click(await screen.findByRole('button', { name: 'Play 20 Questions' }));
  const setup = within(await screen.findByRole('dialog', { name: 'Set up 20 Questions' }));
  await setup.findByRole('radio', { name: 'Aarav' });
  assert.deepEqual(setup.getAllByRole('radio', { name: /players$/ }).map(radio => radio.value), ['2']);
  assert.equal(setup.queryAllByRole('checkbox').length, 0, 'one companion, chosen like a radio button');
  for (const legend of ['Difficulty', 'Who goes first', 'Your colour', 'How to play', 'Who hosts']) {
    assert.equal(Boolean(setup.queryByRole('group', { name: legend })), false);
  }
  const roster = setup.getByRole('group', { name: 'Choose a companion' });
  const category = setup.getByRole('group', { name: 'Category' });
  assert.ok(roster.compareDocumentPosition(category) & window.Node.DOCUMENT_POSITION_FOLLOWING, 'the category comes after the companions');
  const options = within(category).getAllByRole('radio');
  assert.equal(options.length, 16);
  assert.deepEqual([options[0].value, options[0].checked], ['surprise', true]);

  fireEvent.click(setup.getByRole('radio', { name: 'Aarav' }));
  fireEvent.click(setup.getByRole('radio', { name: 'Meera' }));
  assert.deepEqual(setup.getAllByRole('radio', { name: /^(Aarav|Meera)$/ }).map(radio => radio.checked), [false, true]);
  fireEvent.click(within(category).getByRole('radio', { name: 'Animals' }));
  fireEvent.click(setup.getByRole('button', { name: /Start match/ }));

  await screen.findByRole('heading', { name: '20 Questions', level: 1 });
  const [create] = games.state.calls.filter(call => call.method === 'POST');
  assert.deepEqual({ ...create.body, request_id: undefined }, { game: '20-questions', difficulty: 'standard', companion: 'meera',
    twenty_questions: { category: 'animals' }, request_id: undefined });
  assert.equal(mysteryStatus(), 'Choose your secret word');
  const form = within(screen.getByRole('group', { name: 'Your secret word' }));
  const word = form.getByLabelText('Write your secret word');
  assert.equal(word.getAttribute('placeholder'), 'For example, Elephant');
  assert.ok(form.getByLabelText(/Other names it goes by/));
  assert.equal(form.queryByRole('combobox'), null, 'the category isn’t asked for again');
  assert.ok(form.getByText('Animals', { selector: 'strong' }));
  assert.ok(screen.getByText('Animals', { selector: '.tq-category strong' }));
  assert.ok(form.getByRole('button', { name: 'Lock my secret' }) && form.getByRole('button', { name: 'Pick one for me' }));
  assert.equal(gameCalls('/speak').length, 0);
});

test('the user goes first, turns alternate, each player has a counter, and the companion can win', async () => {
  games.state.clueThreshold = 1;
  games.state.clueMoves = ['Is it found in a kitchen?', { guess: 'Fridge' }];
  games.state.clueLines = ['Good game! That was fun.'];
  await openMystery(mysteryMatch({ category: 'everyday_objects' }));
  const form = within(screen.getByRole('group', { name: 'Your secret word' }));
  assert.equal(form.getByLabelText('Write your secret word').getAttribute('placeholder'), 'For example, Umbrella');
  fireEvent.change(form.getByLabelText('Write your secret word'), { target: { value: 'Refrigerator' } });
  fireEvent.change(form.getByLabelText(/Other names it goes by/), { target: { value: 'Fridge, Frij' } });
  fireEvent.click(form.getByRole('button', { name: 'Lock my secret' }));

  await waitFor(() => assert.equal(mysteryStatus(), 'Your turn'));
  assert.deepEqual(gameCalls('/moves')[0].body.action, { type: 'secret', text: 'Refrigerator', aliases: ['Fridge', 'Frij'] });
  assert.equal(gameCalls('/speak').length, 0, 'nothing is asked of Aarav before the user’s first turn');
  assert.equal(Boolean(screen.queryByText('Refrigerator')), false, 'the secret stays hidden until asked for');
  fireEvent.click(screen.getByRole('button', { name: 'Show' }));
  assert.ok(screen.getByText('Refrigerator', { selector: '.tq-secret-text' }));
  fireEvent.click(screen.getByRole('button', { name: 'Hide' }));
  assert.ok(screen.getByText('Hidden until the game ends.'), 'Aarav’s secret is never on the page before the end');
  assert.deepEqual(counters(), ['0 / 20 used20 left', '0 / 20 used20 left']);
  assert.equal(document.querySelector('.tq-player[aria-current="true"]').textContent.includes('Your turn'), true);

  await askAs('Is it bigger than a breadbox?');
  await screen.findByRole('group', { name: 'Is it found in a kitchen?' });
  assert.ok(screen.getByText('Aarav asks about your secret'));
  assert.deepEqual(counters(), ['1 / 20 used19 left', '0 / 20 used20 left']);
  assert.deepEqual(cluesAbout('companion'), ['Is it bigger than a breadbox?No']);
  assert.equal(screen.queryByRole('textbox', { name: /Ask about/ }), null, 'the user can’t ask on Aarav’s turn');

  await answerAs('Is it found in a kitchen?', 'Yes');
  assert.deepEqual(counters(), ['1 / 20 used19 left', '1 / 20 used19 left'], 'answering costs the user nothing');
  assert.deepEqual(cluesAbout('you'), ['Is it found in a kitchen?Yes']);
  await askAs('Lion', 'Make a guess');

  await screen.findByRole('heading', { name: 'Aarav wins' });
  assert.ok(screen.getByText('Aarav guessed your secret on attempt 2.'));
  assert.ok(screen.getByText('Fridge', { selector: 'strong' }), 'the winning guess is shown');
  const secrets = [...document.querySelectorAll('.tq-result-secrets div')].map(item => item.textContent);
  assert.deepEqual(secrets, ['Your secretRefrigerator', 'Aarav’s secretTiger']);
  const rows = [...document.querySelectorAll('.tq-result-facts tbody tr')].map(row => row.textContent);
  assert.deepEqual(rows, ['Attempts used2 of 202 of 20', 'Clue questions11', 'Wrong guesses10']);
  assert.ok(screen.getByText('Your wrong guesses: Lion.'));
  await screen.findByText('Good game! That was fun.');
  await waitFor(() => assert.ok(gameCalls('/moves').some(call => call.body.action.type === 'end')), 'a finished game is ended for the user');
  await waitFor(() => assert.equal(document.querySelector('.tq-page').dataset.status, 'completed'));
  assert.ok(screen.getByText('Fridge', { selector: 'strong' }), 'ending erases the guesses on the server, not from this page');
  assert.ok(screen.getByText('Your wrong guesses: Lion.'));
  assert.deepEqual(cluesAbout('you'), ['Is it found in a kitchen?Yes', 'Guess: FridgeRight']);
  assert.deepEqual(cluesAbout('companion'), ['Is it bigger than a breadbox?No', 'Guess: LionNot it']);
  assert.deepEqual(gameCalls('/moves').map(call => call.body.action.type), ['secret', 'question', 'host_answer', 'guess', 'end']);
  assert.equal(gameCalls('/speak').length, 3, 'one request for each of Aarav’s turns and one for its closing line');
  assert.ok(screen.getByRole('button', { name: 'Play again' }) && screen.getByRole('button', { name: 'Change companion' }));

  fireEvent.click(screen.getByRole('button', { name: 'Back to Play Together' }));
  const recent = within(await screen.findByRole('region', { name: 'Recently played' }));
  assert.ok(await recent.findByRole('button', { name: 'Open 20 Questions with Aarav, Aarav won' }));
  const record = await recordOf('20 Questions');
  assert.deepEqual(['Played', 'Won', 'Lost'].map(term => record.getByText(term).nextSibling.textContent), ['1', '0', '1']);
});

test('the user may guess on any turn: a wrong guess passes the turn, a right one wins at once', async () => {
  games.state.clueMoves = ['Is it cold inside?'];
  await openMystery(mysteryMatch());
  await askAs('Lion', 'Make a guess');
  await screen.findByRole('group', { name: 'Is it cold inside?' });
  assert.deepEqual(counters(), ['1 / 20 used19 left', '0 / 20 used20 left'], 'a wrong guess uses one attempt');
  assert.deepEqual(cluesAbout('companion'), ['Guess: LionNot it']);
  await answerAs('Is it cold inside?', 'Yes');
  await askAs('Tiger', 'Make a guess');
  await screen.findByRole('heading', { name: 'You win!' });
  assert.ok(screen.getByText('You guessed Aarav’s secret on attempt 2.'));
  assert.equal(Boolean(screen.queryByRole('group', { name: /\?$/ })), false, 'nothing more is asked after the win');
  await waitFor(() => assert.equal(document.querySelector('.tq-page').dataset.status, 'completed'));
  fireEvent.click(screen.getByRole('button', { name: 'Back to Play Together' }));
  const recent = within(await screen.findByRole('region', { name: 'Recently played' }));
  assert.ok(await recent.findByRole('button', { name: 'Open 20 Questions with Aarav, You won' }));
});

test('a question that names a thing is refused and costs nothing', async () => {
  await openMystery(mysteryMatch());
  await askAs('Is it a tiger?');
  assert.ok(await screen.findByText('That sounds like a final guess. Use Make a guess to guess it.'));
  assert.deepEqual(counters(), ['0 / 20 used20 left', '0 / 20 used20 left']);
  assert.equal(mysteryStatus(), 'Your turn');
});

test('Aarav’s question waits for its line, after the answer before it', async () => {
  cluePace([400, 400]);
  games.state.clueMoves = ['Does it need electricity?'];
  await openMystery(mysteryMatch());
  await screen.findByText('Aarav has a secret too. You go first!');
  await askAs('Does it have stripes?');
  await screen.findByText('Aarav is typing…');
  await screen.findByText('Aarav says No.');
  assert.equal(Boolean(screen.queryByRole('group', { name: 'Does it need electricity?' })), false, 'the next question waits its turn');
  await screen.findByText('Aarav asks: Does it need electricity?');
  assert.ok(await screen.findByRole('group', { name: 'Does it need electricity?' }));
  assert.equal(gameCalls('/speak').length, 1);
});

test('when Aarav can’t take its turn, it is tried again or skipped, and no attempt is used', async () => {
  games.state.clueMoves = [null, 'Is it bigger than a chair?'];
  await openMystery(mysteryMatch());
  await askAs('Does it have stripes?');
  await waitFor(() => assert.equal(mysteryStatus(), 'Hold on'));
  assert.match(document.querySelector('.tq-stage .tod-status p').textContent, /Aarav couldn’t take their turn just now. Try again, or skip it and take yours. No attempt was used./);
  assert.ok(screen.getByRole('button', { name: 'Skip their turn' }));
  fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
  assert.ok(await screen.findByRole('group', { name: 'Is it bigger than a chair?' }));
  assert.equal(gameCalls('/speak').length, 2);
  assert.deepEqual(counters(), ['1 / 20 used19 left', '0 / 20 used20 left']);
});

test('when Aarav can’t answer, the user asks something else and keeps the attempt', async () => {
  games.state.clueAnswers = [{ speak: null }];
  await openMystery(mysteryMatch());
  await askAs('Would my grandmother use it?');
  await waitFor(() => assert.equal(mysteryStatus(), 'Hold on'));
  assert.ok(screen.getByText('You asked about Aarav’s secret'));
  fireEvent.click(screen.getByRole('button', { name: 'Ask something else' }));
  await waitFor(() => assert.equal(mysteryStatus(), 'Your turn'));
  assert.deepEqual(counters(), ['0 / 20 used20 left', '0 / 20 used20 left']);
  assert.equal(gameCalls('/speak').length, 1);
});

test('a guess only the user can judge waits for them, and a wrong one uses one of Aarav’s attempts', async () => {
  games.state.clueThreshold = 0;
  games.state.clueMoves = [{ guess: 'Big refrigerator' }];
  await openMystery(mysteryMatch());
  await askAs('Does it have stripes?');
  await waitFor(() => assert.equal(mysteryStatus(), 'Is that it?'));
  assert.match(document.querySelector('.tq-stage .tod-status p').textContent, /Aarav guessed “Big refrigerator”. Only you can say/);
  fireEvent.click(screen.getByRole('button', { name: 'No, it isn’t' }));
  await waitFor(() => assert.equal(mysteryStatus(), 'Your turn'));
  assert.deepEqual(counters(), ['1 / 20 used19 left', '1 / 20 used19 left']);
  assert.deepEqual(cluesAbout('you'), ['Guess: Big refrigeratorNot it']);
  assert.deepEqual(gameCalls('/moves').at(-1).body.action, { type: 'judge', correct: false });
});

test('a player out of attempts only answers, and the game is a draw when both are out', async () => {
  games.state.clueMoves = ['Is it heavy?', 'Is it white?'];
  const match = mysteryMatch();
  match.mystery.attempts = [19, 18];
  await openMystery(match);
  await askAs('Does it have stripes?');
  await answerAs('Is it heavy?', 'No');
  await screen.findByRole('group', { name: 'Is it white?' });
  assert.ok(screen.getByText('No attempts left', { selector: '.tq-player-name small' }));
  assert.equal(screen.queryByRole('textbox', { name: /Ask about/ }), null, 'with no attempts left the user only answers');
  assert.deepEqual(counters(), ['20 / 20 used0 left', '19 / 20 used1 left']);
  await answerAs('Is it white?', 'Yes');
  await screen.findByRole('heading', { name: 'It’s a draw' });
  assert.ok(screen.getByText('Neither secret was guessed in twenty attempts each.'));
  assert.deepEqual(gameCalls('/moves').map(call => call.body.action.type).slice(0, 3), ['question', 'host_answer', 'host_answer']);
});

test('20 Questions is laid out like Ludo: players, category and both secrets beside a single Table talk panel', async () => {
  games.state.clueMoves = ['Is it alive?'];
  games.state.clueLines = ['Haha, main toh ready hoon!'];
  await openMystery(mysteryMatch());
  await askAs('Does it have stripes?');
  await screen.findByRole('group', { name: 'Is it alive?' });

  const table = within(screen.getByRole('region', { name: '20 Questions table' }));
  const talk = within(screen.getByRole('region', { name: 'Table talk' }));
  assert.equal(table.getAllByRole('progressbar').length, 2, 'a counter for each player');
  assert.ok(table.getByRole('region', { name: 'Your secret' }) && table.getByRole('region', { name: 'Aarav’s secret' }));
  for (const name of ['Yes', 'No', 'Sometimes', 'Not sure']) {
    assert.ok(table.getByRole('button', { name, exact: true }));
    assert.equal(Boolean(talk.queryByRole('button', { name, exact: true })), false);
  }
  assert.equal(screen.getAllByRole('log').length, 1, 'the conversation is shown once');
  const about = [...document.querySelectorAll('.tq-log .tq-about')].map(item => item.textContent);
  assert.deepEqual(about, ['Aarav’s secret', 'Aarav’s secret', 'your secret'], 'each question and answer says whose secret it’s about');
  assert.equal(talk.queryByRole('group', { name: 'Who to talk to' }), null, 'with one companion there’s no one else to choose');

  fireEvent.change(talk.getByLabelText('Chat with Aarav'), { target: { value: 'Tum toh pakka jaan jaoge!' } });
  fireEvent.click(talk.getByRole('button', { name: 'Send' }));
  await talk.findByText('Haha, main toh ready hoon!');
  assert.deepEqual(gameCalls('/moves').at(-1).body.action, { type: 'say', text: 'Tum toh pakka jaan jaoge!', to: 'aarav' });
  assert.deepEqual(counters(), ['1 / 20 used19 left', '0 / 20 used20 left'], 'table talk is never a question in the game');
  assert.ok(table.getByRole('group', { name: 'Is it alive?' }), 'the question still waits for its answer');
});

test('a reply that comes back after a pause changes nothing', async () => {
  let release;
  await openMystery(mysteryMatch());
  games.state.hold = { path: '/speak', promise: new Promise(resolve => { release = resolve; }) };
  await askAs('Does it have stripes?');
  await screen.findByText('Aarav is thinking of a question…', { selector: '.ttt-talk-typing' });
  fireEvent.click(screen.getByRole('button', { name: 'Pause' }));
  await waitFor(() => assert.equal(mysteryStatus(), 'Paused'));
  games.state.hold = null;
  release();
  await waitFor(() => assert.equal(gameCalls('/speak').length, 1));
  assert.equal(mysteryStatus(), 'Paused');
  assert.equal(Boolean(screen.queryByText(/Aarav question/)), false, 'the late question never shows');
  assert.deepEqual(counters(), ['1 / 20 used19 left', '0 / 20 used20 left']);
});

test('ending early reveals Aarav’s secret, has no winner and lands in history as ended early', async () => {
  await openMystery(mysteryMatch());
  fireEvent.click(screen.getByRole('button', { name: 'End game' }));
  const dialog = within(await screen.findByRole('dialog', { name: 'End the game?' }));
  fireEvent.click(dialog.getByRole('button', { name: 'End game' }));
  await screen.findByRole('heading', { name: 'Game ended' });
  assert.equal(gameCalls('/abandon').length, 1, 'stopping early abandons the match');
  assert.ok(screen.getByText('Tiger', { selector: '.tq-result-secrets dd' }));
  assert.ok(screen.getByText('Refrigerator', { selector: '.tq-result-secrets dd' }), 'the user’s own secret stays on this page');

  fireEvent.click(screen.getAllByRole('button', { name: 'Back to games' })[0]);
  const recent = within(await screen.findByRole('region', { name: 'Recently played' }));
  const row = await recent.findByRole('button', { name: 'Open 20 Questions with Aarav, Ended early' });
  fireEvent.click(row);
  await screen.findByRole('heading', { name: 'Game ended' });
  assert.ok(screen.getByText('What was asked and said isn’t kept once a game ends.'));
  assert.ok(screen.getByText('Not kept once the game ends', { selector: '.tq-result-secrets small' }));
});

test('playing again draws new secrets in the same category', async () => {
  games.state.clueThreshold = 0;
  games.state.clueMoves = [{ guess: 'Refrigerator' }];
  await openMystery(mysteryMatch());
  await askAs('Does it have stripes?');
  await screen.findByRole('heading', { name: 'Aarav wins' });
  await waitFor(() => assert.equal(document.querySelector('.tq-page').dataset.status, 'completed'));
  fireEvent.click(screen.getByRole('button', { name: 'Play again' }));
  await waitFor(() => assert.equal(mysteryStatus(), 'Choose your secret word'));
  assert.equal(Boolean(screen.queryByText('Refrigerator')), false);
  assert.ok(screen.getByText('Everyday objects', { selector: '.tq-category strong' }));
  assert.equal(gameCalls('/restart').length, 1);
});

test('a match saved under the old rules can only be ended, and nothing in it is reinterpreted', async () => {
  const old = games.createMystery({ companion: 'aarav', legacy: true });
  await openMystery(old);
  assert.equal(mysteryStatus(), 'Saved under the old rules');
  assert.ok(screen.getByText(/saved under the old 20 Questions rules/));
  assert.ok(screen.getByText(/3 of 20 attempts were used/));
  assert.equal(document.querySelectorAll('.tq-player').length, 0, 'no counters from rules it wasn’t played under');
  assert.equal(screen.queryByRole('button', { name: 'Pause' }), null);
  assert.equal(gameCalls('/speak').length, 0);
  fireEvent.click(screen.getByRole('button', { name: 'End this game' }));
  await waitFor(() => assert.equal(document.querySelector('.tq-page').dataset.status, 'completed'));
  assert.deepEqual(gameCalls('/moves').map(call => call.body.action), [{ type: 'end' }]);
  assert.equal(screen.queryByRole('button', { name: 'End this game' }), null);
  assert.ok(screen.getByRole('button', { name: 'Start a new game' }));
});

// Memory Lane links (docs/MEMORY_LANE.md#favourite-moments, #links-with-other-features): copies the user asks for,
// kept on this device, and saved details managed with the server's rules. No model request in any of them.

const day = (offset = 0) => new Date(Date.now() + offset * 86_400_000).toISOString();
const detail = (id, persona, quote, fields = {}) => ({ id, persona, kind: 'preference', quote, created_at: day(-2), expires_at: day(80),
  shared: false, version: 1, kept: false, origin: 'chat', edited_at: null, updated_at: null, ...fields });
const articleOf = (scope, text) => within(scope.getByText(text).closest('article'));

test('“Keep this moment” keeps an exact copy of a delivered message in a saved chat, and finds it again', async () => {
  const at = Date.parse('2026-12-20T10:00:00Z');
  const long = 'Every exam is one day, and you prepared for it. '.repeat(45).trim();
  seedChats([{ id: 'thread-1', personaKey: 'aarav', updatedAt: at + 6000, messages: [
    { id: 'welcome', from: 'bot', text: 'Hello from Aarav', createdAt: at },
    { id: 'm1', from: 'me', text: 'My exam went well today!', createdAt: at + 1000 },
    { id: 'b1', from: 'bot', text: 'That’s wonderful. I’m proud of the work you put in.', createdAt: at + 2000 },
    { id: 'notice', from: 'system', text: 'Replies are written by AI.', createdAt: at + 2500 },
    { id: 'v1', from: 'me', text: 'A transcript of a voice note', voice: true, createdAt: at + 3000 },
    { id: 'c1', from: 'bot', text: 'Support is available right now.', crisis: true, createdAt: at + 3500 },
    { id: 'f1', from: 'me', text: 'This one failed', status: 'failed', turnId: '1b9d6bcd-bbfd-4b2d-9b5d-ab8dfbbd4bed',
      failure: { text: 'This message wasn’t sent.', retryable: false }, createdAt: at + 4000 },
    { id: 'b2', from: 'bot', text: long, createdAt: at + 5000 },
  ] }]);
  render(React.createElement(App));
  await enterChat();
  const log = messages();
  assert.equal(log.getAllByRole('button', { name: 'Keep this moment' }).length, 3, 'only delivered text messages can be kept');
  for (const text of ['Hello from Aarav', 'A transcript of a voice note', 'Support is available right now.', 'This one failed']) {
    assert.equal(articleOf(log, text).queryByRole('button', { name: 'Keep this moment' }), null, text);
  }

  fireEvent.click(articleOf(log, long).getByRole('button', { name: 'Keep this moment' }));
  let dialog = within(screen.getByRole('dialog', { name: 'Keep this moment' }));
  assert.equal(dialog.getByRole('radio', { name: 'The whole message' }).disabled, true, 'a long message is never cut');
  assert.equal(dialog.queryByRole('checkbox', { name: 'Also keep the message it answered' }), null, 'a failed message isn’t offered');
  fireEvent.click(dialog.getByRole('button', { name: 'Keep this moment' }));
  assert.equal(dialog.getByRole('alert').textContent, 'Select the words you want to keep first.');
  fireEvent.click(dialog.getByRole('button', { name: 'Cancel' }));
  assert.equal(localStorage.getItem(scrapbookKey()), null);

  const reply = 'That’s wonderful. I’m proud of the work you put in.';
  const keepPart = () => {
    fireEvent.click(articleOf(messages(), reply).getByRole('button', { name: 'Keep this moment' }));
    dialog = within(screen.getByRole('dialog', { name: 'Keep this moment' }));
    fireEvent.click(dialog.getByRole('radio', { name: 'Only part of it' }));
    const copy = dialog.getByRole('textbox', { name: 'Select the words to keep' });
    assert.equal(copy.readOnly, true);
    copy.setSelectionRange(reply.indexOf('I’m proud') - 1, reply.length);
    fireEvent.click(dialog.getByRole('button', { name: 'Use the selected words' }));
  };
  keepPart();
  assert.ok(dialog.getByText('I’m proud of the work you put in.'), 'the selection is shown exactly, trimmed');
  fireEvent.click(dialog.getByRole('checkbox', { name: 'Also keep the message it answered' }));
  fireEvent.change(dialog.getByRole('textbox', { name: 'Caption (optional)' }), { target: { value: 'Exam day' } });
  fireEvent.change(dialog.getByRole('textbox', { name: /^Tags/ }), { target: { value: 'exams, proud, exams' } });
  assert.ok(dialog.getByText(/^Kept on this device, as a separate copy\./));
  const sent = await countRequests(async () => fireEvent.click(dialog.getByRole('button', { name: 'Keep this moment' })));
  assert.deepEqual(sent, [], 'keeping a moment sends nothing');
  await dialog.findByText('Kept in your scrapbook on this device.');
  const [kept] = scrapbookRecords();
  assert.deepEqual({ type: kept.type, companion: kept.companion, author: kept.author, text: kept.text, messageDate: kept.messageDate,
    source: kept.source, exchange: kept.exchange, caption: kept.caption, tags: kept.tags }, {
    type: 'moment', companion: 'aarav', author: 'companion', text: 'I’m proud of the work you put in.', messageDate: new Date(at + 2000).toISOString(),
    source: { threadId: 'thread-1', messageId: 'b1' }, exchange: [{ author: 'me', text: 'My exam went well today!' }], caption: 'Exam day',
    tags: ['exams', 'proud'] });
  fireEvent.click(dialog.getByRole('button', { name: 'Done' }));

  keepPart();
  fireEvent.click(dialog.getByRole('button', { name: 'Keep this moment' }));
  await dialog.findByText('You’ve already kept this. It’s in Memory Lane.');
  assert.equal(scrapbookRecords().length, 1, 'the same piece of the same message is kept once');
  fireEvent.click(dialog.getByRole('button', { name: 'Open in Memory Lane' }));
  await waitFor(() => assert.equal(window.location.pathname, '/memory-lane'));
  assert.equal(new URLSearchParams(window.location.search).get('item'), kept.id);
  const book = within(await screen.findByRole('region', { name: 'Your scrapbook' }));
  const card = book.getByText('I’m proud of the work you put in.').closest('article');
  await waitFor(() => assert.ok(document.activeElement === card, 'the linked moment is focused'));
  assert.ok(within(card).getByText('My exam went well today!'));
  fireEvent.click(within(card).getByRole('button', { name: 'Open conversation' }));
  await screen.findByRole('log', { name: 'Conversation messages' });
  await waitFor(() => assert.equal(document.activeElement?.dataset.messageId, 'b1', 'the kept message is shown'));
  assert.equal(requests.length, 0, 'no chat request');
});

test('temporary chats offer no “Keep this moment”, and a moment whose chat is gone says so', async () => {
  localStorage.setItem(`saathi_preferences:${testAccount.id}`, JSON.stringify({ remember: false }));
  localStorage.setItem(scrapbookKey(), JSON.stringify({ format: 'saathi-scrapbook', version: 1, storeId: 's', removed: [], records: [
    { id: 'old', type: 'moment', createdAt: 1, updatedAt: 1, version: 1, companion: 'aarav', author: 'me', text: 'From a cleared chat',
      messageDate: null, source: { threadId: 'gone', messageId: 'gone-1' }, exchange: null, caption: '', tags: [] }] }));
  render(React.createElement(App));
  await enterChat();
  send('Just between us for now');
  await messages().findByText('I hear you. Tell me more.');
  assert.equal(messages().queryAllByRole('button', { name: 'Keep this moment' }).length, 0);
  visit('Memory Lane');
  const card = articleOf(within(await screen.findByRole('region', { name: 'Your scrapbook' })), 'From a cleared chat');
  assert.ok(card.getByText('The original chat isn’t on this device any more.'));
  assert.equal(card.queryByRole('button', { name: 'Open conversation' }), null);
});

test('clearing saved chats offers to remove the moments kept from them, unticked by default', async () => {
  const moment = (id, threadId) => ({ id, type: 'moment', createdAt: 1, updatedAt: 1, version: 1, companion: 'aarav', author: 'me',
    text: `Kept from ${threadId}`, messageDate: null, source: { threadId, messageId: `${threadId}-message` }, exchange: null, caption: '', tags: [] });
  const seed = () => {
    seedChats([savedChat('thread-1', 'aarav', 'Kept from thread-1')]);
    localStorage.setItem(scrapbookKey(), JSON.stringify({ format: 'saathi-scrapbook', version: 1, storeId: 's', removed: [], records: [
      moment('from-chat', 'thread-1'), moment('elsewhere', 'gone-thread'),
      { id: 'note', type: 'keepsake', createdAt: 1, updatedAt: 1, version: 1, title: '', text: 'A keepsake', day: null, origin: 'manual', mood: null }] }));
  };
  const clear = async tick => {
    fireEvent.click(await screen.findByRole('button', { name: 'Clear saved chats' }));
    const dialog = within(screen.getByRole('dialog', { name: 'Clear saved chats?' }));
    const box = dialog.getByRole('checkbox', { name: 'Also remove 1 moment kept from these chats' });
    assert.equal(box.checked, false);
    if (tick) fireEvent.click(box);
    fireEvent.click(dialog.getByRole('button', { name: 'Clear chats from this browser' }));
  };
  seed();
  localStorage.setItem(`saathi_scrapbook_backup:${testAccount.id}`, 'not json');
  window.history.replaceState(null, '', '/settings?section=history');
  let view = render(React.createElement(App));
  await clear(false);
  await screen.findByText('Saved chats cleared from this browser.');
  assert.deepEqual(scrapbookRecords().map(record => record.id), ['from-chat', 'elsewhere', 'note'], 'moments stay unless ticked');
  fireEvent.click(screen.getByRole('button', { name: 'Remove the copy' }));
  assert.equal(localStorage.getItem(`saathi_scrapbook_backup:${testAccount.id}`), null, 'Settings removes the unreadable copy');
  view.unmount();

  seed();
  view = render(React.createElement(App));
  await clear(true);
  await screen.findByText('Saved chats and 1 kept moment cleared from this browser.');
  assert.deepEqual(scrapbookRecords().map(record => record.id), ['elsewhere', 'note'], 'only moments from the cleared chats');
  assert.deepEqual(JSON.parse(localStorage.getItem(`saathi_chats:${testAccount.id}`)), []);
  assert.equal(requests.length, 0);
});

test('a reply to a request to forget something links to that companion’s saved details', async () => {
  savedDetails = [detail('d1', 'aarav', 'My interview is on Friday', { kind: 'event' })];
  render(React.createElement(App));
  await enterChat();
  replyExtras = { forget_request: true };
  send('Please forget my interview');
  const link = await messages().findByRole('button', { name: 'Manage what Aarav keeps' });
  replyExtras = {};
  send('Thanks');
  await waitFor(() => assert.equal(messages().getAllByText('I hear you. Tell me more.').length, 2));
  assert.equal(messages().getAllByRole('button', { name: 'Manage what Aarav keeps' }).length, 1, 'only under the reply to that request');
  const stored = JSON.parse(localStorage.getItem(`saathi_chats:${testAccount.id}`))[0].messages;
  assert.deepEqual(stored.filter(item => item.forgetRequest).map(item => item.from), ['bot']);
  fireEvent.click(link);
  const manage = within(screen.getByRole('dialog', { name: 'Manage memory' }));
  await manage.findByText('My interview is on Friday');
  assert.equal(manage.getByRole('combobox', { name: 'Companion' }).value, 'aarav');
});

test('Memory Lane writes, edits, keeps and pauses saved details with the server’s rules, and deletes ones it can’t show', async () => {
  profiles.set(testAccount.id, { ...profile, age: 16 });
  savedDetails = [detail('auto', 'meera', 'I have a recital in March.', { kind: 'event' }), detail('hidden', 'kiara', 'A Partner detail')];
  window.history.replaceState(null, '', '/memory-lane');
  render(React.createElement(App));
  const lane = within(await screen.findByRole('region', { name: 'Saved details' }));
  let card = articleOf(lane, await lane.findByText('I have a recital in March.').then(node => node.textContent));
  assert.ok(card.getByText('Saved from a chat with Meera'));
  assert.ok(card.getByText(/^Removed on .+ unless you keep it$/));
  assert.ok(await lane.findByText(/^1 saved detail is kept for companions you can’t open/));
  assert.equal(screen.queryByText('A Partner detail'), null, 'its text is never shown');

  fireEvent.click(card.getByRole('button', { name: 'Edit' }));
  let dialog = within(screen.getByRole('dialog', { name: 'Edit saved detail' }));
  savedDetails = savedDetails.map(item => item.id === 'auto' ? { ...item, quote: 'I have a recital in April.', version: 2 } : item);
  fireEvent.change(dialog.getByRole('textbox', { name: 'New wording' }), { target: { value: 'My recital is in March.' } });
  fireEvent.click(dialog.getByRole('button', { name: 'Save changes' }));
  await dialog.findByText(/It now reads “I have a recital in April\.”/);
  assert.ok(dialog.getByText('I have a recital in April.'), 'the current wording is shown beside the new one');
  fireEvent.click(dialog.getByRole('button', { name: 'Save changes' }));
  await lane.findByText('Saved detail updated.');
  assert.deepEqual(memoryBodies.at(-1), { persona: 'meera', version: 2, quote: 'My recital is in March.' });
  card = articleOf(lane, 'My recital is in March.');
  assert.ok(card.getByText(/^Edited by you on /), 'an edited detail is never shown as exact words');
  assert.ok(card.getByText(/^Kept until /));

  fireEvent.click(card.getByRole('button', { name: 'Keep for longer' }));
  dialog = within(screen.getByRole('dialog', { name: 'Keep for longer' }));
  fireEvent.click(dialog.getByRole('radio', { name: '90 days from today' }));
  fireEvent.click(dialog.getByRole('button', { name: 'Keep for longer' }));
  await waitFor(() => assert.deepEqual(memoryBodies.at(-1), { persona: 'meera', version: 3, keep_days: 90 }));

  fireEvent.click(lane.getByRole('button', { name: 'Remember a detail' }));
  dialog = within(screen.getByRole('dialog', { name: 'Remember a detail' }));
  fireEvent.change(dialog.getByRole('combobox', { name: 'Companion' }), { target: { value: 'meera' } });
  fireEvent.change(dialog.getByRole('combobox', { name: 'Category' }), { target: { value: 'style' } });
  fireEvent.change(dialog.getByRole('textbox', { name: 'Detail' }), { target: { value: 'abc' } });
  const writes = memoryRequests.length;
  fireEvent.click(dialog.getByRole('button', { name: 'Save detail' }));
  assert.equal(dialog.getByRole('alert').textContent, 'A saved detail needs 4 to 200 characters.');
  assert.equal(memoryRequests.length, writes, 'nothing is sent until the text fits');
  fireEvent.change(dialog.getByRole('textbox', { name: 'Detail' }), { target: { value: 'I prefer short answers' } });
  assert.ok(dialog.getByText(/^How you like to talk · Only Meera · Kept until /));
  assert.ok(dialog.getByText(/^Saved details are off on this device/), 'the dialog says companions won’t use it yet');
  fireEvent.click(dialog.getByRole('button', { name: 'Save detail' }));
  await lane.findByText('Saved for Meera.');
  assert.deepEqual(memoryBodies.at(-1), { persona: 'meera', kind: 'style', quote: 'I prefer short answers', shared: false, keep_days: 365 });
  assert.ok(articleOf(lane, 'I prefer short answers').getByText('Written by you'));

  fireEvent.click(lane.getByRole('button', { name: 'Remember a detail' }));
  dialog = within(screen.getByRole('dialog', { name: 'Remember a detail' }));
  fireEvent.change(dialog.getByRole('textbox', { name: 'Detail' }), { target: { value: 'I take medicine at night' } });
  fireEvent.click(dialog.getByRole('button', { name: 'Save detail' }));
  fireEvent.click(await dialog.findByRole('button', { name: 'Keep it in your scrapbook instead' }));
  const keepsake = within(await screen.findByRole('dialog', { name: 'New keepsake' }));
  assert.equal(keepsake.getByRole('textbox', { name: 'What you want to keep' }).value, 'I take medicine at night');
  fireEvent.click(keepsake.getByRole('button', { name: 'Close dialog' }));
  assert.equal(savedDetails.some(item => item.quote === 'I take medicine at night'), false);

  fireEvent.click(screen.getByRole('switch', { name: /Pause saved details on all devices/ }));
  await screen.findByText('Paused on all devices');
  assert.equal(memoryPaused, true);
  fireEvent.click(lane.getByRole('button', { name: 'Delete it' }));
  fireEvent.click(within(lane.getByText(/This can’t be undone/).parentElement).getByRole('button', { name: 'Delete it' }));
  await waitFor(() => assert.equal(savedDetails.some(item => item.persona === 'kiara'), false));
  assert.equal(lane.queryByText(/kept for companions you can’t open/), null);
  assert.equal(requests.length, 0, 'no chat or model request');
});

test('Settings’ Manage memory edits and keeps details, follows other tabs, and its notices carry no text', async () => {
  savedDetails = [detail('d1', 'aarav', 'I want to run a 5k.', { kind: 'goal' })];
  const heard = [];
  const channel = new BroadcastChannel(`saathi-memory:${testAccount.id}`);
  channel.onmessage = ({ data }) => heard.push(data);
  try {
    window.history.replaceState(null, '', '/settings?section=history');
    render(React.createElement(App));
    fireEvent.click(await screen.findByRole('button', { name: 'Manage Memory' }));
    const manage = within(screen.getByRole('dialog', { name: 'Manage memory' }));
    await manage.findByText('I want to run a 5k.');
    assert.ok(manage.getByText(/^Personal goal · Saved from a chat with Aarav · Removed on /));
    assert.ok(manage.getByRole('option', { name: 'Aarav · 1 saved' }), 'the companion list shows counts');
    fireEvent.click(manage.getByRole('button', { name: 'Keep I want to run a 5k.' }));
    fireEvent.click(manage.getByRole('radio', { name: '30 days from today' }));
    fireEvent.click(manage.getByRole('button', { name: 'Keep this detail' }));
    await waitFor(() => assert.deepEqual(memoryBodies.at(-1), { persona: 'aarav', version: 1, keep_days: 30 }));
    fireEvent.click(await manage.findByRole('button', { name: 'Edit I want to run a 5k.' }));
    fireEvent.change(manage.getByRole('textbox', { name: 'New wording' }), { target: { value: 'I want to run a 10k.' } });
    fireEvent.click(manage.getByRole('button', { name: 'Save changes' }));
    await manage.findByText('Saved detail updated.');
    assert.ok(manage.getByText('I want to run a 10k.'));
    await waitFor(() => assert.equal(heard.length, 2));
    assert.deepEqual(heard, [{ type: 'changed', persona: 'aarav' }, { type: 'changed', persona: 'aarav' }]);

    savedDetails = [...savedDetails, detail('d2', 'aarav', 'I like early mornings.')];
    channel.postMessage({ type: 'changed', persona: 'aarav' });
    await manage.findByText('I like early mornings.');

    fireEvent.click(manage.getByRole('button', { name: 'Forget every saved detail…' }));
    fireEvent.click(within(manage.getByRole('group', { name: 'Forget every saved detail' })).getByRole('button', { name: 'Forget every saved detail' }));
    await manage.findByText('Every saved detail was deleted.');
    assert.equal(savedDetails.length, 0);
    assert.deepEqual(memoryBodies.findLast(body => body.confirm), { confirm: 'forget-all' });
    assert.equal(requests.length, 0);
  } finally {
    channel.close();
  }
});

test('My Diary and Mood Insights copy an excerpt or a note into the scrapbook only when asked, and send nothing', async () => {
  const writing = 'Morning was slow.\nThe garden finally bloomed.\nTea after.';
  localStorage.setItem(`saathi_diary:${testAccount.id}`, JSON.stringify([
    { id: 'entry', title: 'Spring', body: writing, day: '2026-03-21', mood: 'calm', tags: [], updatedAt: 1 }]));
  storeMoods([moodRecord('noted', { mood: 'calm', note: 'Sat in the sun for a while.' }), moodRecord('plain', { id: 'plain', mood: 'sad', note: '' })]);
  window.history.replaceState(null, '', '/my-diary');
  render(React.createElement(App));
  fireEvent.click(await screen.findByRole('button', { name: 'Spring' }));
  const editor = within(screen.getByRole('dialog', { name: 'Edit entry' }));
  editor.getByRole('textbox', { name: 'Your writing' }).setSelectionRange(writing.indexOf('The garden'), writing.indexOf('\nTea'));
  fireEvent.click(editor.getByRole('button', { name: 'Keep in Memory Lane' }));
  let keep = within(screen.getByRole('dialog', { name: 'Keep in Memory Lane' }));
  assert.ok(keep.getByText('The garden finally bloomed.'), 'the selected words are offered');
  assert.equal(keep.getByRole('textbox', { name: 'Title (optional)' }).value, 'Spring');
  let sent = await countRequests(async () => fireEvent.click(keep.getByRole('button', { name: 'Keep in Memory Lane' })));
  await keep.findByText('Kept in your scrapbook on this device.');
  assert.deepEqual(sent, []);
  let [record] = scrapbookRecords();
  assert.deepEqual({ type: record.type, origin: record.origin, text: record.text, day: record.day, title: record.title, mood: record.mood },
    { type: 'keepsake', origin: 'diary', text: 'The garden finally bloomed.', day: '2026-03-21', title: 'Spring', mood: null });
  fireEvent.click(keep.getByRole('button', { name: 'Done' }));
  assert.equal(JSON.parse(localStorage.getItem(`saathi_diary:${testAccount.id}`))[0].body, writing, 'the entry is unchanged');
  fireEvent.click(editor.getByRole('button', { name: 'Cancel' }));

  visit('Mood Insights');
  const history = within(await screen.findByRole('region', { name: 'Mood history' }));
  fireEvent.click(history.getByRole('button', { name: /^Sad/ }));
  assert.equal(within(screen.getByRole('dialog', { name: /^Sad, / })).queryByRole('button', { name: 'Keep this reflection' }), null, 'only a note can be kept');
  fireEvent.click(screen.getByRole('button', { name: 'Close dialog' }));
  fireEvent.click(history.getByRole('button', { name: /^Calm/ }));
  fireEvent.click(within(screen.getByRole('dialog', { name: /^Calm, / })).getByRole('button', { name: 'Keep this reflection' }));
  keep = within(screen.getByRole('dialog', { name: 'Keep this reflection' }));
  sent = await countRequests(async () => fireEvent.click(keep.getByRole('button', { name: 'Keep in Memory Lane' })));
  await keep.findByText('Kept in your scrapbook on this device.');
  assert.deepEqual(sent, []);
  record = scrapbookRecords().find(item => item.origin === 'mood');
  assert.deepEqual({ text: record.text, day: record.day, mood: record.mood }, { text: 'Sat in the sun for a while.', day: localDay(new Date()), mood: 'calm' });
  fireEvent.click(keep.getByRole('button', { name: 'Open in Memory Lane' }));
  const book = within(await screen.findByRole('region', { name: 'Your scrapbook' }));
  await waitFor(() => assert.ok(document.activeElement === book.getByText('Sat in the sun for a while.').closest('article'), 'the linked keepsake is focused'));
  assert.equal(requests.length, 0);
  assert.equal(memoryRequests.filter(request => request.method !== 'GET').length, 0, 'no saved detail is created');
});

// Memory Lane's layout (docs/MEMORY_LANE.md#look-and-layout). jsdom has no ResizeObserver, so the page is narrow unless a test gives it one.
const seedScrapbook = records => localStorage.setItem(scrapbookKey(), JSON.stringify({ format: 'saathi-scrapbook', version: 1, storeId: 's', removed: [],
  records: records.map((record, index) => ({ createdAt: index + 1, updatedAt: index + 1, version: 1, ...record })) }));
const seedEvent = (id, title, date) => ({ id, type: 'event', title, date, category: 'other', status: 'upcoming', description: '', time: null, timeZone: null, companion: null });
const seedGoal = (id, title, status) => ({ id, type: 'goal', title, status, description: '', targetDate: null, completedAt: null });
const shortDate = value => value.toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' });

test('Memory Lane’s overview counts each kind with a labelled date, repeats no saved text, and jumps to its section', async () => {
  savedDetails = [detail('pref', 'aarav', 'I prefer quiet rooms.', { created_at: '2026-12-02T12:00:00+00:00' })];
  seedScrapbook([seedEvent('e1', 'Pottery class', inDays(3)), seedGoal('g1', 'Run 5 km', 'in_progress'),
    { id: 'a1', type: 'achievement', title: 'Finished a book', date: '2026-12-20', reflection: '', goalId: null }]);
  window.history.replaceState(null, '', '/memory-lane');
  render(React.createElement(App));
  assert.ok(await screen.findByText('I prefer quiet rooms.'), 'shown once, in its card');
  const overview = within(screen.getByRole('navigation', { name: 'Memory Lane sections' }));
  await waitFor(() => assert.match(overview.getByRole('link', { name: /^Saved details/ }).textContent, /1 saved/));
  assert.match(overview.getByRole('link', { name: /^Saved details/ }).textContent, new RegExp(`Saved ${shortDate(new Date('2026-12-02T12:00:00Z'))}`));
  const events = overview.getByRole('link', { name: /^Events/ });
  assert.match(events.textContent, /1 coming up/);
  assert.match(events.textContent, new RegExp(`On ${shortDate(new Date(`${inDays(3)}T12:00`))} · In 3 days`));
  assert.match(overview.getByRole('link', { name: /^Goals and achievements/ }).textContent,
    new RegExp(`1 goal · 1 achievementCompleted ${shortDate(new Date(2026, 11, 20))}`));
  assert.match(overview.getByRole('link', { name: /^Moments/ }).textContent, /None yet/);
  assert.ok(overview.queryByText(/Pottery class|Run 5 km|Finished a book/) === null, 'the overview repeats no titles');
  fireEvent.click(events);
  assert.ok(document.activeElement === screen.getByRole('heading', { name: /^Events ·/ }), 'the section heading takes focus');
  assert.ok(screen.getByText('To keep one, open a saved chat and choose the bookmark beside a message.'));

  // Narrow: the permissions card sits in Saved details, the storage card at the end, and there is no side column.
  const lane = within(screen.getByRole('region', { name: 'Saved details' }));
  assert.ok(lane.getByRole('heading', { name: 'Memory permissions' }));
  assert.ok(screen.queryByRole('complementary', { name: 'Coming up, goals and privacy' }) === null);
  assert.ok(screen.getByText('Saving and reuse off'));

  const add = screen.getByRole('button', { name: 'Add to your scrapbook' });
  assert.equal(add.getAttribute('aria-expanded'), 'false');
  fireEvent.click(add);
  assert.equal(add.getAttribute('aria-expanded'), 'true');
  fireEvent.keyDown(document, { key: 'Escape' });
  assert.equal(add.getAttribute('aria-expanded'), 'false');
  assert.ok(document.activeElement === add, 'Escape closes the list and returns to its button');
  fireEvent.click(add);
  fireEvent.click(within(document.getElementById(add.getAttribute('aria-controls'))).getByRole('button', { name: /^New goal/ }));
  const dialog = within(await screen.findByRole('dialog', { name: 'New goal' }));
  assert.equal(add.getAttribute('aria-expanded'), 'false');
  fireEvent.click(dialog.getByRole('button', { name: 'Close dialog' }));
  assert.ok(memoryRequests.every(request => request.method === 'GET'));
});

test('on a wide page the side column holds next events, goals in progress, permissions and storage, and jumps to their cards', async () => {
  const original = Object.getOwnPropertyDescriptor(globalThis, 'ResizeObserver');
  globalThis.ResizeObserver = class {
    constructor(callback) { this.callback = callback; }
    observe() { this.callback([{ contentRect: { width: 1100 } }]); }
    disconnect() {}
  };
  try {
    seedScrapbook([seedEvent('e1', 'Pottery class', inDays(3)), seedEvent('e2', 'Old exam', inDays(-2)),
      seedGoal('g1', 'Run 5 km', 'in_progress'), seedGoal('g2', 'Learn chess', 'completed')]);
    window.history.replaceState(null, '', '/memory-lane');
    render(React.createElement(App));
    const aside = within(await screen.findByRole('complementary', { name: 'Coming up, goals and privacy' }));
    const next = within(aside.getByRole('region', { name: 'Next events' }));
    assert.equal(next.getAllByRole('button').length, 1, 'only events still to come');
    fireEvent.click(next.getByRole('button', { name: /Pottery class/ }));
    const book = within(screen.getByRole('region', { name: 'Your scrapbook' }));
    assert.ok(document.activeElement === book.getByRole('article', { name: 'Pottery class' }), 'the card in its section takes focus');
    const goals = within(aside.getByRole('region', { name: 'Goals' }));
    assert.ok(goals.getByRole('button', { name: /Run 5 km/ }));
    assert.ok(goals.queryByText('Learn chess') === null, 'a completed goal stays in its section only');
    assert.ok(await aside.findByRole('switch', { name: /Pause saved details on all devices/ }));
    assert.ok(aside.getByRole('heading', { name: 'Two kinds of memory' }));
    assert.ok(within(screen.getByRole('region', { name: 'Saved details' })).queryByRole('heading', { name: 'Memory permissions' }) === null);
    assert.equal(screen.getAllByRole('heading', { name: 'Two kinds of memory' }).length, 1, 'moved, not repeated');
  } finally {
    if (original) Object.defineProperty(globalThis, 'ResizeObserver', original);
    else delete globalThis.ResizeObserver;
  }
});
