import { useState } from "react";
import { formatLocalDay } from "../../lib/dates";
import { addDays, inRange, monthOf, sentences, summarize, weekStart } from "../../lib/mood/insights";
import { MoodFace } from "../Ui";
import { faceFor } from "./MoodTimeline";

export const RANGES = [
  ["week", "This week"],
  ["month", "This month"],
  ["days30", "Last 30 days"],
  ["year", "Past year"],
];

export function rangeFor(range, today) {
  if (range === "week") return { from: weekStart(today), to: today };
  if (range === "month") return { from: `${monthOf(today)}-01`, to: today };
  if (range === "days30") return { from: addDays(today, -29), to: today };
  return { from: addDays(today, -364), to: today };
}

const short = { month: "short", day: "numeric", year: "numeric" };
const plural = (count, one, many = `${one}s`) => `${count} ${count === 1 ? one : many}`;

// How often each mood was chosen in a range, counting check-ins (not days), each share with its count.
// Intensity is described per mood only: how many gave one, and an average from at least three.
export default function MoodDistribution({ checkins, today, language }) {
  const [range, setRange] = useState("month");
  const { from, to } = rangeFor(range, today);
  const summary = summarize(inRange(checkins, from, to));
  const lines = sentences(summary, range, language);

  return <section className="insights-card mood-distribution" aria-labelledby="mood-distribution-title">
    <header className="insights-card-heading"><h2 id="mood-distribution-title">How often each mood came up</h2>
      <label className="mood-range-select">Range<select value={range} onChange={event => setRange(event.target.value)}>
        {RANGES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
      </select></label>
    </header>
    <p className="mood-range-line"><time dateTime={from}>{formatLocalDay(from, short)}</time> to <time dateTime={to}>{formatLocalDay(to, short)}</time>
      {summary.checkins > 0 && ` · ${plural(summary.checkins, "check-in")} on ${plural(summary.days, "day")}`}</p>
    {!summary.checkins ? <p className="mood-empty-line">No check-ins in this range yet.</p> : <>
      <ul className="mood-bars">
        {summary.moods.map(row => {
          const mood = faceFor(row.mood, language);
          return <li key={row.mood} data-mood={mood.id} style={{ "--share": `${row.percent}%` }}>
            <MoodFace mood={mood}/>
            <span className="mood-bar-text"><strong>{mood.label}</strong>
              <span>{row.count} of {summary.checkins} · {row.percent}%</span>
              <small>{row.withIntensity ? `Intensity given ${row.withIntensity} ${row.withIntensity === 1 ? "time" : "times"}` : "Intensity not given"}
                {row.withIntensity > 0 && row.notGiven > 0 ? `, not given ${row.notGiven}` : ""}</small></span>
            <span className="mood-bar" aria-hidden="true"><i/></span>
          </li>;
        })}
      </ul>
      <p className="mood-count-note">Counts are check-ins, so a day with three check-ins counts three times.</p>
    </>}
    <ul className="mood-sentences" lang={language === "hindi" ? "hi" : language === "hinglish" ? "hi-Latn" : undefined}>
      {lines.map(line => <li key={line}>{line}</li>)}
    </ul>
  </section>;
}
