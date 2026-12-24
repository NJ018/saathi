import { formatLocalDay, localDay, monthStart, parseLocalDay } from "../../lib/dates";
import MonthCalendar from "../MonthCalendar";
import { Icon } from "../Ui";

export default function DiaryCalendar({ month, selectedDay, today, entries, onMonth, onDay }) {
  const counts = new Map();
  for (const entry of entries) counts.set(entry.day, (counts.get(entry.day) ?? 0) + 1);
  // Days in the month on screen with at least one entry, counted from the entries themselves.
  const shown = localDay(month);
  const written = [...counts.keys()].filter(day => day.startsWith(shown.slice(0, 8))).length;
  const monthName = formatLocalDay(shown, { month: "long" });
  return <section className="diary-calendar diary-paper" aria-labelledby="diary-calendar-title">
    <header className="diary-aside-heading"><Icon name="calendar" size={17}/><h2 id="diary-calendar-title">Calendar</h2></header>
    <MonthCalendar month={month} selectedDay={selectedDay} currentDay={today} dayLabel="Choose an entry date" onMonth={onMonth} onDay={onDay}
      getDayDetails={day => {
        const count = counts.get(day);
        return count ? { detail: `${count} ${count === 1 ? "entry" : "entries"}`, "data-entries": true } : {};
      }}/>
    <div className="diary-calendar-footer"><span><i aria-hidden="true"/>{written ? `${written} ${written === 1 ? "day" : "days"} with entries in ${monthName}` : "Days with entries"}</span>
      <button className="text-button" onClick={() => { onMonth(monthStart(parseLocalDay(today))); onDay(today); }}>Today</button></div>
  </section>;
}
