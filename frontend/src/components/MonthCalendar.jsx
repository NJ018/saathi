import { useLayoutEffect, useRef, useState } from "react";
import { calendarDays, formatLocalDay, localDay, monthStart, parseLocalDay, shiftDay } from "../lib/dates";
import { Icon } from "./Ui";

const weekdays = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const moves = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 };

export default function MonthCalendar({ month, selectedDay, currentDay, dayLabel, onMonth, onDay, getDayDetails,
  firstMonth = "0001-01", lastMonth = "9999-12" }) {
  const dayButtons = useRef(null);
  const pendingFocus = useRef(null);
  const [cursor, setCursor] = useState("");
  const monthKey = localDay(month).slice(0, 7);
  const tabStop = [cursor, selectedDay, currentDay].find(day => day?.startsWith(monthKey)) ?? localDay(month);

  useLayoutEffect(() => {
    if (!pendingFocus.current) return;
    dayButtons.current?.querySelector(`[data-day="${pendingFocus.current}"]`)?.focus();
    pendingFocus.current = null;
  }, [cursor, month]);

  function allowed(day) {
    const key = day.slice(0, 7);
    return key >= firstMonth && key <= lastMonth && Boolean(parseLocalDay(day));
  }

  function moveFocus(event, date) {
    if (!Object.hasOwn(moves, event.key)) return;
    event.preventDefault();
    const destination = shiftDay(date, moves[event.key]);
    const day = localDay(destination);
    if (!allowed(day)) return;
    pendingFocus.current = day;
    setCursor(day);
    if (!day.startsWith(monthKey)) onMonth(monthStart(destination));
  }

  function choose(day, date) {
    setCursor(day);
    if (!day.startsWith(monthKey)) {
      pendingFocus.current = day;
      onMonth(monthStart(date));
    }
    onDay(day === selectedDay ? "" : day);
  }

  return <>
    <div className="calendar-nav">
      <button className="icon-button calendar-prev" aria-label="Previous month" disabled={monthKey === firstMonth}
        onClick={() => onMonth(monthStart(month, -1))}><Icon name="chevron" size={17}/></button>
      <strong aria-live="polite">{month.toLocaleDateString(undefined, { month: "long", year: "numeric" })}</strong>
      <button className="icon-button" aria-label="Next month" disabled={monthKey === lastMonth}
        onClick={() => onMonth(monthStart(month, 1))}><Icon name="chevron" size={17}/></button>
    </div>
    <div className="calendar-grid" aria-hidden="true">{weekdays.map(day => <span key={day}>{day}</span>)}</div>
    <div className="calendar-grid calendar-days" ref={dayButtons} role="group" aria-label={dayLabel}>
      {calendarDays(month).map(date => {
        const day = localDay(date);
        const { detail, ...attributes } = getDayDetails(day);
        return <button key={day} data-day={day} data-outside={!day.startsWith(monthKey) || undefined} {...attributes}
          aria-label={`${formatLocalDay(day)}${detail ? `, ${detail}` : ""}`} aria-pressed={selectedDay === day}
          aria-current={currentDay === day ? "date" : undefined} tabIndex={tabStop === day ? 0 : -1}
          disabled={!allowed(day)} onClick={() => choose(day, date)} onKeyDown={event => moveFocus(event, date)}>{date.getDate()}</button>;
      })}
    </div>
  </>;
}
