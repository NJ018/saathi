import { formatLocalDay } from "../../lib/dates";
import { journalSummary, LIMITS, scrapbookSummary } from "../../lib/home/selectors";
import { daysLeftLabel, daysUntil, label, labelLanguage } from "../../lib/scrapbook/records";
import ScreenLink from "../ScreenLink";
import { Icon } from "../Ui";

// "Plans and notes": Memory Lane's upcoming events, active goals and latest achievement, and whether the
// diary has an entry today. Read from this device (and the cloud journal's day counts when this device shows
// it); nothing is written or uploaded. Titles and dates show only when "Memory Lane details on Home" is on;
// otherwise the counts. No diary writing, mood notes or saved companion details ever appear here.
const plural = (count, one, many) => `${count} ${count === 1 ? one : many}`;
const shortDay = day => formatLocalDay(day, { day: "numeric", month: "short" });

function PlanRow({ item, icon, detail, navigate }) {
  return <li>
    <ScreenLink to="memory-lane" search={`?item=${encodeURIComponent(item.id)}`} navigate={navigate} className="home-recent home-plan-row">
      <span className="home-mini-icon"><Icon name={icon} size={19}/></span>
      <span className="home-recent-copy"><strong>{item.title}</strong><span>{detail}</span></span>
      <Icon name="arrow" size={17}/>
    </ScreenLink>
  </li>;
}

function ComingUp({ summary, today, details, language, navigate }) {
  if (!summary) return <div className="home-plans-part">
    <h3>Coming up</h3>
    <p className="home-section-status" role="status">Memory Lane on this device can’t be read right now.{" "}
      <ScreenLink to="memory-lane" navigate={navigate} className="text-button">Open Memory Lane</ScreenLink></p>
  </div>;
  const { events, goals, achievement, achievements } = summary;
  const lang = labelLanguage(language);

  if (!details) return <div className="home-plans-part">
    <h3>Coming up</h3>
    <ul className="home-plan-counts">
      {events.length > 0 && <li><Icon name="calendar" size={17}/>{plural(events.length, "upcoming event", "upcoming events")}</li>}
      {goals.length > 0 && <li><Icon name="flag" size={17}/>{plural(goals.length, "active goal", "active goals")}</li>}
      {achievements > 0 && <li><Icon name="trophy" size={17}/>{plural(achievements, "achievement", "achievements")}</li>}
    </ul>
    <ScreenLink to="memory-lane" navigate={navigate} className="home-text-link">Open Memory Lane <Icon name="arrow" size={16}/></ScreenLink>
  </div>;

  const moreEvents = events.length - LIMITS.events;
  return <div className="home-plans-part">
    <h3>Coming up</h3>
    <ul className="home-recent-list">
      {events.slice(0, LIMITS.events).map(event => <PlanRow key={event.id} item={event} icon="calendar" navigate={navigate}
        detail={[shortDay(event.date), event.time, daysLeftLabel(daysUntil(event.date, today))].filter(Boolean).join(" · ")}/>)}
      {goals.slice(0, LIMITS.goals).map(goal => <PlanRow key={goal.id} item={goal} icon="flag" navigate={navigate}
        detail={<span lang={lang}>{label(goal.status, language)}</span>}/>)}
      {achievement && <PlanRow item={achievement} icon="trophy" navigate={navigate}
        detail={`Latest achievement · ${shortDay(achievement.date)}`}/>}
    </ul>
    {moreEvents > 0 && <ScreenLink to="memory-lane" navigate={navigate} className="home-text-link">
      {plural(moreEvents, "more event", "more events")} in Memory Lane <Icon name="arrow" size={16}/></ScreenLink>}
  </div>;
}

function DiaryLine({ journal, cloud, today, onRetryCloud, onDiary, navigate }) {
  const readable = journal.status === "ready";
  const days = cloud?.status === "ready" ? cloud.value : null;
  const summary = journalSummary(readable ? journal.entries : [], days, today);
  // The cloud's counts cover this month only. A latest day is the whole journal's only when the month's counts
  // are in and it falls in this month; any other date comes from this device alone and says so.
  const complete = days !== null && summary.last !== null && summary.last >= `${today.slice(0, 7)}-01`;
  const last = summary.last && formatLocalDay(summary.last, { weekday: "long", day: "numeric", month: "long" });
  const write = label => <button className="home-text-link" onClick={() => onDiary({})}>{label} <Icon name="pen" size={15}/></button>;
  let line;
  let action = write("Write today’s entry");
  if (summary.wroteToday) {
    line = "You wrote today.";
    action = <ScreenLink to="my-diary" navigate={navigate} className="home-text-link">Open My Diary <Icon name="arrow" size={16}/></ScreenLink>;
  } else if (complete) line = `Last entry: ${last}.`;
  else if (last) line = `${days !== null ? "Nothing written this month. " : ""}Last entry on this device: ${last}.`;
  else if (!readable) line = "Diary entries on this device can’t be read right now.";
  else if (cloud?.status === "loading") line = "Checking your cloud journal…";
  else if (cloud) line = cloud.status === "ready" ? "Nothing written this month." : "";
  else { line = "No entries on this device yet."; action = write("Write your first entry"); }

  return <div className="home-plans-part">
    <h3>Your diary</h3>
    {line && <p className="home-diary-line" role="status">{line}</p>}
    {cloud?.status === "error" && <p className="home-section-status" role="alert">{cloud.error}{" "}
      <button className="text-button" onClick={onRetryCloud}>Try again</button></p>}
    {action}
  </div>;
}

export default function HomePlans({ local, today, language, details, cloud, onRetryCloud, navigate, onDiary }) {
  // null when this device's scrapbook can't be read; Coming up is left out when it has nothing ahead.
  const summary = local.scrapbook.status === "ready" ? scrapbookSummary(local.scrapbook.records, today) : null;
  const comingUp = !summary || summary.events.length > 0 || summary.goals.length > 0 || Boolean(summary.achievement);
  return <section className={`home-section home-plans${comingUp ? "" : " single"}`} aria-labelledby="home-plans">
    <div className="home-section-heading">
      <h2 id="home-plans">Plans and notes</h2>
      <ScreenLink to="settings" search="?section=privacy" navigate={navigate} className="home-text-link">Choose what Home shows</ScreenLink>
    </div>
    <div className="home-plans-grid">
      {comingUp && <ComingUp summary={summary} today={today} details={details} language={language} navigate={navigate}/>}
      <DiaryLine journal={local.journal} cloud={cloud} today={today} onRetryCloud={onRetryCloud} onDiary={onDiary} navigate={navigate}/>
    </div>
  </section>;
}
