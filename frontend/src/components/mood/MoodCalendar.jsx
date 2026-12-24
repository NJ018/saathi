import { localDay } from "../../lib/dates";
import { calendarMonth, monthOf } from "../../lib/mood/insights";
import { moodLabel, moodsFor } from "../../lib/moods";
import MonthCalendar from "../MonthCalendar";
import { faceFor } from "./MoodTimeline";

// A month of days, each coloured by its latest check-in, with the day's count when there's more than one. A
// day without a check-in has no colour. Choosing a day filters the history to it.
export default function MoodCalendar({ checkins, month, today, selectedDay, language, onMonth, onDay }) {
  const key = localDay(month).slice(0, 7);
  const days = calendarMonth(checkins, key);
  const present = new Set(Object.values(days).flatMap(day => day.moods));
  const legend = moodsFor(language).filter(mood => present.has(mood.id));

  return <section className="insights-card mood-calendar" aria-labelledby="mood-calendar-title">
    <header className="insights-card-heading"><h2 id="mood-calendar-title">Mood calendar</h2></header>
    <MonthCalendar month={month} selectedDay={selectedDay} currentDay={today} lastMonth={monthOf(today)}
      dayLabel="Show a day’s check-ins in your history" onMonth={onMonth} onDay={onDay} getDayDetails={day => {
        const entry = days[day];
        if (!entry) return { detail: "no check-ins" };
        const mood = faceFor(entry.mood, language);
        return { detail: entry.count > 1 ? `${moodLabel(entry.mood, language)}, the latest of ${entry.count} check-ins` : moodLabel(entry.mood, language),
          "data-mood": mood.id, "data-count": entry.count > 1 ? entry.count : undefined };
      }}/>
    <p className="mood-calendar-hint">Showing the latest check-in each day. A number shows when a day has more than one.</p>
    {legend.length > 0 && <ul className="mood-calendar-legend" aria-label="Moods this month">
      {legend.map(mood => <li key={mood.id} data-mood={mood.id}><span aria-hidden="true"/>{mood.label}</li>)}
    </ul>}
    {!Object.keys(days).length && <p className="mood-empty-line">No check-ins in this month.</p>}
  </section>;
}
