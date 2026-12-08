import { formatLocalDay } from "../../lib/dates";
import { insightMoodById, insightMoods, intensityLabels } from "../../lib/moodPreview";
import MonthCalendar from "../MonthCalendar";
import { MoodFace } from "../Ui";

const shortDay = { weekday: "short", month: "short", day: "numeric" };

export function MoodMonth({ month, rows, firstMonth, lastMonth, selectedDay, onMonth, onDay }) {
  const entries = new Map(rows.map(row => [row.day, row]));
  return <section className="insights-card insights-month" aria-labelledby="insights-month-heading">
    <header className="insights-card-heading"><h2 id="insights-month-heading">Mood calendar</h2><span className="insights-sample">Sample month</span></header>
    <MonthCalendar month={month} selectedDay={selectedDay} firstMonth={firstMonth} lastMonth={lastMonth}
      dayLabel="Filter mood history by day" onMonth={onMonth} onDay={onDay} getDayDetails={day => {
        const entry = entries.get(day);
        return entry ? { detail: `${insightMoodById[entry.mood].label}, sample check-in`, "data-mood": entry.mood } : { detail: "no sample check-in" };
      }}/>
    <ul className="mood-calendar-legend" aria-label="Mood colours">
      {insightMoods.map(mood => <li key={mood.id} data-mood={mood.id}><span aria-hidden="true"/>{mood.label}</li>)}
    </ul>
    <p className="mood-calendar-hint">Choose a day to filter the sample history.</p>
  </section>;
}

export function MoodHistory({ entries, filters, onFilters, limit, onMore }) {
  const invalidRange = filters.from && filters.to && filters.from > filters.to;
  const filtered = invalidRange ? [] : entries.filter(({ day }) => (!filters.from || day >= filters.from) && (!filters.to || day <= filters.to));

  return <section className="insights-card insights-history" aria-labelledby="insights-history-heading">
    <header className="insights-card-heading"><h2 id="insights-history-heading">Mood history</h2><span className="insights-sample">Sample entries</span></header>
    <div className="mood-history-filters" role="group" aria-label="Filter sample history by date">
      <label>From<input type="date" value={filters.from} onChange={event => onFilters({ ...filters, from: event.target.value })}/></label>
      <label>To<input type="date" value={filters.to} onChange={event => onFilters({ ...filters, to: event.target.value })}/></label>
      {(filters.from || filters.to) && <button className="text-button" onClick={() => onFilters({ from: "", to: "" })}>Clear dates</button>}
    </div>
    {invalidRange ? <p className="mood-history-status" role="status">Choose an end date on or after the start date.</p>
      : !filtered.length ? <p className="mood-history-status" role="status">No sample check-ins in this date range.</p> : <>
        <ul className="mood-history-list">{filtered.slice(0, limit).map(entry => {
          const mood = insightMoodById[entry.mood];
          return <li key={entry.day} data-mood={mood.id}>
            <MoodFace mood={mood}/><div><strong>{mood.label}</strong><p>{entry.note}</p></div>
            <span><time dateTime={entry.day}>{formatLocalDay(entry.day, shortDay)}</time><small>{intensityLabels[entry.intensity - 1]}</small></span>
          </li>;
        })}</ul>
        {filtered.length > limit && <button className="text-button mood-more-history" onClick={onMore}>Show more sample entries</button>}
      </>}
  </section>;
}
