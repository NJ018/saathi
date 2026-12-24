// When a check-in happened, kept as three separate facts (docs/MOOD_INSIGHTS.md#dates-and-time-zones):
// `recordedAt`, a UTC instant from the device clock; `timeZone`, the IANA zone the device was in; and `day`,
// the local calendar date at that moment. `day` is fixed when the check-in is made and never worked out again,
// so travelling doesn't move a check-in to another day. A legacy check-in has a day and nothing else.
import { localDay, parseLocalDay } from "../dates.js";

export function isTimeZone(zone) {
  if (typeof zone !== "string" || !zone || zone.length > 64) return false;
  try { new Intl.DateTimeFormat("en-US", { timeZone: zone }); return true; } catch { return false; }
}

export function deviceTimeZone() {
  try {
    const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
    return isTimeZone(zone) ? zone : null;
  } catch { return null; }
}

// The calendar date of `date` in `zone`, as YYYY-MM-DD.
export function dayInZone(date, zone) {
  const parts = new Intl.DateTimeFormat("en-US", { timeZone: zone, year: "numeric", month: "2-digit", day: "2-digit" })
    .formatToParts(date);
  const part = type => parts.find(item => item.type === type)?.value;
  return `${part("year").padStart(4, "0")}-${part("month")}-${part("day")}`;
}

// The three facts for a check-in made at `now`. Without a usable zone, the device's own calendar gives the day.
export function stampFor(now = new Date(), zone = deviceTimeZone()) {
  const timeZone = isTimeZone(zone) ? zone : null;
  return { recordedAt: now.toISOString(), timeZone, day: timeZone ? dayInZone(now, timeZone) : localDay(now) };
}

// A device clock this far off can't be trusted to date a check-in.
export const clockLooksWrong = now => !Number.isFinite(now.getTime()) || now.getUTCFullYear() < 2020 || now.getUTCFullYear() > 2100;

// Whether `day` can be the local date of `recordedAt`: in its zone when known, or else somewhere on Earth
// (UTC−12 to UTC+14). The server applies the same rule to cloud check-ins.
export function dayFitsTime(day, recordedAt, timeZone) {
  if (!parseLocalDay(day)) return false;
  if (recordedAt === null) return true;
  const instant = new Date(recordedAt);
  if (!Number.isFinite(instant.getTime())) return false;
  if (timeZone && isTimeZone(timeZone)) return dayInZone(instant, timeZone) === day;
  const earliest = new Date(instant.getTime() - 12 * 3_600_000).toISOString().slice(0, 10);
  const latest = new Date(instant.getTime() + 14 * 3_600_000).toISOString().slice(0, 10);
  return day >= earliest && day <= latest;
}

// The time a check-in was made, in the zone it was made in, with that zone's short name when it isn't the
// device's zone now. `null` when the time isn't known.
export function recordedTime(checkin, { deviceZone = deviceTimeZone(), locale } = {}) {
  if (!checkin.recordedAt) return null;
  const instant = new Date(checkin.recordedAt);
  const zone = isTimeZone(checkin.timeZone) ? checkin.timeZone : deviceZone ?? undefined;
  const showZone = Boolean(zone && deviceZone && zone !== deviceZone);
  return instant.toLocaleTimeString(locale, { hour: "numeric", minute: "2-digit", timeZone: zone,
    ...(showZone ? { timeZoneName: "short" } : {}) });
}
