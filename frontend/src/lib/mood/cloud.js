// The cloud mood history as the browser sees it: check-ins from the server in the same shape as device
// ones, one list of both with each check-in counted once, and what can be sent. Only the fields a check-in
// is known to have are sent; anything else a device record holds stays on the device.
import { isMood, isQuickMood } from "../moods.js";
import { isQuickSource, noteLength } from "./store.js";
import { dayFitsTime } from "./time.js";

export const CLIENT_ID = /^[\x21-\x7e]{1,64}$/;

// A check-in from the server. Lists carry no note: `note` is null until the check-in is opened.
export function cloudCheckin(item) {
  return {
    id: item.id, clientId: item.client_id, mood: item.mood, intensity: item.intensity ?? null,
    note: typeof item.note === "string" ? item.note : null, hasNote: Boolean(item.has_note), day: item.day,
    recordedAt: item.recorded_at ?? null, timeZone: item.time_zone ?? null, source: item.source, version: item.version,
    createdAt: Date.parse(item.created_at), updatedAt: Date.parse(item.updated_at), location: "cloud",
  };
}

// One list, one record per check-in. A device copy that hasn't changed since it was saved to the cloud is
// shown as the cloud check-in. One changed here since then is shown once, as the device version, marked so
// its newer details can be saved to the cloud; it is never counted twice.
export function mergeCheckins(device, cloud) {
  const byClient = new Map(cloud.map(item => [item.clientId, item]));
  const hidden = new Set();
  const kept = new Set();
  const local = [];
  for (const record of device) {
    const twin = byClient.get(record.id);
    if (!twin || record.uploadedAt === null) { local.push(record); continue; }
    hidden.add(twin.id);
    if (record.updatedAt > record.uploadedAt) local.push({ ...record, cloudTwin: twin });
    else kept.add(twin.id);
  }
  return [...local, ...cloud.filter(item => !hidden.has(item.id) || kept.has(item.id))
    .map(item => kept.has(item.id) ? { ...item, copyKept: true } : item)];
}

// Days in a merged list with two Home check-ins: one kept only on this device and a different one in the
// cloud. The cloud allows one a day and so does each device, so there are never more than these two. The
// user chooses which to keep; until then both are shown and counted.
export function homeTwins(checkins) {
  const byDay = new Map();
  for (const item of checkins) {
    if (!isQuickSource(item.source)) continue;
    const pair = byDay.get(item.day) ?? {};
    pair[item.location === "cloud" ? "theirs" : "mine"] = item;
    byDay.set(item.day, pair);
  }
  return [...byDay.entries()].filter(([, pair]) => pair.mine && pair.theirs).map(([day, pair]) => ({ day, ...pair }));
}

// Why a device check-in can't be saved to the cloud as it is, or "". Nothing is ever changed to fit.
export function cloudProblem(checkin, limits) {
  if (!CLIENT_ID.test(checkin.id)) return "its ID can’t be used in the cloud";
  if (!isMood(checkin.mood)) return "its mood is one this version doesn’t know";
  if (isQuickSource(checkin.source) && !isQuickMood(checkin.mood)) return "it isn’t one of Home’s five moods";
  if (!["home", "mood-insights", "legacy-home"].includes(checkin.source)) return "this version can’t tell where it was made";
  if (noteLength(checkin.note) > limits.note_chars) return `its note is longer than ${limits.note_chars.toLocaleString()} characters`;
  if (checkin.recordedAt === null && checkin.source !== "legacy-home") return "it has no time";
  if (!dayFitsTime(checkin.day, checkin.recordedAt, checkin.timeZone)) return "its date doesn’t match its time";
  return "";
}

export function toCloud(checkin) {
  return { client_id: checkin.id, mood: checkin.mood, intensity: checkin.intensity ?? null, note: checkin.note ?? "",
    day: checkin.day, recorded_at: checkin.recordedAt, time_zone: checkin.timeZone, source: checkin.source,
    ...(Number.isFinite(checkin.createdAt) ? { created_ms: checkin.createdAt } : {}) };
}

// Import requests stay within the batch size and well under the server's request-size limit.
export function importBatches(checkins, size, maxBytes = 768 * 1024) {
  const batches = [];
  let current = [];
  let bytes = 0;
  for (const checkin of checkins) {
    const length = new TextEncoder().encode(JSON.stringify(toCloud(checkin))).length;
    if (current.length && (current.length >= size || bytes + length > maxBytes)) {
      batches.push(current);
      current = [];
      bytes = 0;
    }
    current.push(checkin);
    bytes += length;
  }
  if (current.length) batches.push(current);
  return batches;
}

// A cloud check-in kept on this device too, marked as saved so the two show as one until either changes.
// `note` is the full note, fetched first, since lists carry none.
export function deviceCopy(checkin, note, now = Date.now()) {
  return { id: checkin.clientId, mood: checkin.mood, intensity: checkin.intensity, note, day: checkin.day,
    recordedAt: checkin.recordedAt, timeZone: checkin.timeZone, source: checkin.source, createdAt: checkin.createdAt,
    updatedAt: checkin.updatedAt, version: 1, uploadedAt: Math.max(now, checkin.updatedAt) };
}
