import { useEffect, useRef, useState } from "react";
import { gameById } from "../../lib/games";
import { loveTalkSummary } from "../../lib/games/loveTalk";
import { joinNames, ludoSummary } from "../../lib/games/ludo";
import { quizSummary } from "../../lib/games/quiz";
import { truthSummary } from "../../lib/games/truthOrDare";
import { mysterySummary } from "../../lib/games/twentyQuestions";
import { choiceSummary } from "../../lib/games/wouldYouRather";
import { levelLabel, percent, summaryStatus } from "../../lib/games/tictactoe";
import { formatChatTimestamp } from "../../lib/state";
import { Icon } from "../Ui";

const SECTIONS = {
  recent: { id: "recent-games", title: "Recently played", icon: "clock", tone: "peach",
    empty: "Finished matches appear here." },
  saved: { id: "saved-matches", title: "Saved matches", icon: "bookmark", tone: "sage",
    empty: "Matches you pause or leave unfinished appear here." },
};

function MiniBoard({ board }) {
  return <span className="ttt-mini" aria-hidden="true">
    {board.map((mark, index) => <i key={index} className={mark ? `ttt-mark-${mark.toLowerCase()}` : undefined}>{mark}</i>)}
  </span>;
}

// One game's record at a time. Every game's stats load together, so choosing another shows it at once, and one
// error stands for all of them.
export function PlayRecords({ games, chosen, onChoose, library, companions, onRetry }) {
  const game = gameById.get(chosen);
  return <section className="play-record play-record-panel" aria-labelledby="play-record-title" aria-busy={library.status === "loading"}>
    <div className="play-record-heading">
      <span className="game-section-icon"><Icon name="trophy" size={20}/></span>
      <h2 id="play-record-title">Your game record</h2>
      <label className="play-record-picker">Game
        <select value={chosen} onChange={event => onChoose(event.target.value)}>
          {games.map(id => <option key={id} value={id}>{gameById.get(id).name}</option>)}
        </select>
      </label>
    </div>
    {library.status === "error"
      ? <p role="alert">{library.error} <button className="text-button" onClick={onRetry}>Try again</button></p>
      : <PlayRecord game={game} stats={library.stats?.[games.indexOf(chosen)]} companions={companions}/>}
  </section>;
}

// Counts come from the server and include only completed matches; abandoned ones are shown separately.
function PlayRecord({ game, stats, companions }) {
  const favourite = companions.find(companion => companion.key === stats?.favourite_companion);
  const ranked = game.id === "ludo";
  const unscored = ["truth-or-dare", "would-you-rather", "love-talk"].includes(game.id);
  if (!stats) return <p role="status">Loading your games…</p>;
  // An empty record keeps the shape of a full one, a row and a note, so switching games barely moves the page.
  if (!stats.completed) return <>
    <p className="play-record-empty">No finished {unscored ? "games" : "matches"} yet</p>
    <p className="play-record-note">{unscored ? `Nobody wins ${game.name}, so this will count the games you finish.`
      : `Your ${ranked ? "wins and losses" : "wins, losses and draws"} will show here after your first game.`}</p>
  </>;
  if (unscored) return <>
    <dl className="play-record-stats"><div><dt>Played</dt><dd>{stats.completed}</dd></div></dl>
    <p className="play-record-note">Nobody wins {game.name}, so this counts the games you finished.
      {favourite && <> Most played with <strong>{favourite.name}</strong>.</>}</p>
  </>;
  return <>
    <dl className="play-record-stats">
      <div><dt>Played</dt><dd>{stats.completed}</dd></div>
      <div><dt>Won</dt><dd>{stats.wins}</dd></div>
      <div><dt>Lost</dt><dd>{stats.losses}</dd></div>
      {!ranked && <div><dt>Drawn</dt><dd>{stats.draws}</dd></div>}
      <div><dt>Win rate</dt><dd>{percent(stats.win_rate)}</dd></div>
    </dl>
    <p className="play-record-note">
      {ranked && "First place counts as a win. "}
      {game.id === "quiz-battle" && "Sharing first place counts as a draw. "}
      {game.id === "20-questions" && "Guessing your companion’s secret first is a win. "}
      {favourite && <>Most played with <strong>{favourite.name}</strong>. </>}
      {stats.abandoned > 0 && `${stats.abandoned} ended early and ${stats.abandoned === 1 ? "isn’t" : "aren’t"} counted.`}
    </p>
  </>;
}

