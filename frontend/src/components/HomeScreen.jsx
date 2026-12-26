import { useEffect, useMemo, useRef, useState } from "react";
import { getCurrentRelax, getDiaryCalendar, getGroups, getMatches, getRelaxHistory } from "../api/client";
import { greetingFor, localDay } from "../lib/home";
import { reflectionFor } from "../lib/home/copy";
import { featuredGame, orderedCompanions, recentConversations, trimCalendar, trimGroups, trimHistory, trimMatches,
  trimSession } from "../lib/home/selectors";
import useHomeSummaries from "../lib/home/useHomeSummaries";
import useLocalSummaries from "../lib/home/useLocalSummaries";
import { formatChatTimestamp } from "../lib/state";
import HomeContinue from "./home/HomeContinue";
import HomePlans from "./home/HomePlans";
import HomeMood from "./HomeMood";
import ScreenLink from "./ScreenLink";
import { Icon, Portrait } from "./Ui";

const activities = [
  { to: "play-together", title: "Play together", description: "Ludo, chess, quizzes and more", icon: "gamepad", tone: "peach" },
  { to: "group-chats", title: "Group chats", description: "Talk with a few companions at once", icon: "people", tone: "lilac" },
  { to: "my-diary", title: "Write in your diary", description: "Put a little of today into words", icon: "book", tone: "rose" },
  { to: "mood-insights", title: "Mood insights", description: "See how your days have felt", icon: "chart", tone: "honey" },
  { to: "memory-lane", title: "Memory Lane", description: "Plans, goals and moments you’ve kept", icon: "layers", tone: "sand" },
  { to: "relax-together", title: "Relax together", description: "Take a quiet moment to yourself", icon: "leaf", tone: "sage" },
];

const homeImages = `${import.meta.env.BASE_URL}images/home`;

function useHomeClock() {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    function update() { setNow(new Date()); }
    const interval = window.setInterval(update, 30_000);
    window.addEventListener("focus", update);
    return () => {
      window.clearInterval(interval);
      window.removeEventListener("focus", update);
    };
  }, []);
  return now;
}

function previewText(item, previews) {
  if (!previews) return item.fromMe ? "Last message from you" : `Last message from ${item.character.name}`;
  const words = item.voice ? ["Voice note", item.text].filter(Boolean).join(" · ") : item.text;
  return `${item.fromMe ? "You: " : ""}${words}`;
}

function RecentChats({ items, previews, navigate, onOpenChat }) {
  return <section className="home-recent-section" aria-labelledby="recent-heading">
    <div className="home-section-heading">
      <h2 id="recent-heading">Continue a conversation</h2>
      <ScreenLink to="chats" navigate={navigate} className="home-text-link">All chats <Icon name="arrow" size={16}/></ScreenLink>
    </div>
    {items.length ? <ul className="home-recent-list">
      {items.map(item => {
        const { character, timestamp } = item;
        const time = formatChatTimestamp(timestamp);
        const id = `home-recent-${character.key}`;
        const described = [`${id}-preview`, item.state !== "sent" && `${id}-state`, time && `${id}-time`, item.unread && `${id}-unread`]
          .filter(Boolean).join(" ");
        return <li key={character.key}>
          <button className={`home-recent${item.unread ? " unread" : ""}`} aria-label={`Open ${character.name} chat`} aria-describedby={described}
            onClick={() => onOpenChat(item.row)}>
            <Portrait image={character.image}/>
            <span className="home-recent-copy">
              <strong>{character.name}</strong>
              <span id={`${id}-preview`} className={previews ? undefined : "home-recent-hidden"}>
                {previews && item.voice && <Icon name="mic" size={13}/>}{previewText(item, previews)}</span>
              {item.state !== "sent" && <span id={`${id}-state`} className={`home-recent-state ${item.state}`}>
                {item.state === "failed" ? "Not sent" : "Sending…"}</span>}
            </span>
            {time && <time id={`${id}-time`} dateTime={new Date(timestamp).toISOString()}>{time}</time>}
            {item.unread && <span className="companion-unread home-recent-unread"><span id={`${id}-unread`} className="sr-only">Unread reply</span></span>}
            <Icon name="arrow" size={17}/>
          </button>
        </li>;
      })}
    </ul> : <div className="home-recent-empty">
      <span className="home-mini-icon"><Icon name="chat" size={22}/></span>
      <p>Say hello to a companion to see your conversations here.</p>
    </div>}
  </section>;
}

