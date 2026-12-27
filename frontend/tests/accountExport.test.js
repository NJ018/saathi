import test from 'node:test';
import assert from 'node:assert/strict';
import { ACCOUNT_FORMAT, DEVICE_FORMAT, combinedExport, deviceExport, exportFilename, serverExport } from '../src/lib/accountExport.js';

const account = 'supabase:export-account';
const other = 'supabase:other-account';

function memory(values, { broken = [] } = {}) {
  return { getItem(key) {
    if (broken.includes(key)) throw new Error('SecurityError');
    return Object.hasOwn(values, key) ? values[key] : null;
  } };
}

test('the device export holds only this account’s keys and says what it left out', () => {
  const chats = [{ id: 'c1', personaKey: 'aarav', messages: [{ id: 'm1', from: 'me', text: 'Mine' }] }];
  const storage = memory({
    [`saathi_chats:${account}`]: JSON.stringify(chats),
    [`saathi_chats:${other}`]: JSON.stringify([{ id: 'theirs', messages: [{ id: 'x', from: 'me', text: 'Not mine' }] }]),
    [`saathi_chats_deleted:${account}`]: JSON.stringify({ generation: 1, chats: { old: 1 } }),
    [`saathi_preferences:${account}`]: JSON.stringify({ theme: 'dark' }),
    [`saathi_diary_backup:${account}`]: '{not json',
    saathi_navigation_collapsed: 'true',
  }, { broken: [`saathi_moods:${account}`] });
  const file = deviceExport(account, storage, new Date('2026-12-26T10:00:00Z'));
  assert.equal(file.format, DEVICE_FORMAT);
  assert.equal(file.generated_at, '2026-12-26T10:00:00.000Z');
  assert.deepEqual(file.account, { id: account });
  assert.deepEqual(file.data.chats, chats);
  assert.deepEqual(file.data.preferences, { theme: 'dark' });
  assert.equal(file.data.diary_unreadable, '{not json', 'an unreadable copy is kept as it was');
  const text = JSON.stringify(file);
  assert.ok(!text.includes('Not mine') && !text.includes(other), 'another account’s chats stay out');
  assert.ok(!text.includes('"generation"'), 'deletion records stay out');
  const entry = name => file.manifest.categories.find(item => item.name === name);
  assert.equal(entry('diary_unreadable').unreadable, true);
  assert.equal(entry('diary').included, false);
  assert.equal(entry('diary').empty, true);
  assert.deepEqual(entry('moods'), { name: 'moods', description: entry('moods').description, source: 'this browser', included: false, complete: false });
  assert.deepEqual(file.manifest.partial_failures.map(item => item.category), ['moods']);
  assert.ok(file.manifest.categories.every(item => !('data' in item)));
  assert.ok(file.manifest.excluded.length && file.manifest.limitations.length);
});

function exportServer(t, { pages, fail = {}, needsCode = false }) {
  const calls = [];
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    const { pathname, searchParams } = new URL(url);
    calls.push(`${pathname}${searchParams.size ? `?${searchParams}` : ''}`);
    assert.equal(options.headers.get('X-Saathi-Account'), account);
    assert.equal(options.credentials, 'include');
    if (needsCode) return new Response(JSON.stringify({ detail: 'Confirm it’s you first.', code: 'recent_auth_required', purpose: 'export' }), { status: 403 });
    if (pathname === '/account/export') {
      return new Response(JSON.stringify({ format: 'saathi-server-export', version: 1, generated_at: '2026-12-26T10:00:00Z',
        account: { id: account, email: 'export@example.test' },
        categories: Object.keys(pages).map(name => ({ name, description: `${name} description`, paged: true })),
        excluded: ['Sign-in tokens'], limitations: ['Latest snapshot only'] }));
    }
    const name = pathname.split('/').at(-1);
    const index = Number(searchParams.get('cursor') ?? 0);
    if (fail[name] === index) return new Response('{"detail":"Something went wrong."}', { status: 500 });
    const next = index + 1 < pages[name].length ? String(index + 1) : null;
    return new Response(JSON.stringify({ category: name, items: pages[name][index], next_cursor: next,
      not_included: name === 'saved_details' ? [{ reason: 'pending' }] : [] }));
  });
  return calls;
}

