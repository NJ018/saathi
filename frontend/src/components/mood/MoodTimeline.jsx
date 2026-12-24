import { useState } from "react";
import { formatLocalDay } from "../../lib/dates";
import { addDays, addMonths, dayColumns, monthBounds, monthOf, weekStart } from "../../lib/mood/insights";
import { recordedTime } from "../../lib/mood/time";
import { intensityLabel, moodFor, moodLabel } from "../../lib/moods";
import { Icon, MoodFace } from "../Ui";

const SHOWN = 3;
const unknownFace = { id: "unknown", tone: "", eyes: "M8 10.5h.01m8 0h.01", mouth: "M10 15h4" };
export const faceFor = (id, language) => moodFor(id, language) ?? { ...unknownFace, label: moodLabel(id, language) };

function Dots({ value }) {
  if (value === null || value === undefined) return <small className="mood-dots-none">Not given</small>;
  return <span className="mood-dots" aria-hidden="true">{Array.from({ length: 5 }, (_, index) => <i key={index} data-on={index < value || undefined}/>)}</span>;
}

// One line per check-in of a chosen day, each opening the check-in.
export function DayList({ day, checkins, language, onOpen }) {
  return <div className="mood-day-list">
    <h3>{formatLocalDay(day)}</h3>
    {!checkins.length ? <p>No check-ins this day.</p> : <ol>{checkins.map(item => {
      const mood = faceFor(item.mood, language);
      return <li key={item.id}><button type="button" onClick={() => onOpen(item)} data-mood={mood.id}>
        <MoodFace mood={mood}/><span><strong>{mood.label}</strong>
          <small>{[recordedTime(item) ?? "Time not recorded", intensityLabel(item.intensity, language), item.note || item.hasNote ? "Note" : ""].filter(Boolean).join(" · ")}</small></span>
        <Icon name="arrow" size={15}/></button></li>;
    })}</ol>}
  </div>;
}

// Seven days, or a whole month as a strip. Each day shows up to three faces, oldest first, then "+N", with
// every check-in's intensity. There are no lines between days, and nothing is drawn for a day without one.
export default function MoodTimeline({ checkins, today, language, onOpen, onRange }) {
  const [view, setView] = useState("week");
  const [start, setStart] = useState(() => weekStart(today));
  const [month, setMonth] = useState(() => monthOf(today));
  const [chosen, setChosen] = useState(null);
  const thisWeek = weekStart(today);
  const range = view === "week" ? { from: start, to: addDays(start, 6) } : monthBounds(month);
  const columns = dayColumns(checkins, range.from, range.to);
  const selected = columns.find(column => column.day === chosen)
    ?? (view === "week" ? columns.findLast(column => column.checkins.length && column.day <= today) : null);
  const empty = !columns.some(column => column.checkins.length);

  function move(direction) {
    setChosen(null);
    if (view === "week") { const next = addDays(start, direction * 7); setStart(next); onRange?.(next); }
    else { const next = addMonths(month, direction); setMonth(next); onRange?.(`${next}-01`); }
  }

  const title = view === "week"
    ? `${formatLocalDay(range.from, { month: "short", day: "numeric" })} – ${formatLocalDay(range.to, { month: "short", day: "numeric", year: "numeric" })}`
    : formatLocalDay(range.from, { month: "long", year: "numeric" });

  return <section className="insights-card mood-timeline" aria-labelledby="mood-timeline-title" data-view={view}>
    <header className="insights-card-heading"><h2 id="mood-timeline-title">Your check-ins</h2>
      <div className="mood-segmented" role="group" aria-label="Timeline view">
        {[["week", "Week"], ["month", "Month"]].map(([value, label]) => <button key={value} type="button" aria-pressed={view === value}
          onClick={() => { setView(value); setChosen(null); }}>{label}</button>)}
      </div>
    </header>
    <div className="mood-range-nav">
      <button type="button" className="icon-button calendar-prev" aria-label={view === "week" ? "Previous week" : "Previous month"} onClick={() => move(-1)}>
        <Icon name="chevron" size={17}/></button>
      <strong aria-live="polite">{title}</strong>
      <button type="button" className="icon-button" aria-label={view === "week" ? "Next week" : "Next month"}
        disabled={view === "week" ? start >= thisWeek : month >= monthOf(today)} onClick={() => move(1)}><Icon name="chevron" size={17}/></button>
    </div>
    <p className="mood-timeline-hint">{view === "week" ? "Each day shows its check-ins, oldest first. Choose a day to see them all."
      : "Each day shows its latest check-in. Choose a day to see them all."}</p>
    <ol className="mood-columns" aria-label={view === "week" ? "Days this week" : "Days this month"}>
      {columns.map(({ day, checkins: list, latest }) => {
        const future = day > today;
        const faces = view === "week" ? list.slice(0, SHOWN) : latest ? [latest] : [];
        const extra = list.length - faces.length;
        const names = list.map(item => moodLabel(item.mood, language));
        const label = `${formatLocalDay(day)}: ${list.length ? `${list.length} ${list.length === 1 ? "check-in" : "check-ins"}, ${names.join(", then ")}` : "no check-ins"}`;
        return <li key={day} data-today={day === today || undefined}>
          <button type="button" aria-label={label} aria-pressed={selected?.day === day} disabled={future}
            data-mood={latest ? faceFor(latest.mood, language).id : undefined} onClick={() => setChosen(day === chosen ? null : day)}>
            <span className="mood-column-day" aria-hidden="true">{view === "week" ? formatLocalDay(day, { weekday: "short" }) : ""}<b>{Number(day.slice(8))}</b></span>
            <span className="mood-column-faces" aria-hidden="true">
              {faces.map(item => <span key={item.id} className="mood-column-entry"><MoodFace mood={faceFor(item.mood, language)} size={view === "week" ? 26 : 18}/>
                {view === "week" && <Dots value={item.intensity}/>}</span>)}
              {extra > 0 && <span className="mood-column-more">+{extra}</span>}
            </span>
          </button>
        </li>;
      })}
    </ol>
    {empty && <p className="mood-empty-line">{view === "week" ? "No check-ins this week." : "No check-ins this month."}</p>}
    {selected && <DayList day={selected.day} checkins={selected.checkins} language={language} onOpen={onOpen}/>}
  </section>;
}