function CompanionCards({ companions, loading, error, onRetry, onOpenChat, navigate }) {
  const list = useRef(null);
  const [canGoBack, setCanGoBack] = useState(false);
  const [canGoForward, setCanGoForward] = useState(false);

  function updateControls() {
    if (!list.current) return;
    const { scrollLeft, clientWidth, scrollWidth } = list.current;
    setCanGoBack(scrollLeft > 1);
    setCanGoForward(scrollLeft + clientWidth < scrollWidth - 1);
  }

  useEffect(() => {
    updateControls();
    if (!list.current || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(updateControls);
    observer.observe(list.current);
    return () => observer.disconnect();
  }, [companions.length]);

  function scrollCards(direction) {
    const rail = list.current;
    rail?.scrollBy({ left: direction * rail.clientWidth });
  }

  const anyFavourite = companions.some(item => item.favourite);
  return <section className="home-section" aria-labelledby="home-companions">
    <div className="home-section-heading">
      <h2 id="home-companions">Your companions</h2>
      <div className="home-heading-actions">
        {companions.length > 0 && !anyFavourite && <ScreenLink to="settings" search="?section=companions" navigate={navigate} className="home-text-link">
          Choose favourites</ScreenLink>}
        {companions.length > 0 && (canGoBack || canGoForward) && <div className="home-reel-controls">
          <button className="icon-button" aria-label="Scroll companions left" onClick={() => scrollCards(-1)} disabled={!canGoBack}><Icon name="back" size={17}/></button>
          <button className="icon-button" aria-label="Scroll companions right" onClick={() => scrollCards(1)} disabled={!canGoForward}><Icon name="arrow" size={17}/></button>
        </div>}
      </div>
    </div>
    {loading && !companions.length && <p className="home-section-status" role="status">Opening your companions…</p>}
    {error && <div className="home-section-status" role="alert">{error} <button className="text-button" onClick={onRetry}>Try again</button></div>}
    {companions.length > 0 && <ul className="home-companion-list" ref={list} onScroll={updateControls}>
      {companions.map(({ row, favourite }) => {
        const { character } = row;
        const id = `home-companion-${character.key}`;
        return <li key={character.key}>
          <button className={`home-companion tone-${character.category.color}`} onClick={() => onOpenChat(row)} aria-label={`Chat with ${character.name}`}
            aria-describedby={favourite ? `${id}-favourite` : undefined}>
            <Portrait image={character.image}/>
            {favourite && <span className="home-favourite-badge"><Icon name="star" size={13}/><span id={`${id}-favourite`} className="sr-only">Favourite</span></span>}
            <span className="home-companion-copy"><strong>{character.name}</strong><span>{character.role}</span></span>
          </button>
        </li>;
      })}
    </ul>}
  </section>;
}

function ActivityCards({ navigate }) {
  return <section className="home-section" aria-labelledby="home-activities">
    <h2 id="home-activities">Make some time for you</h2>
    <ul className="home-activities">
      {activities.map(activity => <li key={activity.to}>
        <ScreenLink to={activity.to} navigate={navigate} className={`home-activity tone-${activity.tone}`}>
          <span className="home-activity-top"><span className="home-mini-icon"><Icon name={activity.icon} size={23}/></span></span>
          <h3>{activity.title}</h3><p>{activity.description}</p>
          <Icon className="home-activity-arrow" name="arrow" size={17}/>
        </ScreenLink>
      </li>)}
    </ul>
  </section>;
}

function FeaturedGame({ game, navigate }) {
  const company = game.opens === "love-talk" ? "with your partner" : Math.max(...game.players) > 2 ? "with companions" : "with a companion";
  return <section className="home-feature" aria-labelledby="home-feature-title">
    <div className="home-feature-copy">
      <p className="home-kicker">Featured activity</p>
      <h2 id="home-feature-title">{game.name} {company}</h2>
      <p>{game.description}</p>
      <ScreenLink to="play-together" search={`?game=${encodeURIComponent(game.id)}`} navigate={navigate} className="home-text-link">
        Set up {game.name} <Icon name="arrow" size={16}/></ScreenLink>
    </div>
    <img src={game.image} alt="" loading="lazy" decoding="async"/>
  </section>;
}

function Reflection({ day, language, onDiary }) {
  const reflection = reflectionFor(day, language);
  return <aside className="home-reflection" aria-labelledby="reflection-heading">
    <span className="home-mini-icon"><Icon name="leaf" size={22}/></span>
    <h2 id="reflection-heading">Today’s reflection</h2>
    <p lang={reflection.lang === "en" ? undefined : reflection.lang}>{reflection.text}</p>
    <button className="home-text-link" onClick={() => onDiary({ prompt: reflection.text })}>Write about this <Icon name="pen" size={15}/></button>
  </aside>;
}

export default function HomeScreen({ profile, accountId, rows, loading, error, moodCloud = false, moodNewCheckins = "device",
  preferences = {}, favourites = [], cache, onRetry, navigate, onOpenChat, onDiary = () => {} }) {
  const now = useHomeClock();
  const day = localDay(now);
  const month = day.slice(0, 7);
  const language = profile.preferred_language;
  const greeting = greetingFor(now, language);
  const recent = recentConversations(rows);
  const companions = orderedCompanions(rows, favourites);
  const diaryCloud = preferences.diaryCloud === true;
  // Adults always have a Partner among their companions (buildCompanionList), so age decides it before they load.
  const featured = featuredGame(day, profile.age >= 18 && (loading || rows.some(row => row.character.category?.key === "partner")));
  const local = useLocalSummaries(accountId);

  const specs = useMemo(() => [
    { key: "games", what: "your saved games", enabled: true,
      fetch: signal => getMatches(accountId, "saved", { limit: 5, signal }).then(trimMatches) },
    { key: "relaxCurrent", what: "your Relax Together session", enabled: true,
      fetch: signal => getCurrentRelax(accountId, signal).then(trimSession) },
    { key: "relaxLast", what: "your last Relax Together session", enabled: true,
      fetch: signal => getRelaxHistory(accountId, { limit: 5, signal }).then(trimHistory) },
    { key: "groups", what: "your groups", enabled: true,
      fetch: signal => getGroups(accountId, signal, { presets: false }).then(trimGroups) },
    // Day counts only, and only when this device shows the cloud journal, as My Diary does.
    { key: `diary:${month}`, what: "your cloud journal", enabled: diaryCloud,
      fetch: signal => getDiaryCalendar(accountId, month, signal).then(trimCalendar) },
  ], [accountId, month, diaryCloud]);
  const { sections, retry } = useHomeSummaries(cache, specs);

  return <main className="screen-page home-screen" tabIndex={-1}>
    <div className="screen-content home-content">
      <section className="home-hero" aria-labelledby="home-title">
        <img className="home-hero-art" src={`${homeImages}/quiet-corner.jpg`} alt="" fetchPriority="high"/>
        <div className="home-hero-copy">
          <p className="home-greeting"><Icon name={greeting.icon} size={18}/>
            <span>{language === "hindi" ? <span lang="hi">{greeting.text}</span> : greeting.text}, {profile.preferred_name}</span></p>
          <h1 id="home-title">Your little corner <em>of the world.</em></h1>
          <p className="home-intro">Take a breath, catch up with a companion, or see what feels right for today.</p>
          <ScreenLink to="chats" navigate={navigate} className="button primary"><Icon name="chat" size={17}/>Open chats</ScreenLink>
        </div>
      </section>

      <div className="home-daily-row">
        <RecentChats items={recent} previews={preferences.homeChatPreviews !== false} navigate={navigate} onOpenChat={onOpenChat}/>
        <HomeMood accountId={accountId} day={day} language={language} cloud={moodCloud} newIn={moodNewCheckins} navigate={navigate}/>
      </div>

      <CompanionCards companions={companions} loading={loading} error={error} onRetry={onRetry} onOpenChat={onOpenChat} navigate={navigate}/>
      <HomeContinue sections={sections} rows={rows} rowsLoading={loading} onRetry={retry} navigate={navigate}/>
      <HomePlans local={local} today={day} language={language} details={preferences.homeScrapbookDetails === true}
        cloud={diaryCloud ? sections[`diary:${month}`] : null} onRetryCloud={() => retry(`diary:${month}`)} navigate={navigate} onDiary={onDiary}/>
      <ActivityCards navigate={navigate}/>

      <div className="home-finish-row home-section">
        <FeaturedGame game={featured} navigate={navigate}/>
        <Reflection day={day} language={language} onDiary={onDiary}/>
      </div>
    </div>
  </main>;
}
