import { useLayoutEffect, useRef, useState } from "react";
import { gameById, games, playerCountLabel } from "../../lib/games";
import { Icon, Portrait } from "../Ui";
import CompanionPicker from "./CompanionPicker";
import GameCard from "./GameCard";
import GameLayout from "./GameLayout";
import MatchPreview from "./MatchPreview";
import LudoPreview from "./ludo/LudoPreview";

const featured = gameById.get("ludo");
const previewSections = [
  { id: "recent-games", title: "Recently played", icon: "clock", tone: "peach", examples: [["ludo", "Example round with four players", 4], ["tic-tac-toe", "Example quick rematch", 2]] },
  { id: "recommended-games", title: "Recommended games", icon: "star", tone: "lilac", examples: [["would-you-rather", "A light conversation starter", 2], ["word-games", "A quick round with words", 2]] },
  { id: "saved-matches", title: "Saved matches", icon: "bookmark", tone: "sage", examples: [["chess", "Example two-player setup", 2], ["carrom", "Example doubles setup", 4]] },
];

function GamePreviews({ onPlay }) {
  return <div className="game-preview-sections">
    {previewSections.map(section => <section className={`game-preview-section game-tone-${section.tone}`} key={section.id} aria-labelledby={section.id}>
      <header><span className="game-section-icon"><Icon name={section.icon} size={20}/></span><span className="game-tag">Sample data</span></header>
      <h2 id={section.id}>{section.title}</h2>
      <ul>{section.examples.map(([id, description, players]) => {
        const game = gameById.get(id);
        return <li key={id}><button onClick={() => onPlay(game, players)} aria-label={`Preview ${game.name} setup from ${section.title}`}>
          <img src={game.image} alt="" width="39" height="39" loading="lazy"/>
          <span><strong>{game.name}</strong><small>{description}</small></span><Icon name="arrow" size={15}/>
        </button></li>;
      })}</ul>
    </section>)}
  </div>;
}

export default function PlayTogether({ companions, companion, profileName, loading, error, onRetry, onReturnToChat }) {
  const [setup, setSetup] = useState(null);
  const [match, setMatch] = useState(null);
  const page = useRef(null);
  const wasMatch = useRef(false);
  const libraryPosition = useRef(0);
  const showingMatch = Boolean(match);

  useLayoutEffect(() => {
    if (showingMatch !== wasMatch.current) {
      page.current.scrollTop = showingMatch ? 0 : libraryPosition.current;
      page.current.focus({ preventScroll: true });
      wasMatch.current = showingMatch;
    }
  }, [showingMatch]);

  function openPicker(game, players = game.players[0]) {
    libraryPosition.current = page.current.scrollTop;
    setSetup({ game, players, keys: companion ? [companion.key] : [] });
  }

  function showMatch(next) {
    setSetup(null);
    setMatch(next);
  }

  return <GameLayout pageRef={page}>
    {match ? match.game.id === "ludo"
      ? <LudoPreview key={match.keys.join(":")} match={match} companions={companions} profileName={profileName}
        setupOpen={Boolean(setup)} onEdit={() => setSetup(match)} onBack={() => setMatch(null)}/>
      : <MatchPreview match={match} companions={companions} profileName={profileName}
        onEdit={() => setSetup(match)} onBack={() => setMatch(null)}/>
      : <>
        <header className="play-heading">
          <div><h1>Play Together</h1><p>Unwind with a game and a companion of your choice.</p></div>
          <span className="game-tag">Setup preview</span>
        </header>
        {companion && <div className="play-companion-context">
          <Portrait image={companion.image}/><p>Game ideas with <strong>{companion.name}</strong></p>
          <button className="text-button game-back" onClick={onReturnToChat}><Icon name="back" size={16}/>Back to chat</button>
        </div>}
        <section className="game-feature game-tone-peach" aria-labelledby="featured-game">
          <div className="game-feature-copy">
            <span className="game-feature-label"><Icon name="star" size={15}/>Featured game</span>
            <h2 id="featured-game">Ludo with companions</h2>
            <p>Roll the dice, race your pieces home, and share a little friendly rivalry.</p>
            <div className="game-feature-actions">
              <button className="button primary game-primary" onClick={() => openPicker(featured)}><Icon name="gamepad" size={19}/>Play Now</button>
              <span className="game-players"><Icon name="people" size={17}/>{playerCountLabel(featured.players)}</span>
            </div>
          </div>
          <div className="game-feature-art"><img src={featured.image} alt="" fetchPriority="high"/></div>
        </section>
        <section className="game-library" aria-labelledby="game-library-heading">
          <div className="game-section-heading"><h2 id="game-library-heading">All games</h2><p>Choose a game to set up a preview match.</p></div>
          <div className="game-grid">{games.map(game => <GameCard key={game.id} game={game} onPlay={openPicker}/>)}</div>
        </section>
        <GamePreviews onPlay={openPicker}/>
      </>}
    {setup && <CompanionPicker setup={setup} companions={companions} loading={loading} error={error} onRetry={onRetry}
      onClose={() => setSetup(null)} onPreview={showMatch}/>}
  </GameLayout>;
}