test('the server export follows every page and keeps going past a category that fails', async t => {
  const calls = exportServer(t, {
    pages: { diary: [[{ id: 1 }, { id: 2 }], [{ id: 3 }]], moods: [[{ id: 'a' }], [{ id: 'b' }]], saved_details: [[]] },
    fail: { moods: 1 },
  });
  const heard = [];
  const file = await serverExport(account, { onProgress: name => heard.push(name) });
  assert.deepEqual(calls, ['/account/export', '/account/export/diary', '/account/export/diary?cursor=1',
    '/account/export/moods', '/account/export/moods?cursor=1', '/account/export/saved_details']);
  assert.deepEqual(heard, ['diary', 'moods', 'saved_details']);
  assert.deepEqual(file.data.diary, [{ id: 1 }, { id: 2 }, { id: 3 }]);
  assert.deepEqual(file.data.moods, [{ id: 'a' }], 'what arrived before the failure is kept');
  const entry = name => file.manifest.categories.find(item => item.name === name);
  assert.deepEqual([entry('diary').complete, entry('diary').items], [true, 3]);
  assert.deepEqual([entry('moods').complete, entry('moods').included], [false, true]);
  assert.deepEqual([entry('saved_details').complete, entry('saved_details').included], [true, true]);
  assert.deepEqual(entry('saved_details').not_included, [{ reason: 'pending' }]);
  assert.deepEqual(file.manifest.partial_failures, [{ category: 'moods', source: 'account', reason: 'Something went wrong.' }]);
  assert.deepEqual(file.manifest.excluded, ['Sign-in tokens']);
});

test('a category that fails on its first page is marked as not included', async t => {
  exportServer(t, { pages: { diary: [[{ id: 1 }]], games: [[{ id: 'g' }]] }, fail: { games: 0 } });
  const file = await serverExport(account);
  const games = file.manifest.categories.find(item => item.name === 'games');
  assert.deepEqual([games.included, games.complete, games.items], [false, false, 0]);
  assert.deepEqual(file.data.games, []);
});

test('the server export stops and asks again when the confirmation has run out', async t => {
  exportServer(t, { pages: {}, needsCode: true });
  await assert.rejects(serverExport(account), error => error.code === 'recent_auth_required' && error.purpose === 'export');
});

test('the combined file is assembled in the browser from both parts', async t => {
  exportServer(t, { pages: { diary: [[{ id: 1 }]] }, fail: {} });
  const server = await serverExport(account);
  const device = deviceExport(account, memory({ [`saathi_diary:${account}`]: JSON.stringify([{ id: 'local' }]) }, { broken: [`saathi_relax:${account}`] }));
  const file = combinedExport(server, device, new Date('2026-12-26T11:00:00Z'));
  assert.equal(file.format, ACCOUNT_FORMAT);
  assert.equal(file.generated_at, '2026-12-26T11:00:00.000Z');
  assert.equal(file.server_generated_at, '2026-12-26T10:00:00Z');
  assert.deepEqual(file.account_data.diary, [{ id: 1 }]);
  assert.deepEqual(file.this_browser.diary, [{ id: 'local' }]);
  assert.deepEqual(new Set(file.manifest.categories.map(item => item.source)), new Set(['account', 'this browser']));
  assert.deepEqual(file.manifest.partial_failures.map(item => item.category), ['relax']);
  assert.ok(file.manifest.limitations.some(line => line.includes('Nothing kept only in this browser was sent')));
  assert.equal(exportFilename('account', new Date(2026, 0, 5)), 'joyside-ai-account-export-2026-01-05.json');
});
