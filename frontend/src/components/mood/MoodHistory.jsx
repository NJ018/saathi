import { useId } from "react";
import { formatLocalDay } from "../../lib/dates";
import { newestFirst } from "../../lib/mood/insights";
import { recordedTime } from "../../lib/mood/time";
import { intensityLabel, moodsFor } from "../../lib/moods";
import { Icon, MoodFace } from "../Ui";
import { faceFor } from "./MoodTimeline";

export const HISTORY_PAGE = 10;
export const noFilters = { mood: "", from: "", to: "", where: "" };

const whereLabel = item => item.location === "cloud" ? item.copyKept ? "Cloud and this device" : "Cloud"
  : item.cloudTwin ? "This device, changed since it was saved to the cloud" : "This device";

export function applyFilters(checkins, filters) {
  return checkins.filter(item => (!filters.mood || item.mood === filters.mood)
    && (!filters.from || item.day >= filters.from) && (!filters.to || item.day <= filters.to)
    && (!filters.where || (filters.where === "cloud" ? item.location === "cloud" : item.location === "device")));
}

// Every check-in, newest first, with filters. Notes aren't shown here, only whether there is one.
export default function MoodHistory({ checkins, filters, limit, showWhere, language, onFilters, onMore, onOpen }) {
  const id = useId();
  const invalid = filters.from && filters.to && filters.from > filters.to;
  const shown = invalid ? [] : applyFilters(checkins, filters).sort(newestFirst);
  const filtered = Object.values(filters).some(Boolean);

  return <section className="insights-card mood-history" aria-labelledby={`${id}-title`}>
    <header className="insights-card-heading"><h2 id={`${id}-title`}>Mood history</h2>
      {filtered && <button type="button" className="text-button" onClick={() => onFilters(noFilters)}>Clear filters</button>}</header>
    <div className="mood-history-filters" role="group" aria-label="Filter mood history">
      <label>Mood<select value={filters.mood} onChange={event => onFilters({ ...filters, mood: event.target.value })}>
        <option value="">All moods</option>
        {moodsFor(language).map(mood => <option key={mood.id} value={mood.id}>{mood.label}</option>)}
      </select></label>
      <label>From<input type="date" value={filters.from} onChange={event => onFilters({ ...filters, from: event.target.value })}/></label>
      <label>To<input type="date" value={filters.to} onChange={event => onFilters({ ...filters, to: event.target.value })}/></label>
      {showWhere && <label>Kept<select value={filters.where} onChange={event => onFilters({ ...filters, where: event.target.value })}>
        <option value="">Everywhere</option><option value="device">This device</option><option value="cloud">Cloud</option>
      </select></label>}
    </div>
    {invalid ? <p className="mood-empty-line" role="status">Choose an end date on or after the start date.</p>
      : !shown.length ? <p className="mood-empty-line" role="status">{filtered ? "No check-ins match these filters." : "No check-ins yet."}</p> : <>
        <p className="sr-only" role="status">{shown.length} {shown.length === 1 ? "check-in" : "check-ins"}</p>
        <ul className="mood-history-list">{shown.slice(0, limit).map(item => {
          const mood = faceFor(item.mood, language);
          return <li key={`${item.location}:${item.id}`} data-mood={mood.id}>
            <button type="button" onClick={() => onOpen(item)}>
              <MoodFace mood={mood}/>
              <span className="mood-history-main"><strong>{mood.label}</strong>
                <small>{intensityLabel(item.intensity, language)}{item.note || item.hasNote ? " · Note" : ""}{showWhere ? ` · ${whereLabel(item)}` : ""}</small></span>
              <span className="mood-history-when"><time dateTime={item.day}>{formatLocalDay(item.day, { weekday: "short", month: "short", day: "numeric", year: "numeric" })}</time>
                <small>{recordedTime(item) ?? "Time not recorded"}</small></span>
              <Icon name="arrow" size={15}/>
            </button>
          </li>;
        })}</ul>
        {shown.length > limit && <button type="button" className="text-button mood-more-history" onClick={onMore}>
          Show more ({shown.length - limit} more)</button>}
      </>}
  </section>;
}
