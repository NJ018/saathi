export function localDay(date) {
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${String(date.getFullYear()).padStart(4, "0")}-${month}-${day}`;
}

export function parseLocalDay(day) {
  if (typeof day !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(day) || day.startsWith("0000")) return null;
  const date = new Date(`${day}T12:00:00`);
  return Number.isFinite(date.getTime()) && localDay(date) === day ? date : null;
}

export function formatLocalDay(day, options = { weekday: "long", month: "long", day: "numeric", year: "numeric" }) {
  return parseLocalDay(day)?.toLocaleDateString(undefined, options) ?? "";
}

export function shiftDay(date, days) {
  const next = new Date(date);
  next.setDate(next.getDate() + days);
  return next;
}

export function monthStart(date, offset = 0) {
  const first = new Date(date);
  first.setDate(1);
  first.setMonth(first.getMonth() + offset);
  return first;
}

export function calendarDays(month) {
  const first = monthStart(month);
  const offset = (first.getDay() + 6) % 7;
  const lastDay = shiftDay(monthStart(month, 1), -1).getDate();
  const cells = Math.ceil((offset + lastDay) / 7) * 7;
  return Array.from({ length: cells }, (_, index) => shiftDay(first, index - offset));
}
