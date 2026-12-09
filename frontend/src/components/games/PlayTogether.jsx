import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { createMatch, getGames, getGameStats, getMatches } from "../../api/client";
import { gameById, games, playerCountLabel } from "../../lib/games";
import { gameFailure } from "../../lib/games/tictactoe";
import { Icon, Portrait } from "../Ui";
import CompanionPicker from "./CompanionPicker";
import GameCard from "./GameCard";
import GameLayout from "./GameLayout";
import MatchPreview from "./MatchPreview";
import PlayHistory, { PlayRecord } from "./PlayHistory";
import LudoPreview from "./ludo/LudoPreview";
import TicTacToeMatch from "./tictactoe/TicTacToeMatch";

const featured = gameById.get("ludo");
const PLAYABLE = "tic-tac-toe";
const recommended = { id: "recommended-games", title: "Recommended games", icon: "star", tone: "lilac",
  examples: [["would-you-rather", "A light conversation starter", 2], ["word-games", "A quick round with words", 2]] };

function Recommended({ onPlay }) {
  return <section className={`game-preview-section game-tone-${recommended.tone}`} aria-labelledby={recommended.id}>
    <header><span className="game-section-icon"><Icon name={recommended.icon} size={20}/></span><span className="game-tag">Sample data</span></header>
    <h2 id={recommended.id}>{recommended.title}</h2>
    <ul>{recommended.examples.map(([id, description, players]) => {
      const game = gameById.get(id);
      return <li key={id}><button onClick={() => onPlay(game, players)} aria-label={`Preview ${game.name} setup from ${recommended.title}`}>
        <img src={game.image} alt="" width="39" height="39" loading="lazy"/>
        <span><strong>{game.name}</strong><small>{description}</small></span><Icon name="arrow" size={15}/>
      </button></li>;
    })}</ul>
  </section>;
}

