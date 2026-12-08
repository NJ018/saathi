import { Icon, Portrait } from "../Ui";

export default function MatchPreview({ match, companions, profileName, onEdit, onBack }) {
  const { game } = match;
  const lineup = match.keys.map(key => companions.find(companion => companion.key === key)).filter(Boolean);

  return <>
    <button className="game-back text-button" onClick={onBack}><Icon name="back" size={18}/>Back to games</button>
    <header className={`game-feature game-match-header game-tone-${game.tone}`}>
      <div className="game-feature-copy">
        <span className="game-tag">Match preview</span>
        <h1>{game.name}</h1>
        <p>Your lineup for a {match.players}-player game. This preview shows the setup for a future match.</p>
        <button className="button soft" onClick={onEdit}>Change setup</button>
      </div>
      <div className="game-feature-art"><img src={game.image} alt=""/></div>
    </header>
    <section className="game-lineup" aria-labelledby="lineup-heading">
      <h2 id="lineup-heading">At your table</h2>
      <ul>
        <li><span className="game-player-avatar"><Icon name="user" size={25}/></span><strong>{profileName}</strong><span>You</span></li>
        {lineup.map(companion => <li key={companion.key}>
          <Portrait image={companion.image}/><strong>{companion.name}</strong><span>{companion.role}</span>
        </li>)}
      </ul>
    </section>
  </>;
}
