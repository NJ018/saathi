// A fake /moods server for the interaction tests, shaped like the real one (docs/MOOD_INSIGHTS.md): the
// deployment flag (`available`), consent, generations, versions, deletion markers, one Home check-in per
// day, limits, import reports, export and Discuss. `failNext` scripts a failure (or 'network') for the next
// request, and `hold` ({ when(request), until }) keeps matching requests waiting. It stores whatever the
// test sends, so tests can check exactly what left the browser.
const json = (body, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
const problem = (status, code, detail, extra = {}) => json({ detail, code, ...extra }, status);
const refusal = (status, code, detail, extra = {}) => ({ refused: { status, code, detail, extra } });
const answer = ({ status, code, detail, extra }) => problem(status, code, detail, extra);
const bytes = text => new TextEncoder().encode(text ?? '').length;
const MOODS = new Set(['low', 'tense', 'okay', 'good', 'great', 'happy', 'calm', 'sad', 'anxious', 'frustrated']);
const QUICK = new Set(['low', 'tense', 'okay', 'good', 'great']);
const QUICK_SOURCES = new Set(['home', 'legacy-home']);
const ADULT = new Set(['kiara', 'aditya']);
const LIMITS = { note_chars: 600, checkins: 2_000, note_bytes: 262_144, import_batch: 25, marker_days: 30, discuss_chars: 1_000, range_days: 366, page: 200 };

let ids = 0;

export function createMoodServer({ adult = () => true } = {}) {
  const accounts = new Map();
  const checkins = [];
  const requests = [];
  const failures = [];
  const server = { available: false, limits: { ...LIMITS }, requests, checkins, replies: [], hold: null };

  const account = id => {
    if (!accounts.has(id)) accounts.set(id, { enabled: false, generation: 1, consented_at: null });
    return accounts.get(id);
  };
  const live = id => checkins.filter(item => item.user === id && !item.deleted);
  const settings = id => {
    const state = account(id);
    const mine = live(id);
    return { available: server.available, enabled: state.enabled, generation: state.generation, checkin_count: mine.length,
      note_bytes: mine.reduce((sum, item) => sum + item.note_bytes, 0), consented_at: state.consented_at, limits: server.limits };
  };
  const listed = item => ({ id: item.id, client_id: item.client_id, mood: item.mood, intensity: item.intensity, has_note: Boolean(item.note),
    day: item.day, recorded_at: item.recorded_at, time_zone: item.time_zone, source: item.source, version: item.version,
    created_at: item.created_at, updated_at: item.updated_at });
  const view = item => ({ ...listed(item), note: item.note, note_bytes: item.note_bytes });
  const quickFor = (user, day) => live(user).find(item => item.day === day && QUICK_SOURCES.has(item.source));
  const stamp = () => new Date(Date.now() + ++ids).toISOString();

  function fence(user, generation, { enabled = true } = {}) {
    const state = account(user);
    if (generation !== state.generation) return refusal(409, 'mood_sync_changed', 'Your cloud mood history changed on another device. Refresh before saving.', { settings: settings(user) });
    if (enabled && !(server.available && state.enabled)) return refusal(409, 'mood_sync_off', 'The cloud mood history is off. Your check-in is still on this device.', { settings: settings(user) });
    return null;
  }

  function room(user, extraCheckins, extraBytes) {
    const current = settings(user);
    if (extraCheckins > 0 && current.checkin_count + extraCheckins > server.limits.checkins) return refusal(409, 'mood_limit', 'Your cloud mood history is full.', { limit: 'checkins' });
    if (extraBytes > 0 && current.note_bytes + extraBytes > server.limits.note_bytes) return refusal(409, 'mood_limit', 'Your cloud mood history has no room for more notes.', { limit: 'note_bytes' });
    return null;
  }

  function check(item) {
    if (!MOODS.has(item.mood) || (QUICK_SOURCES.has(item.source) && !QUICK.has(item.mood))) return refusal(422, 'mood_unknown', 'This mood isn’t one JoySide AI knows.');
    if ([...(item.note ?? '')].length > server.limits.note_chars) return refusal(422, 'mood_note_too_long', 'Too long.', { limit: server.limits.note_chars });
    if (item.recorded_at === null && item.source !== 'legacy-home') return refusal(422, 'mood_date', 'A check-in needs its time.');
    return null;
  }

  function create(user, item, generation, revive = false) {
    if (!server.available) return refusal(404, 'mood_unavailable', 'The cloud mood history isn’t available on this server.');
    const invalid = check(item);
    if (invalid) return invalid;
    const fields = { mood: item.mood, intensity: item.intensity ?? null, note: item.note ?? '', day: item.day,
      recorded_at: item.recorded_at ?? null, time_zone: item.time_zone ?? null, source: item.source };
    const existing = checkins.find(entry => entry.user === user && entry.client_id === item.client_id);
    if (existing && !existing.deleted) {
      const same = ['mood', 'intensity', 'note', 'day', 'source'].every(key => existing[key] === fields[key]);
      return same ? { checkin: existing, created: false }
        : refusal(409, 'mood_exists', 'This check-in is already in your cloud mood history with different details.', { checkin: view(existing) });
    }
    if (existing && !revive) return refusal(410, 'mood_deleted', 'This check-in was deleted from your cloud mood history.');
    const taken = QUICK_SOURCES.has(fields.source) && quickFor(user, fields.day);
    if (taken) return refusal(409, 'mood_home_exists', 'This day already has a Home check-in in your cloud mood history. Choose which one to keep.', { checkin: view(taken) });
    const refused = fence(user, generation) ?? room(user, 1, bytes(fields.note));
    if (refused) return refused;
    const now = stamp();
    if (existing) {
      Object.assign(existing, fields, { deleted: false, note_bytes: bytes(fields.note), version: existing.version + 1, updated_at: now });
      return { checkin: existing, created: true };
    }
    const created = new Date(Number.isFinite(item.created_ms) ? item.created_ms : Date.now() + ids).toISOString();
    const checkin = { id: `cloud-mood-${++ids}`, user, client_id: item.client_id, ...fields, note_bytes: bytes(fields.note), version: 1,
      created_at: created, updated_at: now, deleted: false };
    checkins.push(checkin);
    return { checkin, created: true };
  }

  async function handle(url, options = {}) {
    const { pathname, searchParams } = new URL(url);
    if (!pathname.startsWith('/moods')) return null;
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

    if (pathname === '/moods/settings' && method === 'GET') return json(settings(user));
    if (pathname === '/moods/settings' && method === 'PUT') {
      if (body.enabled) {
        if (!server.available) return problem(404, 'mood_unavailable', 'The cloud mood history isn’t available on this server.');
        if (!body.consent) return problem(422, 'mood_consent_required', 'Turning on the cloud mood history needs your consent.');
        if (!state.enabled) Object.assign(state, { enabled: true, consented_at: new Date().toISOString() });
      } else if (state.enabled) {
        Object.assign(state, { enabled: false, generation: state.generation + 1 });
      }
      return json(settings(user));
    }
    if (pathname === '/moods/checkins' && method === 'GET') {
      const from = searchParams.get('from'), to = searchParams.get('to');
      if (!from || !to || from > to) return problem(422, 'mood_range', 'Choose a range of at most 366 days.');
      const all = live(user).filter(item => item.day >= from && item.day <= to)
        .sort((a, b) => a.day.localeCompare(b.day) || a.id.localeCompare(b.id));
      const start = Number(searchParams.get('cursor') ?? 0);
      const limit = Number(searchParams.get('limit') ?? 200);
      const page = all.slice(start, start + limit);
      return json({ items: page.map(listed), next_cursor: start + limit < all.length ? String(start + limit) : null });
    }
    if (pathname === '/moods/checkins' && method === 'POST') {
      const { generation, ...item } = body;
      const result = create(user, item, generation);
      return result.refused ? answer(result.refused) : json(view(result.checkin), result.created ? 201 : 200);
    }
    if (pathname === '/moods/checkins' && method === 'DELETE') {
      if (Number(searchParams.get('generation')) !== state.generation) return problem(409, 'mood_sync_changed', 'Changed.', { settings: settings(user) });
      const mine = checkins.filter(item => item.user === user);
      for (const item of mine) checkins.splice(checkins.indexOf(item), 1);
      state.generation += 1;
      return json({ deleted: mine.filter(item => !item.deleted).length, generation: state.generation });
    }
    if (parts[1] === 'checkins' && parts[2]) {
      const checkin = checkins.find(item => item.user === user && item.id === decodeURIComponent(parts[2]));
      if (!checkin) return problem(404, 'mood_not_found', 'This check-in isn’t in your cloud mood history.');
      if (method === 'GET') return checkin.deleted ? problem(410, 'mood_deleted', 'Deleted.') : json(view(checkin));
      if (method === 'PATCH') {
        if (!server.available) return problem(404, 'mood_unavailable', 'Unavailable.');
        if (checkin.deleted) return problem(410, 'mood_deleted', 'This check-in was deleted from your cloud mood history.');
        if (body.version !== checkin.version) return problem(409, 'mood_conflict', 'This check-in changed on another device.', { checkin: view(checkin) });
        const { version, generation, ...changes } = body;
        const merged = { ...checkin, ...changes };
        const invalid = check(merged);
        if (invalid) return answer(invalid.refused);
        const refused = fence(user, generation) ?? room(user, 0, bytes(merged.note) - checkin.note_bytes);
        if (refused) return answer(refused.refused);
        Object.assign(checkin, changes, { note_bytes: bytes(merged.note), version: checkin.version + 1, updated_at: stamp() });
        return json(view(checkin));
      }
      if (method === 'DELETE') {
        if (checkin.deleted) return json({ ok: true });
        if (Number(searchParams.get('version')) !== checkin.version) return problem(409, 'mood_conflict', 'Changed.', { checkin: view(checkin) });
        const refused = fence(user, Number(searchParams.get('generation')), { enabled: false });
        if (refused) return answer(refused.refused);
        Object.assign(checkin, { deleted: true, mood: null, intensity: null, note: null, note_bytes: 0, day: null, recorded_at: null,
          time_zone: null, source: null, version: checkin.version + 1 });
        return json({ ok: true });
      }
    }
    if (pathname === '/moods/import') {
      const refused = fence(user, body.generation);
      if (refused) return answer(refused.refused);
      if (body.checkins.length > server.limits.import_batch) return problem(422, 'mood_import_batch', 'Too many.');
      const results = body.checkins.map(item => {
        const result = create(user, item, body.generation, (body.revive ?? []).includes(item.client_id));
        if (!result.refused) return { client_id: item.client_id, status: result.created ? 'imported' : 'skipped', checkin: view(result.checkin) };
        const { code, extra } = result.refused;
        const status = code === 'mood_deleted' ? 'deleted' : ['mood_exists', 'mood_home_exists'].includes(code) ? 'conflict'
          : ['mood_unknown', 'mood_note_too_long', 'mood_date'].includes(code) ? 'unsupported' : 'failed';
        return { client_id: item.client_id, status, code, checkin: extra.checkin ?? null };
      });
      return json({ results, settings: settings(user) });
    }
    if (pathname === '/moods/export') {
      return json({ format: 'saathi-moods', version: 1, exportedAt: new Date().toISOString(), checkins: live(user).map(item => ({
        id: item.client_id, mood: item.mood, intensity: item.intensity, note: item.note, day: item.day, recordedAt: item.recorded_at,
        timeZone: item.time_zone, source: item.source, createdAt: Date.parse(item.created_at), updatedAt: Date.parse(item.updated_at), storage: 'cloud' })) });
    }
    if (pathname === '/moods/discuss') {
      if (ADULT.has(body.companion) && !adult()) return problem(403, 'forbidden', 'Partner companions are available to users aged 18 and older with a saved profile.');
      if ([...body.excerpt].length > server.limits.discuss_chars) return problem(422, 'mood_excerpt_too_long', 'Too long.', { limit: server.limits.discuss_chars });
      return json({ reply: server.replies.shift() ?? 'Thank you for telling me how you feel.', crisis: false, ai_notice: null, companion: body.companion });
    }
    return problem(404, 'not_found', 'Not found.');
  }

  return Object.assign(server, {
    handle,
    failNext: (...items) => failures.push(...items),
    settingsFor: settings,
    enable(user) { Object.assign(account(user), { enabled: true, consented_at: new Date().toISOString() }); server.available = true; },
    // Puts a check-in straight into the cloud mood history, whatever the account's settings.
    seed(user, item) {
      const at = new Date(item.created_ms ?? Date.now() + ++ids).toISOString();
      const checkin = { id: item.id ?? `cloud-mood-${++ids}`, user, client_id: item.client_id ?? `seed-${ids}`, mood: item.mood, intensity: item.intensity ?? null,
        note: item.note ?? '', note_bytes: bytes(item.note), day: item.day, recorded_at: item.recorded_at ?? null, time_zone: item.time_zone ?? null,
        source: item.source ?? 'mood-insights', version: item.version ?? 1, created_at: at, updated_at: item.updated_at ?? at, deleted: false };
      checkins.push(checkin);
      return checkin;
    },
    asked: () => requests.map(request => `${request.method} ${request.path}`),
  });
}
