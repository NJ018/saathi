import test from 'node:test';
import assert from 'node:assert/strict';
import { abortable, abortError, automaticRetry, BUSY_RETRY_LIMIT, conversationHistory, failureFor, INTERRUPTED,
  placeReply, restoreTurnStatus, VOICE_LOST } from '../src/lib/turns.js';
import { loadChats } from '../src/lib/state.js';

const apiError = (status, code, message = 'Server said no', retryAfter = null) =>
  Object.assign(new Error(message), { status, code, retryAfter });

test('failures explain what happened and whether retrying can help', () => {
  assert.deepEqual(failureFor(abortError('cancelled')), { text: 'You stopped waiting for this reply.', retryable: true });
  assert.match(failureFor(abortError('timeout')).text, /taking too long/);
  assert.deepEqual(failureFor(new TypeError('Failed to fetch')),
    { text: 'Couldn’t reach JoySide AI. Check your connection and try again.', retryable: true });
  assert.match(failureFor(new TypeError('Failed to fetch'), { offline: true }).text, /You’re offline/);
  assert.equal(failureFor(apiError(409, 'turn_in_progress')).retryable, true);
  assert.deepEqual(failureFor(apiError(429, 'usage_limit_reached', 'You’ve reached today’s message limit.')),
    { text: 'You’ve reached today’s message limit.', retryable: false });
  assert.match(failureFor(apiError(429, 'rate_limited', 'x', 30)).text, /Try again in 30 seconds/);
  assert.equal(failureFor(apiError(401, 'unauthenticated')).retryable, false);
  assert.deepEqual(failureFor(apiError(504, 'provider_timeout', 'Groq took too long to respond. Please try again.')),
    { text: 'Groq took too long to respond. Please try again.', retryable: true });
  assert.deepEqual(failureFor(apiError(500, null, 'request failed (500)')),
    { text: 'JoySide AI couldn’t reply just now. Try again.', retryable: true });
  assert.deepEqual(failureFor(apiError(403, 'forbidden', 'Adults only')), { text: 'Adults only', retryable: false });
  assert.equal(failureFor(apiError(422, 'validation_error')).retryable, false);
});

test('only busy conversations and one network failure are retried automatically', () => {
  const busy = apiError(409, 'turn_in_progress', 'busy', 2);
  assert.deepEqual(automaticRetry(busy, { busyAttempts: 0, networkRetried: false }), { kind: 'busy', delay: 2000 });
  assert.equal(automaticRetry(busy, { busyAttempts: BUSY_RETRY_LIMIT, networkRetried: false }), null);
  assert.equal(automaticRetry(apiError(409, 'turn_in_progress', 'busy', 60), { busyAttempts: 0 }).delay, 10_000);
  assert.deepEqual(automaticRetry(new TypeError('Failed to fetch'), { busyAttempts: 0, networkRetried: false }), { kind: 'network', delay: 1500 });
  assert.equal(automaticRetry(new TypeError('Failed to fetch'), { busyAttempts: 0, networkRetried: true }), null);
  assert.equal(automaticRetry(abortError('timeout'), { busyAttempts: 0, networkRetried: false }), null);
  assert.equal(automaticRetry(apiError(502, 'provider_error'), { busyAttempts: 0, networkRetried: false }), null);
});

test('abortable settles on abort even when the request ignores the signal', async () => {
  const controller = new AbortController();
  const never = new Promise(() => {});
  const waiting = abortable(never, controller.signal);
  controller.abort('cancelled');
  await assert.rejects(waiting, error => error.name === 'AbortError' && error.reason === 'cancelled');
  assert.equal(await abortable(Promise.resolve('reply'), new AbortController().signal), 'reply');
});

test('turns interrupted by a reload become retryable failures; voice notes need recording again', () => {
  const text = { id: 'a', from: 'me', text: 'Hi', turnId: 'turn-1234', status: 'sending' };
  assert.deepEqual(restoreTurnStatus(text), { id: 'a', from: 'me', text: 'Hi', turnId: 'turn-1234', status: 'failed',
    failure: { text: INTERRUPTED, retryable: true } });
  assert.deepEqual(restoreTurnStatus({ ...text, voice: true }).failure, { text: VOICE_LOST, retryable: false });
  assert.equal(restoreTurnStatus({ ...text, turnId: undefined }).failure.retryable, false);
  assert.deepEqual(restoreTurnStatus({ ...text, status: 'failed', failure: { text: 'Groq failed', retryable: true } }).failure,
    { text: 'Groq failed', retryable: true });
  assert.deepEqual(restoreTurnStatus({ ...text, status: 'failed', failure: 'bad' }).failure, { text: INTERRUPTED, retryable: false });
  assert.deepEqual(restoreTurnStatus({ ...text, status: 'mystery' }), { id: 'a', from: 'me', text: 'Hi', turnId: 'turn-1234' });
  const reply = { id: 'b', from: 'bot', text: 'Hello', status: 'sending' };
  assert.equal(restoreTurnStatus(reply), reply);
  const storage = { getItem: () => JSON.stringify([{ id: 'c', personaKey: 'aarav', messages: [text] }]) };
  assert.equal(loadChats(storage, 'chats')[0].messages[0].status, 'failed');
});

