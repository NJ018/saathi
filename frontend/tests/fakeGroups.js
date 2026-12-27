// A fake /groups server for the interaction tests, shaped like the real one (docs/GROUP_CHATS.md).
// Companions answer a message in turn as "<Name> reply <n>": the members @mentioned, in order, or else
// the first available member. "I want to die" gets JoySide AI's support message instead. `failNext` scripts
// a failure for the next send, and `hold` keeps the next send waiting until it is released.

const PRESETS = [
  { template: 'family', name: 'Family Room', description: 'A little catch-up after a long day.', icon: 'home', tone: 'peach', members: ['maa', 'papa', 'arjun', 'ananya'] },
  { template: 'friends', name: 'Best Friends', description: 'Small stories and big feelings.', icon: 'heart', tone: 'lilac', members: ['aarav', 'meera'] },
  { template: 'career', name: 'Career Guidance', description: 'Think through your next step.', icon: 'briefcase', tone: 'sage', members: ['arjun', 'kabir'] },
  { template: 'weekend', name: 'Weekend Hangout', description: 'Make low-key plans with your picks.', icon: 'sun', tone: 'honey', members: ['aarav', 'meera', 'ananya'] },
];
const json = (body, status = 200, headers = {}) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json', ...headers } });
const problem = (status, code, detail, extra = {}) => json({ detail, code, ...extra }, status);

