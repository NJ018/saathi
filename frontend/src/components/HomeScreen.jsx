import { screens } from "../lib/routes";
import { formatChatTimestamp } from "../lib/state";
import ScreenLink from "./ScreenLink";
import { Icon, Portrait } from "./Ui";

const explore = [
  { id: "play-together", description: "Word games and story starters", tone: "peach" },
  { id: "my-diary", description: "Prompts for writing about your day", tone: "lilac" },
  { id: "relax-together", description: "Ideas for taking a quiet moment", tone: "sage" },
];

export default function HomeScreen({ profile, rows, navigate, onOpenChat }) {
  const recent = rows.find(row => row.lastMessage);
  const portraits = ["meera", "arjun", "papa"].map(key => rows.find(row => row.character.key === key)?.character).filter(Boolean);
  const time = formatChatTimestamp(recent?.timestamp);

  return <main className="screen-page home-screen" tabIndex={-1}>
    <div className="screen-content">
      <section className="home-welcome" aria-labelledby="home-title">
        <div className="home-welcome-copy">
          <h1 id="home-title">Welcome home, {profile.preferred_name}</h1>
          <p>Catch up with a companion or explore what’s taking shape in Saathi.</p>
          <ScreenLink to="chats" navigate={navigate} className="button primary"><Icon name="chat" size={18}/>Open chats</ScreenLink>
        </div>
        {portraits.length > 0 && <div className="home-portraits" aria-hidden="true">
          {portraits.map(character => <Portrait key={character.key} image={character.image}/>)}
        </div>}
      </section>
      {recent && <section className="home-section" aria-labelledby="recent-heading">
        <h2 id="recent-heading">Pick up where you left off</h2>
        <button className="home-recent" aria-label={`Open ${recent.character.name} chat`} onClick={() => onOpenChat(recent)}>
          <Portrait image={recent.character.image}/>
          <span className="home-recent-copy"><strong>{recent.character.name}</strong><span>{recent.lastMessage.from === "me" ? "You: " : ""}{recent.lastMessage.text}</span></span>
          {time && <time dateTime={new Date(recent.timestamp).toISOString()}>{time}</time>}
          <Icon name="arrow" size={18}/>
        </button>
      </section>}
      <section className="home-section" aria-labelledby="explore-heading">
        <h2 id="explore-heading">Explore Saathi</h2>
        <div className="home-explore">
          {explore.map(item => {
            const screen = screens.find(screen => screen.id === item.id);
            return <ScreenLink key={item.id} to={item.id} navigate={navigate} className={`explore-link tone-${item.tone}`}>
              <span className="screen-symbol"><Icon name={screen.icon} size={21}/></span>
              <span className="preview-label">Preview</span>
              <h3>{screen.label}</h3><p>{item.description}</p>
              <Icon className="explore-arrow" name="arrow" size={18}/>
            </ScreenLink>;
          })}
        </div>
      </section>
    </div>
  </main>;
}
