// A fake /relax server for the interaction tests, shaped like the real one (docs/RELAX_TOGETHER.md). It
// keeps its own clock, which tests move with `advance`, and follows the server's session rules: one open
// session per account, versions, idempotent request IDs, phases closed at the moment they were due, and
// Study Together waiting for the user between phases. `failNext` scripts a failure for the next request.
// The catalogue is relaxCatalog.json, which a backend test keeps identical to the real one. Stories have
// placeholder paragraphs; story writing and narration are scripted with `storyOutcome` and `narration`.
import { readFileSync } from 'node:fs';

const catalog = JSON.parse(readFileSync(new URL('./relaxCatalog.json', import.meta.url), 'utf8'));
const json = (body, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
const problem = (status, code, detail, extra = {}) => json({ detail, code, ...extra }, status);
const OPEN = ['ready', 'running', 'paused', 'waiting'];
const RELAXING = ['breathing', 'relaxation', 'ambient', 'quiet'];
const AWAY_AFTER = 60_000;
const ADULT = new Set(['kiara', 'aditya']);

export { catalog as relaxCatalog };

// Session IDs are never reused, as the server's random ones aren't, even across fresh fake servers.
let ids = 0;

function phaseLength(activity, config) {
  if (activity === 'study') return config.work * 60_000;
  if (['breathing', 'relaxation', 'focus'].includes(activity)) return config.minutes * 60_000;
  if (['ambient', 'quiet'].includes(activity)) return config.minutes ? config.minutes * 60_000 : null;
  return null;
}

function firstState(activity) {
  if (activity === 'study') return { phase: 'focus', round: 1, completed_rounds: 0, away_rounds: 0, focus_ms: 0, break_ms: 0, next: null };
  if (activity === 'story') return { bookmark: 0 };
  if (activity === 'relaxation') return { step: 0 };
  return {};
}

const curatedText = (story, language) => Array.from({ length: 6 }, (_, index) => `${story.title[language]}, part ${index + 1}.`);

export function createRelaxServer({ adult = () => true } = {}) {
  const sessions = [];
  const requests = [];
  const failures = [];
  const written = [];
  const narrations = [];
  const talks = [];
  const script = { storyOutcome: 'accepted', narration: true, writtenToday: 0 };
  let clock = Date.parse('2026-12-23T09:00:00Z');
  const iso = ms => (ms == null ? null : new Date(ms).toISOString());

  function defaults(activity, config) {
    const settings = catalog.activities.find(item => item.id === activity).settings;
    const full = Object.fromEntries(Object.entries(settings).map(([key, limit]) => [key, limit.default]));
    if (activity === 'relaxation') full.script = catalog.scripts[0].id;
    return { ...full, ...config };
  }

  const elapsed = s => {
    const total = s.elapsed_ms + (s.running_since != null ? Math.max(0, clock - s.running_since) : 0);
    return s.phase_ms == null ? total : Math.min(total, s.phase_ms);
  };
  const due = s => (s.status === 'running' && s.phase_ms != null && s.running_since != null ? s.running_since + s.phase_ms - s.elapsed_ms : null);
  const finish = (s, status, how, at) => Object.assign(s, { status, finished: how, completed_at: at, running_since: null });

  function closePhase(s, at, away) {
    s.elapsed_ms = s.phase_ms;
    s.running_since = null;
    if (s.activity !== 'study') return finish(s, 'completed', away ? 'away' : 'timer', at);
    const st = s.state;
    st[st.phase === 'focus' ? 'focus_ms' : 'break_ms'] += s.phase_ms;
    if (st.phase === 'focus') {
      st[away ? 'away_rounds' : 'completed_rounds'] += 1;
      if (st.round < s.config.rounds) st.next = 'short_break';
      else if (s.config.long_break) st.next = 'long_break';
      else { st.next = null; return finish(s, 'completed', away ? 'away' : 'timer', at); }
      s.status = 'waiting';
    } else if (st.phase === 'short_break') {
      st.next = 'focus';
      s.status = 'waiting';
    } else {
      st.next = null;
      finish(s, 'completed', away ? 'away' : 'timer', at);
    }
  }

  function begin(s, phase) {
    if (phase === 'focus') s.state.round += 1;
    s.state.phase = phase;
    s.state.next = null;
    s.phase_ms = { focus: s.config.work, short_break: s.config.short_break, long_break: s.config.long_break }[phase] * 60_000;
    Object.assign(s, { elapsed_ms: 0, running_since: clock, status: 'running' });
  }

  function bank(s) {
    s.elapsed_ms = elapsed(s);
    s.running_since = null;
    s.state[s.state.phase === 'focus' ? 'focus_ms' : 'break_ms'] += s.elapsed_ms;
  }

  // Reading a session brings it up to date first, as the real server does.
  function reconcile(s) {
    const end = due(s);
    if (end != null && clock >= end) {
      closePhase(s, end, clock - end > AWAY_AFTER);
      s.version += 1;
    }
  }

  function apply(s, type) {
    if (!OPEN.includes(s.status)) {
      if (['end', 'complete', 'finish', 'pause'].includes(type)) return false;
      throw Object.assign(new Error('This session has finished. Start a new one instead.'), { status: 409, code: 'session_finished' });
    }
    const timed = s.phase_ms != null;
    switch (type) {
      case 'start':
        if (s.status !== 'ready') return false;
        Object.assign(s, { status: 'running', started_at: clock, running_since: timed ? clock : null });
        return true;
      case 'pause':
        if (!timed) throw Object.assign(new Error('This activity has no timer to pause.'), { status: 422, code: 'not_timed' });
        if (s.status !== 'running') return false;
        Object.assign(s, { elapsed_ms: elapsed(s), running_since: null, status: 'paused' });
        return true;
      case 'resume':
        if (s.status !== 'paused') return false;
        Object.assign(s, { status: 'running', running_since: clock });
        return true;
      case 'restart': {
        const phase = phaseLength(s.activity, s.config);
        Object.assign(s, { state: firstState(s.activity), phase_ms: phase, elapsed_ms: 0, status: 'running',
          running_since: phase != null ? clock : null, started_at: s.started_at ?? clock });
        return true;
      }
      case 'end':
        if (s.status === 'ready') { s.status = 'discarded'; return true; }
        if (s.activity === 'study' && ['running', 'paused'].includes(s.status)) bank(s);
        else if (timed) Object.assign(s, { elapsed_ms: elapsed(s), running_since: null });
        finish(s, 'ended', 'early', clock);
        return true;
      case 'complete': {
        const end = due(s);
        if (end == null || clock < end) return false;    // not due by the server's clock: nothing recorded
        closePhase(s, end, false);
        return true;
      }
      case 'finish':
        if (!timed && s.status === 'running') { finish(s, 'completed', 'user', clock); return true; }
        if (s.activity === 'study' && s.status === 'waiting' && s.state.next === 'long_break') {
          s.state.next = null;
          finish(s, 'completed', 'user', clock);
          return true;
        }
        throw Object.assign(new Error("This session can't be marked as finished yet."), { status: 409, code: 'not_finishable' });
      case 'next':
        if (s.status !== 'waiting') return false;
        begin(s, s.state.next);
        return true;
      case 'skip_break': {
        const st = s.state;
        if (s.status === 'waiting' && st.next === 'short_break') { begin(s, 'focus'); return true; }
        if (s.status === 'waiting' && st.next === 'long_break') { st.next = null; finish(s, 'completed', 'user', clock); return true; }
        if (['running', 'paused'].includes(s.status) && st.phase === 'short_break') { bank(s); begin(s, 'focus'); return true; }
        if (['running', 'paused'].includes(s.status) && st.phase === 'long_break') { bank(s); finish(s, 'completed', 'user', clock); return true; }
        return false;
      }
      default:
        throw Object.assign(new Error('Unknown action'), { status: 422, code: 'unknown_action' });
    }
  }

  function view(s) {
    const time = elapsed(s);
    return {
      id: s.id, activity: s.activity, environment: s.environment, companion: s.companion, language: s.language,
      status: s.status, finished: s.finished, config: s.config, progress: { ...s.state }, phase_ms: s.phase_ms,
      elapsed_ms: s.status === 'discarded' ? 0 : time, remaining_ms: s.phase_ms == null ? null : s.phase_ms - time,
      version: s.version, started_at: iso(s.started_at), completed_at: iso(s.completed_at), created_at: iso(s.created_at),
      updated_at: iso(s.updated_at), encouragement: s.said && s.config.encouragement !== false ? s.said : null, story: storyState(s),
      companion_available: !s.companion || !ADULT.has(s.companion) || adult(),
    };
  }

  function storyState(s) {
    if (s.activity !== 'story') return null;
    const curated = catalog.stories.find(story => story.id === s.config.story);
    if (curated) return { available: Boolean(curated.title[s.language]), title: curated.title[s.language] ?? null, generated: false };
    const story = written.find(item => item.id === s.config.story && item.account === s.account && item.expires > clock);
    return story ? { available: true, title: story.title, generated: true } : { available: false, title: null, generated: true };
  }

  // A finished session as the history list shows it, worked out the way the server's summary() does.
  const record = s => {
    const study = s.activity === 'study';
    return { id: s.id, activity: s.activity, environment: s.environment, companion: s.companion, language: s.language,
      status: s.status, finished: s.finished, duration_ms: study ? s.state.focus_ms + s.state.break_ms : s.phase_ms == null ? null : s.elapsed_ms,
      focus_ms: study ? s.state.focus_ms : s.activity === 'focus' ? s.elapsed_ms : null,
      rounds: study ? s.state.completed_rounds : null, away_rounds: study ? s.state.away_rounds : null,
      started_at: iso(s.started_at), completed_at: iso(s.completed_at) };
  };
  const summary = story => ({ id: story.id, title: story.title, language: story.language, languages: [story.language], category: 'generated',
    ages: 'all', minutes: 3, words: 320, generated: true, theme: story.theme, created_at: iso(story.created), expires_at: iso(story.expires) });
  const liveStories = account => written.filter(story => story.account === account && story.expires > clock);

  function stories(pathname, method, body, account, searchParams) {
    if (pathname === '/relax/stories' && method === 'GET') {
      return json({ stories: liveStories(account).map(summary), daily_limit: 5, written_today: script.writtenToday, saved_limit: 10,
        keep_days: 30, narration: script.narration });
    }
    if (pathname === '/relax/stories' && method === 'POST') {
      const replay = written.find(story => story.account === account && story.request_id === body.request_id);
      if (replay) return json({ status: 'accepted', story: { ...summary(replay), paragraphs: replay.paragraphs }, detail: null, replayed: true });
      script.writtenToday += 1;
      if (script.storyOutcome === 'rejected') {
        const other = catalog.stories.find(item => item.languages.includes(body.language));
        const alternative = other && { id: other.id, title: other.title[body.language], language: body.language, languages: other.languages,
          category: other.category, ages: 'all', minutes: other.minutes[body.language], words: other.words[body.language], generated: false };
        return json({ status: 'rejected', story: null, replayed: false, alternative: alternative ?? null,
          detail: "This story didn't pass JoySide AI's gentle-content check, so it isn't shown. Try another theme, or read one of the curated stories." });
      }
      const story = { id: `0000000${written.length + 1}-aaaa-4bbb-8ccc-dddddddddddd`, account, request_id: body.request_id, theme: body.theme,
        language: body.language, title: `A ${body.theme} story`, paragraphs: Array.from({ length: 5 }, (_, i) => `Written paragraph ${i + 1}.`),
        created: clock, expires: clock + 30 * 86_400_000 };
      written.push(story);
      return json({ status: 'accepted', story: { ...summary(story), paragraphs: story.paragraphs }, detail: null, replayed: false });
    }
    if (pathname === '/relax/narration') {
      narrations.push(body);
      if (!script.narration) return problem(503, 'narration_unavailable', "Reading aloud isn't set up on this server. The story is still here to read.");
      return json({ audio_b64: 'dGVzdA==', media_type: 'audio/mpeg', characters: 1200, voice: body.companion ? 'companion' : 'narrator', replayed: false });
    }
    const id = decodeURIComponent(pathname.split('/')[3]);
    const curated = catalog.stories.find(story => story.id === id);
    if (method === 'GET' && curated) {
      const language = searchParams.get('language') ?? 'english';
      if (!curated.languages.includes(language)) {
        return problem(422, 'language_unavailable', "This story isn't available in that language.", { languages: curated.languages });
      }
      return json({ id, title: curated.title[language], language, languages: curated.languages, category: curated.category, ages: 'all',
        minutes: curated.minutes[language], words: curated.words[language], generated: false, paragraphs: curatedText(curated, language) });
    }
    const story = liveStories(account).find(item => item.id === id);
    if (!story) return problem(404, 'story_unavailable', 'This story is no longer available.');
    if (method === 'DELETE') { written.splice(written.indexOf(story), 1); return json({ ok: true }); }
    return json({ ...summary(story), paragraphs: story.paragraphs });
  }

  const mine = account => sessions.filter(s => s.account === account);
  const openOf = account => mine(account).find(s => OPEN.includes(s.status));

  async function handle(url, options = {}) {
    const { pathname, searchParams } = new URL(url);
    if (!pathname.startsWith('/relax')) return null;
    const method = options.method ?? 'GET';
    const account = options.headers?.get?.('X-Saathi-Account') ?? null;
    const body = options.body ? JSON.parse(options.body) : null;
    requests.push({ method, path: pathname, body, account });
    if (failures.length) {
      const failure = failures.shift();
      if (failure === 'network') throw new TypeError('Failed to fetch');
      return problem(failure.status, failure.code, failure.detail ?? 'failed', failure.extra);
    }
    if (pathname === '/relax/catalog') return json({ ...catalog, retention: { history_days: 365, story_days: 30 } });
    if (pathname.startsWith('/relax/stories') || pathname === '/relax/narration') return stories(pathname, method, body, account, searchParams);
    if (pathname === '/relax/sessions/current') {
      const open = openOf(account);
      if (open) reconcile(open);
      return json({ session: open && OPEN.includes(open.status) ? view(open) : null });
    }
    if (pathname === '/relax/sessions' && method === 'POST') {
      const replay = mine(account).find(s => s.request_id === body.request_id);
      if (replay) return json(view(replay), 201);
      if (body.companion && ADULT.has(body.companion) && !adult()) return problem(403, 'companion_unavailable', 'Not available.');
      const open = openOf(account);
      if (open) reconcile(open);
      if (open && OPEN.includes(open.status)) {
        return problem(409, 'session_open', 'Another Relax Together session is still open. Resume it or end it first.', { session: view(open) });
      }
      const config = defaults(body.activity, body.config ?? {});
      if (body.activity === 'breathing' && config.exhale < config.inhale) return problem(422, 'invalid_settings', 'Breathing out should be as long as breathing in.');
      const s = { id: `relax-${String(ids += 1).padStart(4, '0')}`, account, request_id: body.request_id, activity: body.activity,
        environment: body.environment ?? 'rainy-window', companion: body.companion ?? null, language: body.language ?? 'english',
        status: 'ready', finished: null, config, state: firstState(body.activity), phase_ms: phaseLength(body.activity, config),
        elapsed_ms: 0, running_since: null, version: 1, started_at: null, completed_at: null, created_at: clock, updated_at: clock };
      if (body.start) apply(s, 'start');
      sessions.push(s);
      return json(view(s), 201);
    }
    if (pathname === '/relax/sessions' && method === 'GET') {
      const done = mine(account).filter(s => !OPEN.includes(s.status)).reverse();
      const limit = Number(searchParams.get('limit') ?? 20);
      // A keyset cursor, as the server's: the page after a given record, so deleting one never skips another.
      const after = searchParams.get('cursor');
      const start = after ? done.findIndex(s => s.id === after) + 1 : 0;
      const page = done.slice(start, start + limit);
      return json({ items: page.map(record), next_cursor: start + limit < done.length ? page.at(-1).id : null });
    }
    if (pathname === '/relax/sessions' && method === 'DELETE') {
      const done = mine(account).filter(s => !OPEN.includes(s.status));
      for (const s of done) sessions.splice(sessions.indexOf(s), 1);
      return json({ deleted: done.length });
    }
    if (pathname === '/relax/stats') {
      const done = mine(account).filter(s => !OPEN.includes(s.status)).map(record);
      const counts = {};
      for (const item of done) counts[item.activity] = (counts[item.activity] ?? 0) + 1;
      return json({ completed: done.filter(item => item.status === 'completed').length,
        ended_early: done.filter(item => item.status === 'ended').length,
        focus_ms: done.reduce((sum, item) => sum + (item.focus_ms ?? 0), 0),
        relaxation_ms: done.filter(item => RELAXING.includes(item.activity)).reduce((sum, item) => sum + (item.duration_ms ?? 0), 0),
        by_activity: Object.entries(counts).map(([activity, n]) => ({ activity, sessions: n })),
        since: iso(clock - 365 * 86400_000), retention_days: 365 });
    }
    const match = /^\/relax\/sessions\/([^/]+)(\/actions|\/encourage|\/talk|\/words)?$/.exec(pathname);
    if (!match) return problem(404, 'not_found', 'Not found.');
    const s = mine(account).find(item => item.id === match[1]);
    if (!s || s.status === 'discarded') return problem(404, 'session_not_found', "This session doesn't exist or has been deleted.");
    reconcile(s);
    if (method === 'GET' && !match[2]) return json(view(s));
    if (method === 'DELETE') { sessions.splice(sessions.indexOf(s), 1); return json({ ok: true }); }
    if (method === 'PATCH') {
      if (body.version !== s.version) return problem(409, 'version_conflict', 'This session changed in another tab.', { session: view(s) });
      if (!OPEN.includes(s.status)) return problem(409, 'session_finished', 'This session has finished.');
      if (body.environment) s.environment = body.environment;
      if (body.step != null && s.activity === 'relaxation') s.state.step = Math.min(body.step, 100);
      if (body.sound && ['ambient', 'focus', 'study'].includes(s.activity)) s.config = { ...s.config, sound: body.sound };
      if (body.bookmark != null && s.activity === 'story') s.state.bookmark = body.bookmark;
      if (body.language && body.language !== s.language) {
        const curated = catalog.stories.find(story => story.id === s.config.story);
        if (s.activity === 'story' && curated && !curated.languages.includes(body.language)) {
          return problem(422, 'language_unavailable', "This story isn't available in that language.", { languages: curated.languages });
        }
        s.language = body.language;
      }
      s.version += 1;
      return json(view(s));
    }
    if (match[2] === '/encourage') {
      if (!s.companion || s.config.encouragement === false) return problem(409, 'encouragement_off', 'Encouragement is turned off for this session.');
      if (body.version !== s.version) return problem(409, 'version_conflict', 'This session changed in another tab.', { session: view(s) });
      const seq = (s.said?.seq ?? 0) + 1;
      s.said = { line: `${s.companion}.requested.${seq % 2}`, moment: 'requested', seq, text: `A kind word from ${s.companion}, number ${seq}.`, companion: s.companion };
      s.version += 1;
      return json(view(s));
    }
    if (match[2] === '/talk' || match[2] === '/words') {
      talks.push({ kind: match[2].slice(1), session: s.id, body });
      if (!OPEN.includes(s.status)) return problem(409, 'session_finished', 'This session has finished.');
      if (!s.companion) return problem(409, 'no_companion', 'This session has no companion.');
      if (ADULT.has(s.companion) && !adult()) return problem(403, 'forbidden', "That companion isn't available for this account.");
      if (match[2] === '/words' && s.config.encouragement === false) return problem(409, 'encouragement_off', 'Encouragement is turned off for this session.');
      if (match[2] === '/talk' && !['quiet', 'gratitude'].includes(s.activity)) return problem(409, 'no_conversation', 'Talking with a companion is part of Quiet Conversation.');
      const crisis = /kill myself/i.test(body.message ?? '');
      const reply = crisis ? 'Please reach out to someone right now. You can call a crisis line in your country.'
        : match[2] === '/words' ? 'You are doing fine. Take all the time you need.' : `I hear you. (${body.message.length} characters)`;
      return json({ reply, crisis, ai_notice: null, companion: s.companion, replayed: false });
    }
    try {
      const copy = structuredClone(s);
      if (!apply(copy, body.type)) return json(view(s));
      if (body.version !== s.version) {
        return problem(409, 'version_conflict', 'This session changed in another tab. Here is the latest.', { session: view(s) });
      }
      Object.assign(s, copy, { version: s.version + 1, updated_at: clock });
      if (s.status === 'discarded') {
        const shown = view(s);
        sessions.splice(sessions.indexOf(s), 1);
        return json(shown);
      }
      return json(view(s));
    } catch (error) {
      return problem(error.status ?? 500, error.code ?? 'error', error.message);
    }
  }

  return {
    handle, requests, sessions, written, narrations, talks, script,
    now: () => clock,
    advance(ms) { clock += ms; },
    failNext(failure) { failures.push(failure); },
    // A session made directly, as if from another tab or device.
    open(account, activity, config = {}, fields = {}) {
      const id = `relax-${String(ids += 1).padStart(4, '0')}`;
      const full = defaults(activity, config);
      const s = { id, account, request_id: `seed-${id}`, activity, environment: 'rainy-window', companion: null, language: 'english',
        status: 'ready', finished: null, config: full, state: firstState(activity), phase_ms: phaseLength(activity, full), elapsed_ms: 0,
        running_since: null, version: 1, started_at: null, completed_at: null, created_at: clock, updated_at: clock, ...fields };
      apply(s, 'start');
      sessions.push(s);
      return s;
    },
    act(id, type) {
      const s = sessions.find(item => item.id === id);
      reconcile(s);
      if (apply(s, type)) s.version += 1;
      return view(s);
    },
    view: id => view(sessions.find(item => item.id === id)),
  };
}
