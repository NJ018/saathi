// A fake /diary server for the interaction tests, shaped like the real one (docs/MY_DIARY.md): the
// deployment flag (`available`), consent, generations, versions, deletion markers, limits, import reports,
// export and Discuss. `failNext` scripts a failure (or 'network') for the next request, and `hold`
// ({ when(request), until }) keeps matching requests waiting. Everything it stores is whatever the test
// sends, so tests can check exactly what left the browser.
const json = (body, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
const problem = (status, code, detail, extra = {}) => json({ detail, code, ...extra }, status);
const refusal = (status, code, detail, extra = {}) => ({ refused: { status, code, detail, extra } });
const answer = ({ status, code, detail, extra }) => problem(status, code, detail, extra);
const bytes = text => new TextEncoder().encode(text).length;
const ADULT = new Set(['kiara', 'aditya']);
const LIMITS = { body_chars: 50_000, entries: 1_000, bytes: 1_048_576, import_batch: 25, marker_days: 30, discuss_chars: 2_000 };

let ids = 0;

export function createDiaryServer({ adult = () => true } = {}) {
  const accounts = new Map();
  const entries = [];
  const requests = [];
  const failures = [];
  const server = { available: false, limits: { ...LIMITS }, requests, entries, replies: [], hold: null };

  const account = id => {
    if (!accounts.has(id)) accounts.set(id, { enabled: false, generation: 1, consented_at: null });
    return accounts.get(id);
  };
  const live = id => entries.filter(entry => entry.user === id && !entry.deleted);
  const settings = id => {
    const state = account(id);
    const mine = live(id);
    return { available: server.available, enabled: state.enabled, generation: state.generation, entry_count: mine.length,
      content_bytes: mine.reduce((sum, entry) => sum + entry.bytes, 0), consented_at: state.consented_at, limits: server.limits };
  };
  const view = entry => ({ id: entry.id, client_id: entry.client_id, title: entry.title, body: entry.body, day: entry.day,
    mood: entry.mood, tags: entry.tags, version: entry.version, bytes: entry.bytes, created_at: entry.created_at, updated_at: entry.updated_at });
  const count = (fields) => bytes(fields.title) + bytes(fields.body) + fields.tags.reduce((sum, tag) => sum + bytes(tag), 0);
  const newest = (a, b) => b.day.localeCompare(a.day) || b.created_at.localeCompare(a.created_at) || b.id.localeCompare(a.id);

  function fence(user, generation, { enabled = true } = {}) {
    const state = account(user);
    if (generation !== state.generation) return refusal(409, 'diary_sync_changed', 'Your cloud journal changed on another device. Refresh before saving.', { settings: settings(user) });
    if (enabled && !(server.available && state.enabled)) return refusal(409, 'diary_sync_off', 'The cloud journal is off.', { settings: settings(user) });
    return null;
  }

  function room(user, extraEntries, extraBytes) {
    const current = settings(user);
    if (extraEntries > 0 && current.entry_count + extraEntries > server.limits.entries) return refusal(409, 'diary_quota_entries', 'Your cloud journal is full.');
    if (extraBytes > 0 && current.content_bytes + extraBytes > server.limits.bytes) return refusal(409, 'diary_quota_bytes', 'Your cloud journal has no room for this much writing.');
    return null;
  }

  function create(user, item, generation, revive = false) {
    if (!server.available) return refusal(404, 'diary_unavailable', 'The cloud journal isn’t available on this server.');
    if (!item.body?.trim()) return refusal(422, 'diary_entry_blank', 'An entry needs some writing.');
    if ([...item.body].length > server.limits.body_chars) return refusal(422, 'diary_entry_too_long', 'Too long.', { limit: server.limits.body_chars });
    const fields = { title: item.title ?? '', body: item.body, day: item.day, mood: item.mood ?? '', tags: item.tags ?? [] };
    const existing = entries.find(entry => entry.user === user && entry.client_id === item.client_id);
    if (existing && !existing.deleted) {
      const same = ['title', 'body', 'day', 'mood'].every(key => existing[key] === fields[key]) && JSON.stringify(existing.tags) === JSON.stringify(fields.tags);
      return same ? { entry: existing, created: false }
        : refusal(409, 'diary_exists', 'Already in the cloud with different writing.', { entry: view(existing) });
    }
    if (existing && !revive) return refusal(410, 'diary_deleted', 'This entry was deleted from the cloud journal.');
    const refused = fence(user, generation) ?? room(user, 1, count(fields));
    if (refused) return refused;
    const now = new Date(Date.now() + ids).toISOString();
    if (existing) {
      Object.assign(existing, fields, { deleted: false, bytes: count(fields), version: existing.version + 1, updated_at: now });
      return { entry: existing, created: true };
    }
    const created = new Date(Number.isFinite(item.created_ms) ? item.created_ms : Date.now() + ids).toISOString();
    const entry = { id: `cloud-${++ids}`, user, client_id: item.client_id, ...fields, bytes: count(fields), version: 1,
      created_at: created, updated_at: now, deleted: false };
    entries.push(entry);
    return { entry, created: true };
  }

  async function handle(url, options = {}) {
    const { pathname, searchParams } = new URL(url);
    if (!pathname.startsWith('/diary')) return null;
    const method = options.method ?? 'GET';
    const user = options.headers?.get?.('X-Saathi-Account') ?? null;
    const body = options.body ? JSON.parse(options.body) : null;
    const request = { method, path: pathname, query: Object.fromEntries(searchParams), body, account: user };
    requests.push(request);
    if (server.hold?.when(request)) await server.hold.until;
    if (failures.length) {
      const failure = failures.shift();
      if (failure === 'network') throw new TypeError('Failed to fetch');
      return problem(failure.status, failure.code, failure.detail ?? 'failed', failure.extra);
    }
    if (!user) return problem(401, 'unauthenticated', 'Sign in to continue.');
    const state = account(user);
    const parts = pathname.split('/').filter(Boolean);

    if (pathname === '/diary/settings' && method === 'GET') return json(settings(user));
    if (pathname === '/diary/settings' && method === 'PUT') {
      if (body.enabled) {
        if (!server.available) return problem(404, 'diary_unavailable', 'The cloud journal isn’t available on this server.');
        if (!body.consent) return problem(422, 'diary_consent_required', 'Turning on the cloud journal needs your consent.');
        if (!state.enabled) Object.assign(state, { enabled: true, consented_at: new Date().toISOString() });
      } else if (state.enabled) {
        Object.assign(state, { enabled: false, generation: state.generation + 1 });
      }
      return json(settings(user));
    }
    if (pathname === '/diary/calendar' && method === 'GET') {
      const month = searchParams.get('month');
      const days = {};
      for (const entry of live(user)) if (entry.day.startsWith(`${month}-`)) days[entry.day] = (days[entry.day] ?? 0) + 1;
      return json({ month, days });
    }
    if (pathname === '/diary/entries' && method === 'GET') {
      const all = live(user).sort(newest);
      const start = Number(searchParams.get('cursor') ?? 0);
      const limit = Number(searchParams.get('limit') ?? 20);
      const page = all.slice(start, start + limit);
      return json({ items: page.map(view), next_cursor: start + limit < all.length ? String(start + limit) : null });
    }
    if (pathname === '/diary/entries' && method === 'POST') {
      const { generation, ...item } = body;
      const result = create(user, item, generation);
      return result.refused ? answer(result.refused) : json(view(result.entry), result.created ? 201 : 200);
    }
    if (pathname === '/diary/entries' && method === 'DELETE') {
      if (Number(searchParams.get('generation')) !== state.generation) return problem(409, 'diary_sync_changed', 'Changed.', { settings: settings(user) });
      const mine = entries.filter(entry => entry.user === user);
      for (const entry of mine) entries.splice(entries.indexOf(entry), 1);
      state.generation += 1;
      return json({ deleted: mine.filter(entry => !entry.deleted).length, generation: state.generation });
    }
    if (parts[1] === 'entries' && parts[2]) {
      const entry = entries.find(item => item.user === user && item.id === decodeURIComponent(parts[2]));
      if (!entry) return problem(404, 'diary_not_found', 'This entry isn’t in your cloud journal.');
      if (method === 'GET') return entry.deleted ? problem(410, 'diary_deleted', 'Deleted.') : json(view(entry));
      if (method === 'PUT') {
        if (!server.available) return problem(404, 'diary_unavailable', 'Unavailable.');
        if (entry.deleted) return problem(410, 'diary_deleted', 'This entry was deleted from the cloud journal.');
        if (body.version !== entry.version) return problem(409, 'diary_conflict', 'This entry changed on another device.', { entry: view(entry) });
        const { version, generation, ...changes } = body;
        const merged = { title: entry.title, body: entry.body, day: entry.day, mood: entry.mood, tags: entry.tags, ...changes };
        const refused = fence(user, generation) ?? room(user, 0, count(merged) - entry.bytes);
        if (refused) return answer(refused.refused);
        Object.assign(entry, merged, { bytes: count(merged), version: entry.version + 1, updated_at: new Date(Date.now() + ++ids).toISOString() });
        return json(view(entry));
      }
      if (method === 'DELETE') {
        if (entry.deleted) return json({ ok: true });
        if (Number(searchParams.get('version')) !== entry.version) return problem(409, 'diary_conflict', 'Changed.', { entry: view(entry) });
        const refused = fence(user, Number(searchParams.get('generation')), { enabled: false });
        if (refused) return answer(refused.refused);
        Object.assign(entry, { deleted: true, title: null, body: null, day: null, mood: null, tags: null, bytes: 0, version: entry.version + 1 });
        return json({ ok: true });
      }
    }
    if (pathname === '/diary/import') {
      const refused = fence(user, body.generation);
      if (refused) return answer(refused.refused);
      if (body.entries.length > server.limits.import_batch) return problem(422, 'diary_import_batch', 'Too many.');
      const results = body.entries.map(item => {
        const result = create(user, item, body.generation, (body.revive ?? []).includes(item.client_id));
        if (!result.refused) return { client_id: item.client_id, status: result.created ? 'imported' : 'skipped', entry: view(result.entry) };
        const { code, extra } = result.refused;
        const status = code === 'diary_deleted' ? 'deleted' : code === 'diary_exists' ? 'conflict'
          : ['diary_entry_blank', 'diary_entry_too_long'].includes(code) ? 'unsupported' : 'failed';
        return { client_id: item.client_id, status, code, entry: extra.entry ?? null };
      });
      return json({ results, settings: settings(user) });
    }
    if (pathname === '/diary/export') {
      return json({ format: 'saathi-diary', version: 1, exportedAt: new Date().toISOString(), entries: live(user).sort(newest).map(entry => ({
        id: entry.client_id, title: entry.title, body: entry.body, day: entry.day, mood: entry.mood, tags: entry.tags,
        gratitude: entry.tags.includes('gratitude'), createdAt: Date.parse(entry.created_at), updatedAt: Date.parse(entry.updated_at), storage: 'cloud' })) });
    }
    if (pathname === '/diary/discuss') {
      if (ADULT.has(body.companion) && !adult()) return problem(403, 'forbidden', 'Partner companions are available to users aged 18 and older with a saved profile.');
      if ([...body.excerpt].length > server.limits.discuss_chars) return problem(422, 'diary_excerpt_too_long', 'Too long.', { limit: server.limits.discuss_chars });
      return json({ reply: server.replies.shift() ?? 'Thank you for sharing that with me.', crisis: false, ai_notice: null, companion: body.companion });
    }
    return problem(404, 'not_found', 'Not found.');
  }

  return Object.assign(server, {
    handle,
    failNext: (...items) => failures.push(...items),
    settingsFor: settings,
    enable(user) { Object.assign(account(user), { enabled: true, consented_at: new Date().toISOString() }); server.available = true; },
    // Puts an entry straight into the cloud journal, whatever the account's settings.
    seed(user, item) {
      const fields = { title: item.title ?? '', body: item.body, day: item.day, mood: item.mood ?? '', tags: item.tags ?? [] };
      const at = new Date(item.created_ms ?? Date.now() + ++ids).toISOString();
      const entry = { id: `cloud-${++ids}`, user, client_id: item.client_id, ...fields, bytes: count(fields), version: item.version ?? 1,
        created_at: at, updated_at: at, deleted: false };
      entries.push(entry);
      return entry;
    },
    asked: () => requests.map(request => `${request.method} ${request.path}`),
  });
}
