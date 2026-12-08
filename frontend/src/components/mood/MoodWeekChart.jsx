import { useState } from "react";
import { formatLocalDay } from "../../lib/dates";
import { insightMoodById, intensityLabels } from "../../lib/moodPreview";
import { Icon, MoodFace } from "../Ui";

const weekday = { weekday: "short" };
const shortDay = { month: "short", day: "numeric" };

export default function MoodWeekChart({ days, onWeek, hasPrevious, hasNext }) {
  const [selectedDay, setSelectedDay] = useState("");
  const selected = days.find(item => item.day === selectedDay) ?? days.findLast(item => item.entry) ?? days[0];
  const mood = insightMoodById[selected.entry?.mood];

  return <section className="insights-card insights-week" aria-labelledby="insights-week-heading">
    <header className="insights-card-heading"><h2 id="insights-week-heading">Weekly mood chart</h2><span className="insights-sample">Sample week</span></header>
    <div className="mood-week-navigation">
      <p>Bar height shows how strongly the feeling was reported.</p>
      <div className="mood-week-controls">
        <button className="icon-button calendar-prev" aria-label="Previous week" disabled={!hasPrevious} onClick={() => onWeek(-1)}><Icon name="chevron" size={17}/></button>
        <span aria-live="polite">{formatLocalDay(days[0].day, shortDay)} – {formatLocalDay(days.at(-1).day, shortDay)}</span>
        <button className="icon-button" aria-label="Next week" disabled={!hasNext} onClick={() => onWeek(1)}><Icon name="chevron" size={17}/></button>
      </div>
    </div>
    <div className="mood-week-chart">
      <ol className="mood-week-scale" aria-hidden="true"><li>5</li><li>4</li><li>3</li><li>2</li><li>1</li><li>0</li></ol>
      <div className="mood-week-days" role="group" aria-label="Daily sample moods and intensity">
        {days.map(({ day, entry }) => {
          const dailyMood = insightMoodById[entry?.mood];
          return <button key={day} className="mood-day-bar" data-day={day} data-mood={dailyMood?.id} aria-pressed={selected.day === day}
            aria-label={`${formatLocalDay(day)}, ${entry ? `${dailyMood.label}, intensity ${entry.intensity} of 5` : "no sample check-in"}`}
            onClick={() => setSelectedDay(day)}>
            <span className="mood-bar-track" aria-hidden="true">
              {entry ? <span className="mood-bar-fill" style={{ "--bar-height": `${entry.intensity * 20}%` }}><MoodFace mood={dailyMood}/></span>
                : <span className="mood-bar-gap"/>}
            </span>
            <span className="mood-bar-day" aria-hidden="true">{formatLocalDay(day, weekday)}</span>
          </button>;
        })}
      </div>
    </div>
    <div className="mood-week-detail" aria-live="polite" data-mood={mood?.id}>
      {mood ? <><MoodFace mood={mood}/><div><strong>{formatLocalDay(selected.day, shortDay)} · {mood.label} · {intensityLabels[selected.entry.intensity - 1]}</strong>
        <p>{selected.entry.note}</p></div></> : <p>{formatLocalDay(selected.day, shortDay)} · No sample check-in</p>}
    </div>
  </section>;
}