function afterDeleting(kind, item) {
  if (kind === "saved") return "You won’t be able to resume it.";
  return item.status === "completed" ? "It leaves your history and no longer counts in your record." : "It leaves your history.";
}

export default function PlayHistory({ kind, library, catalogue, companions, onOpen, onMore, onDelete }) {
  const [more, setMore] = useState({ busy: false, error: "" });
  const list = useRef(null);
  const focusFrom = useRef(null);
  const section = SECTIONS[kind];
  const items = library[kind] ?? [];

  // Show more goes away with the last page, so focus moves to the first match it added.
  useEffect(() => {
    if (focusFrom.current == null || items.length <= focusFrom.current) return;
    list.current.children[focusFrom.current].querySelector("button").focus();
    focusFrom.current = null;
  }, [items.length]);

  async function showMore() {
    if (more.busy) return;
    focusFrom.current = items.length;
    setMore({ busy: true, error: "" });
    try {
      await onMore(kind);
      setMore({ busy: false, error: "" });
    } catch (failure) {
      focusFrom.current = null;
      setMore({ busy: false, error: failure.name === "AbortError" ? "" : "Couldn’t load more matches. Try again." });
    }
  }

  const nameOf = key => companions.find(companion => companion.key === key)?.name ?? "A companion";
  return <section className={`game-preview-section game-tone-${section.tone}`} aria-labelledby={section.id} aria-busy={library.status === "loading"}>
    <header><span className="game-section-icon"><Icon name={section.icon} size={20}/></span></header>
    <h2 id={section.id} tabIndex={-1}>{section.title}</h2>
    {library.status === "loading" && !items.length && <p className="play-history-empty">Loading…</p>}
    {library.status === "error" && <p className="play-history-empty">Couldn’t load these matches.</p>}
    {library.status === "ready" && !items.length && <p className="play-history-empty">{section.empty}</p>}
    {items.length > 0 && <ul ref={list}>{items.map(item => {
      const game = gameById.get(item.game);
      const ludo = item.game === "ludo";
      const quiz = item.game === "quiz-battle";
      // Games played in conversation say where they got to and what was played.
      const unscored = item.game === "truth-or-dare" ? truthSummary(item) : item.game === "would-you-rather" ? choiceSummary(item)
        : item.game === "20-questions" ? mysterySummary(item, nameOf) : item.game === "love-talk" ? loveTalkSummary(item) : null;
      const name = ludo || quiz || unscored ? joinNames(item.companions.map(nameOf)) : nameOf(item.companion);
      const status = unscored ? unscored.status : quiz ? quizSummary(item, nameOf) : ludo ? ludoSummary(item, nameOf) : summaryStatus(item, name);
      const levels = catalogue?.find(entry => entry.key === item.game)?.levels;
      const title = `${game.name} with ${name}`;
      // A quiz has no difficulty, so its category takes that place; unscored games show what was played.
      const kindOf = unscored ? unscored.played : quiz ? item.position.category_name : levelLabel(levels, item.difficulty);
      const detail = `${status} · ${kindOf} · ${formatChatTimestamp(item.updated_at, { dayOnly: true })}`;
      const label = kind === "saved" ? `Resume ${title}, ${status}` : `Open ${title}, ${status}`;
      return <li className="play-history-row" key={item.id}><button onClick={() => onOpen(item.id)} aria-label={label}>
        {item.position.board ? <MiniBoard board={item.position.board}/> : <span className={`${item.game}-mini`} aria-hidden="true"/>}
        <span><strong>{title}</strong><small id={`match-${item.id}`}>{detail}</small></span>
        <Icon name="arrow" size={15}/>
      </button><button className="play-history-delete" aria-label={`Delete ${title}`} aria-describedby={`match-${item.id}`}
        onClick={event => onDelete({ id: item.id, kind, name: title, detail, consequence: afterDeleting(kind, item), list: section.id }, event.currentTarget)}>
        <Icon name="trash" size={16}/></button></li>;
    })}</ul>}
    {library.next?.[kind] && <button className="text-button play-history-more" aria-label={`Show more ${section.title.toLowerCase()}`}
      aria-disabled={more.busy} onClick={showMore}>{more.busy ? "Loading…" : "Show more"}</button>}
    {more.error && <p className="play-history-empty" role="alert">{more.error}</p>}
  </section>;
}
