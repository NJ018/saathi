import { useId } from "react";
import { playSearch } from "../../lib/games/tictactoe";
import { lastCompleted, openSession, recentGroups, resumableGames } from "../../lib/home/selectors";
import { spoken } from "../../lib/relax/timer";
import { formatChatTimestamp } from "../../lib/state";
import { GroupArtwork } from "../groups/GroupDetails";
import ScreenLink from "../ScreenLink";
import { Icon } from "../Ui";

// "Pick up where you left off": the unfinished Relax Together session, saved games and groups with a recent
// conversation. Each link opens that exact session, match or room and starts nothing. Every part loads on its
// own; a part that failed says so (never "nothing here") and can be retried alone. Left out when everything
// has loaded and there's nothing to pick up.
const names = people => people.length <= 2 ? people.join(" and ") : `${people.slice(0, -1).join(", ")} and ${people.at(-1)}`;
const MATCH_STATES = { active: "In progress", paused: "Paused" };

function Failure({ section, onRetry }) {
  return <p className="home-section-status" role="alert">{section.error} <button className="text-button" onClick={onRetry}>Try again</button></p>;
}

function ActivityRow({ to, search, label, icon, tone, title, detail, time, navigate }) {
  const id = useId();
  return <li>
    <ScreenLink to={to} search={search} navigate={navigate} className="home-recent home-continue-row" aria-label={label}
      aria-describedby={time ? `${id}-detail ${id}-time` : `${id}-detail`}>
      <span className={`home-mini-icon tone-${tone}`}><Icon name={icon} size={20}/></span>
      <span className="home-recent-copy"><strong>{title}</strong><span id={`${id}-detail`}>{detail}</span></span>
      {time && <time id={`${id}-time`} dateTime={new Date(time).toISOString()}>{formatChatTimestamp(time)}</time>}
      <span className="home-continue-action" aria-hidden="true">Resume</span>
    </ScreenLink>
  </li>;
}

export default function HomeContinue({ sections, rows, rowsLoading, onRetry, navigate }) {
  const { games, relaxCurrent, relaxLast, groups } = sections;
  // Games and rooms are matched against the companions, so they wait for them.
  const waiting = rowsLoading && !rows.length;
  const session = relaxCurrent.status === "ready" ? openSession(relaxCurrent.value, rows) : null;
  const matches = games.status === "ready" && !waiting ? resumableGames(games.value, rows) : [];
  const finished = relaxLast.status === "ready" ? lastCompleted(relaxLast.value) : null;
  const rooms = groups.status === "ready" && !waiting ? recentGroups(groups.value, rows) : [];
  const activityParts = [relaxCurrent, games, relaxLast];
  const loading = waiting || [...activityParts, groups].some(part => part.status === "loading");
  const activityFailures = [["relaxCurrent", relaxCurrent], ["games", games], ["relaxLast", relaxLast]].filter(([, part]) => part.status === "error");
  const activities = Boolean(session || matches.length || finished);
  const anything = activities || rooms.length > 0 || activityFailures.length > 0 || groups.status === "error";
  if (!loading && !anything) return null;

  return <section className="home-section home-continue" aria-labelledby="home-continue">
    <div className="home-section-heading"><h2 id="home-continue">Pick up where you left off</h2></div>
    {loading && !anything && <p className="home-section-status" role="status">Looking for anything you left unfinished…</p>}
    {anything && <div className="home-continue-grid">
      {(activities || activityFailures.length > 0) && <div className="home-continue-part" role="group" aria-labelledby="home-continue-activities">
        <div className="home-section-heading"><h3 id="home-continue-activities">Activities</h3></div>
        {(session || matches.length > 0) && <ul className="home-recent-list">
          {session && <ActivityRow to="relax-together" navigate={navigate} icon="leaf" tone="sage" title={session.name}
            label={`Resume ${session.name}`} detail={[session.state, session.companion && `with ${session.companion.name}`].filter(Boolean).join(" · ")}/>}
          {matches.map(match => {
            const people = names(match.companions.map(companion => companion.name));
            return <ActivityRow key={match.id} to="play-together" search={playSearch(null, match.id)} navigate={navigate} icon="gamepad" tone="peach"
              title={match.game.name} label={`Resume ${match.game.name} with ${people}`} time={match.updatedAt}
              detail={`${MATCH_STATES[match.status]} · with ${people}`}/>;
          })}
        </ul>}
        {finished && <p className="home-continue-note">Last finished: {finished.name}
          {finished.recordedMs && ` · ${spoken(finished.recordedMs)} recorded`} · {formatChatTimestamp(finished.completedAt, { dayOnly: true })}</p>}
        {activityFailures.map(([key, part]) => <Failure key={key} section={part} onRetry={() => onRetry(key)}/>)}
      </div>}
      {(rooms.length > 0 || groups.status === "error") && <div className="home-continue-part" role="group" aria-labelledby="home-continue-groups">
        <div className="home-section-heading">
          <h3 id="home-continue-groups">Recent groups</h3>
          <ScreenLink to="group-chats" navigate={navigate} className="home-text-link">All groups <Icon name="arrow" size={16}/></ScreenLink>
        </div>
        {rooms.length > 0 && <ul className="home-recent-list">
          {rooms.map(room => {
            const id = `home-group-${room.id}`;
            const people = room.members.length ? names(room.members.map(member => member.name)) : "No companions available";
            return <li key={room.id}>
              <ScreenLink to="group-chats" search={`?group=${encodeURIComponent(room.id)}`} navigate={navigate}
                className={`home-recent home-continue-row${room.unread ? " unread" : ""}`} aria-label={`Open ${room.name}`}
                aria-describedby={[`${id}-members`, `${id}-time`, room.unread && `${id}-unread`].filter(Boolean).join(" ")}>
                <GroupArtwork group={room.group} hidePicture/>
                <span className="home-recent-copy"><strong>{room.name}</strong><span id={`${id}-members`}>{people}</span></span>
                <time id={`${id}-time`} dateTime={new Date(room.at).toISOString()}>{formatChatTimestamp(room.at)}</time>
                {room.unread > 0 && <span className="home-unread-count" id={`${id}-unread`}>
                  {room.unread > 99 ? "99+" : room.unread}<span className="sr-only"> unread</span></span>}
                <Icon name="arrow" size={17}/>
              </ScreenLink>
            </li>;
          })}
        </ul>}
        {groups.status === "error" && <Failure section={groups} onRetry={() => onRetry("groups")}/>}
      </div>}
    </div>}
    {anything && loading && <p className="sr-only" role="status">Still loading some of this section.</p>}
  </section>;
}
