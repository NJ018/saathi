import { useLayoutEffect, useRef, useState } from "react";
import { calendarDays, diaryDateLabel, diaryMonth, parseDiaryDay, shiftDiaryDate } from "../../lib/diary";
import { localDay } from "../../lib/home";
import { Icon } from "../Ui";

const weekdays = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const moves = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 };

export default function DiaryCalendar({ month, selectedDay, today, entries, onMonth, onDay }) {
  const dayButtons = useRef(null);
  const pendingFocus = useRef(null);
  const [cursor, setCursor] = useState("");
  const days = calendarDays(month);
  const counts = new Map();
  for (const entry of entries) counts.set(entry.day, (counts.get(entry.day) ?? 0) + 1);
  const monthKey = localDay(month).slice(0, 7);
  const tabStop = [cursor, selectedDay, today].find(day => day?.startsWith(monthKey)) ?? localDay(month);

  useLayoutEffect(() => {
    if (!pendingFocus.current) return;
    dayButtons.current?.querySelector(`[data-day="${pendingFocus.current}"]`)?.focus();
    pendingFocus.current = null;
  }, [cursor, month]);

  function moveFocus(event, date) {
    if (!Object.hasOwn(moves, event.key)) return;
    event.preventDefault();
    const destination = shiftDiaryDate(date, moves[event.key]);
    const day = localDay(destination);
    if (!parseDiaryDay(day)) return;
    pendingFocus.current = day;
    setCursor(day);
    if (!day.startsWith(monthKey)) onMonth(diaryMonth(destination));
  }

  function choose(day, date) {
    setCursor(day);
    if (!day.startsWith(monthKey)) {
      pendingFocus.current = day;
      onMonth(diaryMonth(date));
    }
    onDay(day === selectedDay ? "" : day);
  }

  return <section className="diary-calendar diary-paper" aria-labelledby="diary-calendar-title">
    <header className="diary-aside-heading"><Icon name="calendar" size={20}/><h2 id="diary-calendar-title">Calendar</h2></header>
    <div className="diary-calendar-nav">
      <button className="icon-button diary-prev-month" aria-label="Previous month" disabled={monthKey === "0001-01"}
        onClick={() => onMonth(diaryMonth(month, -1))}><Icon name="chevron" size={17}/></button>
      <strong aria-live="polite">{month.toLocaleDateString(undefined, { month: "long", year: "numeric" })}</strong>
      <button className="icon-button" aria-label="Next month" disabled={monthKey === "9999-12"}
        onClick={() => onMonth(diaryMonth(month, 1))}><Icon name="chevron" size={17}/></button>
    </div>
    <div className="diary-calendar-grid" aria-hidden="true">{weekdays.map(day => <span key={day}>{day}</span>)}</div>
    <div className="diary-calendar-grid diary-calendar-days" ref={dayButtons} role="group" aria-label="Choose an entry date">
      {days.map(date => {
        const day = localDay(date);
        const count = counts.get(day);
        return <button key={day} data-day={day} data-outside={!day.startsWith(monthKey) || undefined} data-entries={Boolean(count) || undefined}
          aria-label={`${diaryDateLabel(day)}${count ? `, ${count} ${count === 1 ? "entry" : "entries"}` : ""}`}
          aria-pressed={selectedDay === day} aria-current={today === day ? "date" : undefined} tabIndex={tabStop === day ? 0 : -1}
          disabled={!parseDiaryDay(day)} onClick={() => choose(day, date)} onKeyDown={event => moveFocus(event, date)}>{date.getDate()}</button>;
      })}
    </div>
    <div className="diary-calendar-footer"><span><i aria-hidden="true"/>Days with entries</span>
      <button className="text-button" onClick={() => { onMonth(diaryMonth(parseDiaryDay(today))); onDay(today); setCursor(today); }}>Today</button></div>
  </section>;
}