export function createGroupServer(personas, { adult = () => true } = {}) {
  const characters = new Map(personas.flatMap(category => category.characters.map(character => [character.key, { ...character, adultsOnly: category.adults_only }])));
  const groups = [];
  const messages = new Map();
  const memories = new Map();
  const requests = [];
  const sends = [];
  const failures = [];
  let seeded = false;
  let held = null;
  let clock = Date.parse('2026-12-19T09:00:00Z');
  let ids = 0;
  const now = () => new Date(clock += 1000).toISOString();
  const nextId = prefix => `${prefix}-${String(ids += 1).padStart(4, '0')}`;
  const available = key => Boolean(characters.get(key)) && (!characters.get(key).adultsOnly || adult());

  function make({ template = null, name, description = '', icon = 'people', tone = 'lilac', members, request_id = null }) {
    const created = now();
    const group = { id: nextId('group'), template, status: 'active', name, description, icon, tone, image: null,
      members: members.map((key, position) => ({ companion: key, position, sees_from_seq: 0, joined_at: created })),
      settings: { accents: true, use_history: true, remember_details: false }, revision: 1, epoch: 1, last_seq: 0, read_seq: 0,
      request_id, last_message_at: null, created_at: created, updated_at: created };
    groups.push(group);
    messages.set(group.id, []);
    memories.set(group.id, []);
    return group;
  }

  function view(group, replayed = false) {
    const list = messages.get(group.id);
    const last = list.at(-1);
    const { status, request_id, ...rest } = group;
    return { ...rest, members: group.members.map(member => ({ ...member, available: available(member.companion) })),
      unread: list.filter(message => message.sender !== 'user' && message.seq > group.read_seq).length, generating: Boolean(group.generating),
      can_send: group.members.filter(member => available(member.companion)).length >= 2,
      last_message: last ? { sender: last.sender, companion: last.companion, text: last.text, crisis: last.crisis, created_at: last.created_at } : null,
      history_limit: 2000, replayed };
  }

  const live = () => groups.filter(group => group.status === 'active');
  const find = id => live().find(group => group.id === id);
  const conflict = group => problem(409, 'version_conflict', 'This group changed in another tab. Here is the latest.', { group: view(group) });

  function membersProblem(keys) {
    if (new Set(keys).size !== keys.length) return 'Each companion can be in a group once.';
    if (keys.length < 2) return 'A group needs at least 2 companions.';
    if (keys.length > 6) return 'A group can have up to 6 companions.';
    if (keys.filter(key => characters.get(key)?.adultsOnly).length > 1) return 'A group can include one Partner companion.';
    return '';
  }

  function message(group, fields) {
    group.last_seq += 1;
    const entry = { id: nextId('message'), seq: group.last_seq, companion: null, mentions: [], not_asked: [], turn_id: null, reply_to: null,
      status: null, failure: null, crisis: false, created_at: now(), ...fields };
    messages.get(group.id).push(entry);
    group.last_message_at = entry.created_at;
    return entry;
  }

  function mentioned(group, text) {
    const present = group.members.map(member => member.companion).filter(available);
    const found = [];
    for (const match of text.matchAll(/(?<![\w@])@([\p{L}\p{N}_-]+)/gu)) {
      const key = present.find(item => characters.get(item).name.split(/\s+/)[0].toLowerCase() === match[1].toLowerCase());
      if (key && !found.includes(key)) found.push(key);
    }
    return { present, found };
  }

  async function send(group, body) {
    sends.push({ group: group.id, ...body });
    const list = messages.get(group.id);
    let mine = list.find(item => item.sender === 'user' && item.turn_id === body.turn_id);
    if (mine && mine.text !== body.text) return problem(409, 'turn_mismatch', 'This message ID was already used for a different message.');
    if (mine?.status === 'answered') {
      return json({ group: view(group), messages: [mine, ...list.filter(item => item.reply_to === mine.id)], not_asked: [], replayed: true });
    }
    if (!mine && body.epoch !== group.epoch) return problem(409, 'conversation_cleared', 'This conversation was cleared.', { group: view(group) });
    const { present, found } = mentioned(group, body.text);
    if (!mine) mine = message(group, { sender: 'user', text: body.text, turn_id: body.turn_id, status: 'pending', mentions: found });
    group.generating = true;
    if (held) await held.promise;
    group.generating = false;
    const failure = failures.shift();
    if (failure) {
      if (failure.stored !== false) Object.assign(mine, { status: 'failed', failure: failure.failure ?? 'no_reply' });
      else list.splice(list.indexOf(mine), 1);
      return problem(failure.status ?? 502, failure.code ?? 'reply_failed', failure.detail ?? 'The companions couldn’t answer just now.',
        failure.group ? { group: view(group) } : {});
    }
    const speakers = found.length ? found.slice(0, 3) : present.slice(0, 1);
    mine.not_asked = found.slice(3);
    const crisis = /want to die/i.test(body.text);
    const replies = crisis
      ? [message(group, { sender: 'safety', text: 'If you might act on these thoughts, please call a helpline now.', reply_to: mine.id, crisis: true })]
      : speakers.map(key => message(group, { sender: 'companion', companion: key, reply_to: mine.id,
        text: `${characters.get(key).name} reply ${list.filter(item => item.companion === key).length + 1}` }));
    Object.assign(mine, { status: 'answered', failure: null, crisis });
    return json({ group: view(group), messages: [mine, ...replies], not_asked: mine.not_asked.map(key => characters.get(key).name), replayed: false });
  }

  // The server makes the four preset rooms the first time the list is asked for.
  function seed() {
    if (seeded) return;
    seeded = true;
    for (const preset of [...PRESETS].reverse()) make(preset);
  }

  async function handle(url, options = {}) {
    const address = new URL(url);
    if (!address.pathname.startsWith('/groups')) return null;
    const method = options.method ?? 'GET';
    const [, , id, part, extra] = address.pathname.split('/');
    const body = typeof options.body === 'string' ? JSON.parse(options.body) : options.body;
    requests.push({ method, path: address.pathname, query: Object.fromEntries(address.searchParams), body: typeof options.body === 'string' ? body : undefined });
    if (!id) {
      if (method === 'GET') {
        // `presets=false` (Home) lists what exists and creates nothing.
        if (address.searchParams.get('presets') !== 'false') seed();
        return json(live().map(group => view(group)).reverse());
      }
      const earlier = groups.find(group => group.request_id === body.request_id);
      if (earlier) return json(view(earlier, true), 201);
      const issue = membersProblem(body.members);
      if (issue) return problem(422, 'invalid_members', issue);
      return json(view(make({ name: body.name.trim(), description: body.description ?? '', members: body.members, request_id: body.request_id })), 201);
    }
    const group = find(id);
    if (!group) return problem(404, 'not_found', 'This group doesn’t exist.');
    if (!part) {
      if (method === 'GET') return json(view(group));
      if (method === 'DELETE') {
        group.status = 'deleted';
        messages.set(group.id, []);
        memories.set(group.id, []);
        return json({ ok: true });
      }
      if (body.revision !== group.revision) return conflict(group);
      if (body.name != null) group.name = body.name;
      if (body.description != null) group.description = body.description;
      if (body.settings) group.settings = { ...group.settings, ...body.settings };
      group.revision += 1;
      return json(view(group));
    }
    if (part === 'members') {
      if (body.revision !== group.revision) return conflict(group);
      const issue = membersProblem(body.members);
      if (issue) return problem(422, 'invalid_members', issue);
      const before = new Map(group.members.map(member => [member.companion, member]));
      group.members = body.members.map((key, position) => ({ ...(before.get(key) ?? { companion: key, joined_at: now(),
        sees_from_seq: body.share_history?.includes(key) ? 0 : group.last_seq + 1 }), position }));
      group.revision += 1;
      return json(view(group));
    }
    if (part === 'image') {
      if (method === 'GET') return group.image ? new Response(new Blob(['picture'], { type: 'image/webp' })) : problem(404, 'not_found', 'No picture.');
      group.image = method === 'PUT' ? { digest: nextId('digest'), width: 512, height: 512 } : null;
      group.revision += 1;
      return json(view(group));
    }
    if (part === 'messages') {
      if (method === 'POST') return send(group, body);
      const list = messages.get(group.id);
      const before = Number(address.searchParams.get('cursor') ?? Infinity);
      const limit = Number(address.searchParams.get('limit') ?? 50);
      const older = list.filter(item => item.seq < before);
      const items = older.slice(-limit);
      return json({ items, next_cursor: older.length > limit ? String(items[0].seq) : null, epoch: group.epoch });
    }
    if (part === 'read') {
      group.read_seq = Math.max(group.read_seq, Math.min(body.seq, group.last_seq));
      return json(view(group));
    }
    if (part === 'clear') {
      if (body.conversation) { messages.set(group.id, []); group.epoch += 1; group.read_seq = group.last_seq; group.last_message_at = null; }
      if (body.memories) memories.set(group.id, []);
      return json(view(group));
    }
    if (part === 'memories') {
      if (method === 'DELETE') {
        memories.set(group.id, memories.get(group.id).filter(item => item.id !== extra));
        return json({ ok: true });
      }
      return json(memories.get(group.id));
    }
    return problem(404, 'not_found', 'Not found.');
  }

  return {
    handle, seed, requests, sends, groups, messages,
    failNext(failure = {}) { failures.push(failure); },
    hold() { let release; held = { promise: new Promise(resolve => { release = resolve; }) }; return () => { held = null; release(); }; },
    remember(groupId, content) {
      memories.get(groupId).push({ id: nextId('memory'), kind: 'goal', content, source_seq: 0, created_at: now(), expires_at: now() });
    },
    byTemplate: template => groups.find(group => group.template === template),
  };
}
