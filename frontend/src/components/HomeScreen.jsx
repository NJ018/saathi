import { useEffect, useRef, useState } from "react";
import { greetingFor, localDay } from "../lib/home";
import { formatChatTimestamp } from "../lib/state";
import HomeMood from "./HomeMood";
import ScreenLink from "./ScreenLink";
import { Icon, Portrait } from "./Ui";

const activities = [
  { to: "play-together", title: "Play together", description: "Ludo, chess, quizzes and more", icon: "gamepad", tone: "peach" },
  { to: "chats", title: "Voice conversations", description: "Share a voice note in Chats", icon: "mic", tone: "lilac" },
  { to: "my-diary", title: "Write in your diary", description: "Put a little of today into words", icon: "book", tone: "rose" },
  { to: "relax-together", title: "Relax together", description: "Take a quiet moment to yourself", icon: "leaf", tone: "sage" },
];

const reflections = [
  "What’s something ordinary you’d like to remember about today?",
  "When did you feel most like yourself today?",
  "Who made your day a little easier?",
  "What’s one small kindness you can give yourself today?",
  "What did you do today that a past version of you would be proud of?",
  "What’s something you can set aside for tomorrow?",
  "What did you notice when you gave yourself a moment to slow down?",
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

function RecentChats({ rows, navigate, onOpenChat }) {
  return <section className="home-recent-section" aria-labelledby="recent-heading">
    <div className="home-section-heading">
      <h2 id="recent-heading">Continue a conversation</h2>
      <ScreenLink to="chats" navigate={navigate} className="home-text-link">All chats <Icon name="arrow" size={16}/></ScreenLink>
    </div>
    {rows.length ? <ul className="home-recent-list">
      {rows.map(row => {
        const { character, lastMessage, timestamp } = row;
        const time = formatChatTimestamp(timestamp);
        const voice = lastMessage.voice || lastMessage.audio;
        const previewId = `home-recent-${character.key}-preview`;
        const timeId = `home-recent-${character.key}-time`;
        return <li key={character.key}>
          <button className="home-recent" aria-label={`Open ${character.name} chat`} aria-describedby={time ? `${previewId} ${timeId}` : previewId} onClick={() => onOpenChat(row)}>
            <Portrait image={character.image}/>
            <span className="home-recent-copy">
              <strong>{character.name}</strong>
              <span id={previewId}>{lastMessage.from === "me" && "You: "}{voice && "Voice note · "}{lastMessage.text}</span>
            </span>
            {time && <time id={timeId} dateTime={new Date(timestamp).toISOString()}>{time}</time>}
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

function CompanionCards({ rows, loading, error, onRetry, onOpenChat }) {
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
  }, [rows.length]);

  function scrollCards(direction) {
    const rail = list.current;
    rail?.scrollBy({ left: direction * rail.clientWidth });
  }

  return <section className="home-section" aria-labelledby="home-companions">
    <div className="home-section-heading">
      <h2 id="home-companions">Your companions</h2>
      {rows.length > 0 && (canGoBack || canGoForward) && <div className="home-reel-controls">
        <button className="icon-button" aria-label="Scroll companions left" onClick={() => scrollCards(-1)} disabled={!canGoBack}><Icon name="back" size={17}/></button>
        <button className="icon-button" aria-label="Scroll companions right" onClick={() => scrollCards(1)} disabled={!canGoForward}><Icon name="arrow" size={17}/></button>
      </div>}
    </div>
    {loading && !rows.length && <p className="home-section-status" role="status">Opening your companions…</p>}
    {error && <div className="home-section-status" role="alert">{error} <button className="text-button" onClick={onRetry}>Try again</button></div>}
    {rows.length > 0 && <ul className="home-companion-list" ref={list} onScroll={updateControls}>
      {rows.map(row => {
        const { character } = row;
        return <li key={character.key}>
          <button className={`home-companion tone-${character.category.color}`} onClick={() => onOpenChat(row)} aria-label={`Chat with ${character.name}`}>
            <Portrait image={character.image}/>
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
          <span className="home-activity-top"><span className="home-mini-icon"><Icon name={activity.icon} size={23}/></span>
            {activity.preview && <span className="preview-label">Preview</span>}
          </span>
          <h3>{activity.title}</h3><p>{activity.description}</p>
          <Icon className="home-activity-arrow" name="arrow" size={17}/>
        </ScreenLink>
      </li>)}
    </ul>
  </section>;
}

export default function HomeScreen({ profile, accountId, rows, loading, error, moodCloud = false, moodNewCheckins = "device", onRetry, navigate, onOpenChat }) {
  const now = useHomeClock();
  const greeting = greetingFor(now);
  const recent = rows.filter(row => row.lastMessage).slice(0, 3);

  return <main className="screen-page home-screen" tabIndex={-1}>
    <div className="screen-content home-content">
      <section className="home-hero" aria-labelledby="home-title">
        <img className="home-hero-art" src={`${homeImages}/quiet-corner.jpg`} alt="" fetchPriority="high"/>
        <div className="home-hero-copy">
          <p className="home-greeting"><Icon name={greeting.icon} size={18}/><span>{greeting.text}, {profile.preferred_name}</span></p>
          <h1 id="home-title">Your little corner <em>of the world.</em></h1>
          <p className="home-intro">Take a breath, catch up with a companion, or see what feels right for today.</p>
          <ScreenLink to="chats" navigate={navigate} className="button primary"><Icon name="chat" size={17}/>Open chats</ScreenLink>
        </div>
      </section>

      <div className="home-daily-row">
        <RecentChats rows={recent} navigate={navigate} onOpenChat={onOpenChat}/>
        <HomeMood accountId={accountId} day={localDay(now)} language={profile.preferred_language} cloud={moodCloud} newIn={moodNewCheckins} navigate={navigate}/>
      </div>

      <CompanionCards rows={rows} loading={loading} error={error} onRetry={onRetry} onOpenChat={onOpenChat}/>
      <ActivityCards navigate={navigate}/>

      <div className="home-finish-row home-section">
        <section className="home-feature" aria-labelledby="home-feature-title">
          <div className="home-feature-copy">
            <p className="home-kicker">Featured activity</p>
            <h2 id="home-feature-title">Ludo with companions</h2>
            <p>A familiar board game with colourful pieces and a little friendly rivalry.</p>
            <ScreenLink to="play-together" navigate={navigate} className="home-text-link">Play Ludo <Icon name="arrow" size={16}/></ScreenLink>
          </div>
          <img src={`${homeImages}/ludo.jpg`} alt="" loading="lazy" decoding="async"/>
        </section>
        <aside className="home-reflection" aria-labelledby="reflection-heading">
          <span className="home-mini-icon"><Icon name="leaf" size={22}/></span>
          <h2 id="reflection-heading">Today’s reflection</h2>
          <p>{reflections[now.getDay()]}</p>
        </aside>
      </div>
    </div>
  </main>;
}