test('temporary chat history keeps recent delivered turns within a budget', () => {
  const messages = [
    { id: 'welcome', from: 'bot', text: 'Hey! What’s the headline?' },
    { id: '1', from: 'me', text: 'Exams start Monday' },
    { id: 'n', from: 'system', text: 'Just a reminder: AI' },
    { id: '2', from: 'bot', text: 'That’s close. How are you feeling?' },
    { id: '3', from: 'me', text: 'Not sent', status: 'failed' },
    { id: '4', from: 'me', text: 'Pretty nervous' },
  ];
  assert.deepEqual(conversationHistory(messages, '4'), [
    { role: 'assistant', text: 'Hey! What’s the headline?' }, { role: 'user', text: 'Exams start Monday' },
    { role: 'assistant', text: 'That’s close. How are you feeling?' }]);
  assert.equal(conversationHistory(messages).length, 4);
  const long = Array.from({ length: 20 }, (_, index) => ({ id: `${index}`, from: index % 2 ? 'bot' : 'me', text: `${index} `.padEnd(1500, 'x') }));
  const history = conversationHistory(long);
  assert.equal(history.length, 4);
  assert.match(history.at(-1).text, /^19 /);
  assert.equal(conversationHistory(Array.from({ length: 30 }, (_, index) => ({ id: `${index}`, from: 'me', text: 'hi' }))).length, 12);
});

test('replies land beside their message, and fresh replies to older retries move to the end', () => {
  const messages = [{ id: 'a' }, { id: 'b' }, { id: 'c' }];
  const reply = { id: 'r' };
  assert.deepEqual(placeReply(messages, 'c', { id: 'c', sent: true }, [reply]).map(m => m.id), ['a', 'b', 'c', 'r']);
  assert.deepEqual(placeReply(messages, 'a', { id: 'a' }, [reply], { replayed: true }).map(m => m.id), ['a', 'r', 'b', 'c']);
  assert.deepEqual(placeReply(messages, 'a', { id: 'a' }, [reply]).map(m => m.id), ['b', 'c', 'a', 'r']);
  assert.deepEqual(placeReply(messages, 'gone', { id: 'x' }, [reply]).map(m => m.id), ['a', 'b', 'c', 'x', 'r']);
});

test('a chat whose server context was deleted offers to start fresh, and one started fresh elsewhere to retry', () => {
  const deleted = failureFor(apiError(409, 'conversation_deleted'));
  assert.equal(deleted.restart, true);
  assert.equal(deleted.retryable, true);
  assert.match(deleted.text, /context on JoySide AI’s server was deleted\. Start fresh/);
  assert.match(deleted.text, /won’t remember what came before/);
  const outdated = failureFor(apiError(409, 'conversation_outdated'));
  assert.deepEqual([outdated.retryable, outdated.restart], [true, undefined]);
  assert.match(outdated.text, /started fresh in another tab or on another device/);
  assert.equal(automaticRetry(apiError(409, 'conversation_deleted'), { busyAttempts: 0, networkRetried: false }), null,
    'never retried on its own');
});

test('after a reload a deleted chat’s failed message still offers to start fresh, and nothing else gains the offer', () => {
  const failed = { id: 'm', from: 'me', text: 'Hi', turnId: 'turn-1', status: 'failed',
    failure: { text: 'This chat’s context was deleted.', retryable: true, restart: true } };
  assert.deepEqual(restoreTurnStatus(failed).failure, { text: 'This chat’s context was deleted.', retryable: true, restart: true });
  assert.deepEqual(restoreTurnStatus({ ...failed, turnId: undefined }).failure, { text: 'This chat’s context was deleted.', retryable: false });
  assert.deepEqual(restoreTurnStatus({ ...failed, failure: { text: 'x', retryable: true, restart: 'yes' } }).failure, { text: 'x', retryable: true });
});
