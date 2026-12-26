import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { createMatch, getGames, getGameStats, getMatches } from "../../api/client";
import { gameById, games, playerCountLabel } from "../../lib/games";
import { modeOf, partnerOf } from "../../lib/games/loveTalk";
import { gameFailure } from "../../lib/games/tictactoe";
import { Icon, Portrait } from "../Ui";
import CompanionPicker from "./CompanionPicker";
import DeleteMatch from "./DeleteMatch";
import GameCard from "./GameCard";
import GameLayout from "./GameLayout";
import LoveTalkStart from "./loveTalk/LoveTalkStart";
import MatchPreview from "./MatchPreview";
import MatchRoom from "./MatchRoom";
import PlayHistory, { PlayRecords } from "./PlayHistory";

const featured = gameById.get("ludo");
const playable = games.filter(game => game.playable).map(game => game.id);
const PAGE = 5;
const MOST = 100;   // the largest page the API serves
const recommended = { id: "recommended-games", title: "Recommended games", icon: "star", tone: "lilac",
  examples: [["would-you-rather", "A light conversation starter", 2]] };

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

export default function PlayTogether({ accountId, matchId, onOpenMatch, companions, companion, profileName, gameSpeed, onGameSpeed, loading, error, onRetry,
  onReturnToChat, requestedGame = null, onRequestHandled = () => {} }) {
  const [setup, setSetup] = useState(null);
  const [preview, setPreview] = useState(null);
  const [loveTalk, setLoveTalk] = useState(null);   // Love Talk's mode screen: { mode } to start with, or null
  const [library, setLibrary] = useState({ status: "loading" });
  const [libraryLoad, setLibraryLoad] = useState(0);
  const [removing, setRemoving] = useState(null);   // the match being confirmed for deletion
  const [notice, setNotice] = useState("");
  const [catalogue, setCatalogue] = useState(null);
  const [catalogueError, setCatalogueError] = useState("");
  const [catalogueLoad, setCatalogueLoad] = useState(0);
  const [recordGame, setRecordGame] = useState(playable[0]);   // kept while a match is open
  const opened = useRef(null);
  const page = useRef(null);
  const wasMatch = useRef(false);
  const libraryPosition = useRef(0);
  const librarySignal = useRef(null);
  const wanted = useRef({ saved: PAGE, recent: PAGE });   // a longer list stays that long when it reloads
  const returnTo = useRef(null);
  const showingMatch = Boolean(preview || loveTalk || matchId);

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
    librarySignal.current = signal;
    const list = view => getMatches(accountId, view, { limit: wanted.current[view], signal });
    setLibrary(current => ({ ...current, status: "loading" }));
    Promise.all([Promise.all(playable.map(game => getGameStats(accountId, game, signal))),
      list("saved"), list("recent")]).then(([stats, saved, recent]) => {
      setLibrary({ status: "ready", stats, saved: saved.items, recent: recent.items,
        next: { saved: saved.next_cursor, recent: recent.next_cursor } });
    }).catch(failure => {
      if (failure.name !== "AbortError") setLibrary({ status: "error", error: gameFailure(failure) });
    });
    return () => controller.abort();
  }, [accountId, matchId, libraryLoad]);

  useEffect(() => {
    if (removing) return;
    returnTo.current?.focus();
    returnTo.current = null;
  }, [removing]);

  // A reload of the library aborts this too, since its cursor belongs to the old list.
  async function showMore(view) {
    const signal = librarySignal.current;
    const page = await getMatches(accountId, view, { limit: PAGE, cursor: library.next[view], signal });
    signal.throwIfAborted();
    wanted.current[view] = Math.min(MOST, wanted.current[view] + PAGE);
    setLibrary(current => ({ ...current, [view]: [...current[view], ...page.items],
      next: { ...current.next, [view]: page.next_cursor } }));
  }

  function askToDelete(match, opener) {
    returnTo.current = opener;
    setNotice("");
    setRemoving(match);
  }

  function deleted() {
    const { id, kind, list } = removing;
    returnTo.current = document.getElementById(list);
    setRemoving(null);
    setNotice("Match deleted.");
    setLibrary(current => ({ ...current, [kind]: current[kind]?.filter(item => item.id !== id) }));
    setLibraryLoad(value => value + 1);
  }

  function remember() {
    if (!showingMatch) libraryPosition.current = page.current.scrollTop;
  }

  function openPicker(game, players = game.players[0]) {
    remember();
    if (game.opens === "love-talk") {
      setLoveTalk({ mode: null });
      return;
    }
    if (game.playable && catalogueError) {
      setCatalogueError("");
      setCatalogueLoad(value => value + 1);
    }
    setSetup({ game, players, keys: companion ? [companion.key] : [] });
  }

  // From a finished quiz or Truth or Dare: the same companions (and quiz settings), ready to change. Love Talk
  // has no companions to choose, so it goes back to its mode screen with the mode it had.
  function setUpAgain({ game: id = "quiz-battle", keys, quiz, wouldYouRather, twentyQuestions, loveTalk: love, focus }) {
    const game = gameById.get(id);
    onOpenMatch(null);
    if (game.opens === "love-talk") {
      setLoveTalk({ mode: love?.mode ?? null });
      return;
    }
    setSetup({ game, players: keys.length + 1, keys, quiz, wouldYouRather, twentyQuestions, focus });
  }

  function openMatch(id, match = null, options = {}) {
    remember();
    opened.current = match;
    setSetup(null);
    setPreview(null);
    setLoveTalk(null);
    onOpenMatch(id, options);
  }

  // A link from Home (`?game=<id>`) opens that game's setup, or Love Talk's mode screen, and nothing more: no match
  // exists until the user starts one there. An unknown ID is ignored, and either way the address loses it.
  useEffect(() => {
    if (!requestedGame || matchId) return;
    onRequestHandled();
    const game = gameById.get(requestedGame);
    if (game?.playable) openPicker(game);
  }, [requestedGame]);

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
    content = <MatchRoom key={matchId} accountId={accountId} matchId={matchId}
      initial={opened.current?.id === matchId ? opened.current : null} companions={companions}
      catalogue={catalogue} profileName={profileName} speed={gameSpeed} onSpeed={onGameSpeed} onExit={() => onOpenMatch(null)} onOpenMatch={openMatch}
      onSetUp={setUpAgain}/>;
  } else if (loveTalk) {
    content = <LoveTalkStart partner={partnerOf(companions)} profileName={profileName} loading={loading} error={error}
      initialMode={modeOf(loveTalk.mode)?.key ?? null} onRetry={onRetry} onBack={() => setLoveTalk(null)} onStart={startMatch}/>;
  } else if (preview) {
    content = <MatchPreview match={preview} companions={companions} profileName={profileName}
      onEdit={() => setSetup(preview)} onBack={() => setPreview(null)}/>;
  } else {
    content = <>
      <p className="sr-only" role="status">{notice}</p>
      <header className="play-heading">
        <div><h1>Play Together</h1><p>Unwind with a game and a companion of your choice.</p></div>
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
        <div className="game-section-heading"><h2 id="game-library-heading">All games</h2><p>Every game is ready to play.</p></div>
        <div className="game-grid">{games.map(game => <GameCard key={game.id} game={game} onPlay={openPicker}/>)}</div>
      </section>
      <PlayRecords games={playable} chosen={recordGame} onChoose={setRecordGame} library={library} companions={companions}
        onRetry={() => setLibraryLoad(value => value + 1)}/>
      <div className="game-preview-sections">
        <PlayHistory kind="recent" library={library} catalogue={catalogue} companions={companions} onOpen={openMatch} onMore={showMore} onDelete={askToDelete}/>
        <Recommended onPlay={openPicker}/>
        <PlayHistory kind="saved" library={library} catalogue={catalogue} companions={companions} onOpen={openMatch} onMore={showMore} onDelete={askToDelete}/>
      </div>
    </>;
  }

  return <GameLayout pageRef={page}>
    {content}
    {removing && <DeleteMatch accountId={accountId} match={removing} onClose={() => setRemoving(null)} onDeleted={deleted}/>}
    {setup && <CompanionPicker setup={setup} companions={companions} loading={loading} error={error} onRetry={onRetry}
      onClose={() => setSetup(null)} onPreview={showPreview} catalogue={catalogue?.find(game => game.key === setup.game.id) ?? null} catalogueError={catalogueError}
      onRetryCatalogue={() => { setCatalogueError(""); setCatalogueLoad(value => value + 1); }} onStart={startMatch}/>}
  </GameLayout>;
}
