import { useId, useState } from "react";
import { localDay, parseLocalDay, shiftDay } from "../../lib/dates";
import { firstSampleMonth, firstSampleWeek, insightMoodById, insightMoods, intensityLabels, lastSampleMonth, lastSampleWeek,
  moodActivities, reflectionPrompts, sampleMoodEntries, weekDays } from "../../lib/moodPreview";
import CompanionChatPicker from "../CompanionChatPicker";
import MoodPicker from "../MoodPicker";
import ScreenLink from "../ScreenLink";
import { Icon, MoodFace } from "../Ui";
import { MoodHistory, MoodMonth } from "./MoodSampleHistory";
import MoodWeekChart from "./MoodWeekChart";

const emptyRange = { from: "", to: "" };
const historyPage = 4;
const newestFirst = [...sampleMoodEntries].reverse();

function MoodCheckIn({ mood, onMood }) {
  const id = useId();
  const [intensity, setIntensity] = useState(null);
  const [note, setNote] = useState("");
  const [previewed, setPreviewed] = useState(false);

  function clear() {
    onMood("");
    setIntensity(null);
    setNote("");
    setPreviewed(false);
  }

  return <section className="insights-card insights-check-in" aria-labelledby="insights-check-in-title">
    <div className="mood-check-heading"><span><Icon name="sun" size={23}/></span><div>
      <h2 id="insights-check-in-title">How are you feeling today?</h2>
      <p id={`${id}-privacy`}>Try a check-in. Your choices and note reset when you leave this screen.</p>
    </div></div>
    <form autoComplete="off" onSubmit={event => { event.preventDefault(); if (mood) setPreviewed(true); }}>
      <MoodPicker options={insightMoods} value={mood} onChange={value => { onMood(value); setPreviewed(false); }}
        legend="Choose a mood" className="insights-picker" describedBy={`${id}-privacy`}/>
      <details className="mood-check-details">
        <summary>Add intensity or a note <small>Optional</small><Icon name="chevron" size={16}/></summary>
        <fieldset className="mood-intensity">
          <legend>How strong is the feeling?</legend>
          <div>{intensityLabels.map((label, index) => <label key={label}>
            <input type="radio" className="sr-only" name={`${id}-intensity`} value={index + 1} checked={intensity === index + 1}
              aria-label={`${index + 1} of ${intensityLabels.length}, ${label}`}
              onChange={() => { setIntensity(index + 1); setPreviewed(false); }}/>
            <span>{index + 1}</span>
          </label>)}
          {intensity && <button type="button" className="text-button" onClick={() => { setIntensity(null); setPreviewed(false); }}>Clear intensity</button>}</div>
          <p>{intensity ? intensityLabels[intensity - 1] : "1 is very mild. 5 is very strong."}</p>
        </fieldset>
        <label className="mood-check-note">A little about why<textarea rows={2} maxLength={600} value={note} placeholder="What was happening around you?"
          onChange={event => { setNote(event.target.value); setPreviewed(false); }}/></label>
      </details>
      <div className="mood-check-actions">
        <button type="submit" className="button primary" disabled={!mood}>Preview check-in</button>
        {(mood || note || intensity) && <button type="button" className="text-button" onClick={clear}>Clear check-in</button>}
        <p role="status">{previewed && `Check-in previewed · ${insightMoodById[mood].label}${intensity ? ` · ${intensityLabels[intensity - 1]}` : ""}.`}</p>
      </div>
    </form>
  </section>;
}

function SuggestedActivity({ mood, navigate, onDiscuss }) {
  const activity = moodActivities[mood] ?? moodActivities.calm;
  return <section className="insights-card insights-suggestion" aria-labelledby="insights-suggestion-title" data-mood={mood || "calm"}>
    <div className="mood-illustration" aria-hidden="true">
      <Icon name="sun" size={19}/><MoodFace mood={insightMoodById.calm}/><MoodFace mood={insightMoodById.happy}/><Icon name="star" size={14}/>
    </div>
    <header className="insights-card-heading"><h2 id="insights-suggestion-title">Something to try</h2></header>
    <div className="mood-suggestion-copy" aria-live="polite">
      <h3>{activity.title}</h3><p>{activity.text}</p>
      <ScreenLink to={activity.to} navigate={navigate} className="mood-action-link"><Icon name={activity.icon} size={17}/>{activity.action}<Icon name="arrow" size={15}/></ScreenLink>
    </div>
    <button className="mood-discuss" onClick={onDiscuss}><Icon name="chat" size={18}/>Talk with a companion<Icon name="arrow" size={15}/></button>
  </section>;
}

function ReflectionCards({ navigate }) {
  return <section className="insights-reflections" aria-labelledby="insights-reflections-title">
    <header className="insights-card-heading"><h2 id="insights-reflections-title">A moment to reflect</h2>
      <ScreenLink to="my-diary" navigate={navigate} className="text-button">My Diary</ScreenLink></header>
    {reflectionPrompts.map(prompt => <article className="insights-card mood-reflection" key={prompt.title}>
      <span><Icon name={prompt.icon} size={19}/></span><div><h3>{prompt.title}</h3><p>{prompt.text}</p></div>
    </article>)}
  </section>;
}

export default function MoodInsights({ rows, loading, error, navigate, onRetry, onChat }) {
  const [mood, setMood] = useState("");
  const [week, setWeek] = useState(lastSampleWeek);
  const [month, setMonth] = useState(() => parseLocalDay(`${lastSampleMonth}-01`));
  const [filters, setFilters] = useState(emptyRange);
  const [limit, setLimit] = useState(historyPage);
  const [discuss, setDiscuss] = useState(false);

  function changeFilters(next) { setFilters(next); setLimit(historyPage); }

  return <main className="screen-page mood-insights" tabIndex={-1}>
    <div className="insights-content">
      <header className="insights-header"><div><h1>Mood Insights</h1><p>Make a little room for how you feel.</p></div>
        <div className="insights-preview"><Icon name="info" size={16}/><div><strong>Sample data</strong><small>Charts and history use fictional check-ins.</small></div></div>
      </header>
      <div className="insights-grid">
        <MoodCheckIn mood={mood} onMood={setMood}/>
        <SuggestedActivity mood={mood} navigate={navigate} onDiscuss={() => setDiscuss(true)}/>
        <MoodWeekChart days={weekDays(week, sampleMoodEntries)} hasPrevious={week > firstSampleWeek} hasNext={week < lastSampleWeek}
          onWeek={direction => setWeek(localDay(shiftDay(parseLocalDay(week), direction * 7)))}/>
        <MoodMonth month={month} rows={sampleMoodEntries} firstMonth={firstSampleMonth} lastMonth={lastSampleMonth}
          selectedDay={filters.from === filters.to ? filters.from : ""} onMonth={setMonth}
          onDay={day => changeFilters({ from: day, to: day })}/>
        <MoodHistory entries={newestFirst} filters={filters} limit={limit} onFilters={changeFilters} onMore={() => setLimit(current => current + historyPage)}/>
        <ReflectionCards navigate={navigate}/>
      </div>
    </div>
    {discuss && <CompanionChatPicker title="Talk with a companion" description="Choose a companion to open their chat. Your check-in stays on this screen. Share what you feel comfortable writing in Chats."
      rows={rows} loading={loading} error={error} onRetry={onRetry} onChat={onChat} onClose={() => setDiscuss(false)}/>}
  </main>;
}