export default function PlayTogether({ accountId, matchId, onOpenMatch, companions, companion, profileName, loading, error, onRetry, onReturnToChat }) {
  const [setup, setSetup] = useState(null);
  const [preview, setPreview] = useState(null);
  const [library, setLibrary] = useState({ status: "loading" });
  const [libraryLoad, setLibraryLoad] = useState(0);
  const [catalogue, setCatalogue] = useState(null);
  const [catalogueError, setCatalogueError] = useState("");
  const [catalogueLoad, setCatalogueLoad] = useState(0);
  const opened = useRef(null);
  const page = useRef(null);
  const wasMatch = useRef(false);
  const libraryPosition = useRef(0);
  const showingMatch = Boolean(preview || matchId);
  const ticTacToe = catalogue?.find(game => game.key === PLAYABLE) ?? null;

  useLayoutEffect(() => {
    if (showingMatch !== wasMatch.current) {
      page.current.scrollTop = showingMatch ? 0 : libraryPosition.current;
      page.current.focus({ preventScroll: true });
      wasMatch.current = showingMatch;
    }
  }, [showingMatch]);

  useEffect(() => {
    const controller = new AbortController();
    getGames(accountId, controller.signal).then(setCatalogue).catch(failure => {
      if (failure.name !== "AbortError") setCatalogueError(gameFailure(failure));
    });
    return () => controller.abort();
  }, [accountId, catalogueLoad]);

  // Reload the record whenever the library is shown, so a finished match is counted straight away.
  useEffect(() => {
    if (matchId) return undefined;
    const controller = new AbortController();
    const { signal } = controller;
    setLibrary(current => ({ ...current, status: "loading" }));
    Promise.all([getGameStats(accountId, PLAYABLE, signal), getMatches(accountId, "saved", { game: PLAYABLE, signal }),
      getMatches(accountId, "recent", { game: PLAYABLE, signal })]).then(([stats, saved, recent]) => {
      setLibrary({ status: "ready", stats, saved: saved.items, recent: recent.items });
    }).catch(failure => {
      if (failure.name !== "AbortError") setLibrary({ status: "error", error: gameFailure(failure) });
    });
    return () => controller.abort();
  }, [accountId, matchId, libraryLoad]);

  function remember() {
    if (!showingMatch) libraryPosition.current = page.current.scrollTop;
  }

  function openPicker(game, players = game.players[0]) {
    remember();
    if (game.playable && catalogueError) {
      setCatalogueError("");
      setCatalogueLoad(value => value + 1);
    }
    setSetup({ game, players, keys: companion ? [companion.key] : [] });
  }

  function openMatch(id, match = null, options = {}) {
    remember();
    opened.current = match;
    setSetup(null);
    setPreview(null);
    onOpenMatch(id, options);
  }

  async function startMatch(body) {
    const match = await createMatch(accountId, body);
    openMatch(match.id, match);
  }

  function showPreview(next) {
    setSetup(null);
    setPreview(next);
  }

  let content;
  if (matchId) {
    content = <TicTacToeMatch key={matchId} accountId={accountId} matchId={matchId}
      initial={opened.current?.id === matchId ? opened.current : null} companions={companions}
      levels={ticTacToe?.levels} profileName={profileName} onExit={() => onOpenMatch(null)} onOpenMatch={openMatch}/>;
  } else if (preview) {
    content = preview.game.id === "ludo"
      ? <LudoPreview key={preview.keys.join(":")} match={preview} companions={companions} profileName={profileName}
        setupOpen={Boolean(setup)} onEdit={() => setSetup(preview)} onBack={() => setPreview(null)}/>
      : <MatchPreview match={preview} companions={companions} profileName={profileName}
        onEdit={() => setSetup(preview)} onBack={() => setPreview(null)}/>;
  } else {
    content = <>
      <header className="play-heading">
        <div><h1>Play Together</h1><p>Unwind with a game and a companion of your choice.</p></div>
        <span className="game-tag">More games in preview</span>
      </header>
      {companion && <div className="play-companion-context">
        <Portrait image={companion.image}/><p>Game ideas with <strong>{companion.name}</strong></p>
        <button className="text-button game-back" onClick={onReturnToChat}><Icon name="back" size={16}/>Back to chat</button>
      </div>}
      <section className="game-feature game-tone-peach" aria-labelledby="featured-game">
        <div className="game-feature-copy">
          <span className="game-feature-label"><Icon name="star" size={15}/>Featured game</span>
          <div className="ludo-preview-title"><h2 id="featured-game">Ludo with companions</h2><span className="game-tag">Preview</span></div>
          <p>Roll the dice, race your pieces home, and share a little friendly rivalry.</p>
          <div className="game-feature-actions">
            <button className="button primary game-primary" onClick={() => openPicker(featured)}><Icon name="gamepad" size={19}/>Play Now</button>
            <span className="game-players"><Icon name="people" size={17}/>{playerCountLabel(featured.players)}</span>
          </div>
        </div>
        <div className="game-feature-art"><img src={featured.image} alt="" fetchPriority="high"/></div>
      </section>
      <PlayRecord library={library} companions={companions} onRetry={() => setLibraryLoad(value => value + 1)}/>
      <section className="game-library" aria-labelledby="game-library-heading">
        <div className="game-section-heading"><h2 id="game-library-heading">All games</h2><p>Tic-Tac-Toe is ready to play. The others open a setup preview.</p></div>
        <div className="game-grid">{games.map(game => <GameCard key={game.id} game={game} onPlay={openPicker}/>)}</div>
      </section>
      <div className="game-preview-sections">
        <PlayHistory kind="recent" library={{ ...library, levels: ticTacToe?.levels }} companions={companions} onOpen={openMatch}/>
        <Recommended onPlay={openPicker}/>
        <PlayHistory kind="saved" library={{ ...library, levels: ticTacToe?.levels }} companions={companions} onOpen={openMatch}/>
      </div>
    </>;
  }

  return <GameLayout pageRef={page}>
    {content}
    {setup && <CompanionPicker setup={setup} companions={companions} loading={loading} error={error} onRetry={onRetry}
      onClose={() => setSetup(null)} onPreview={showPreview} catalogue={ticTacToe} catalogueError={catalogueError}
      onRetryCatalogue={() => { setCatalogueError(""); setCatalogueLoad(value => value + 1); }} onStart={startMatch}/>}
  </GameLayout>;
}
