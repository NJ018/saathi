import { gameById } from "../../lib/games";
import { levelLabel, percent, summaryStatus } from "../../lib/games/tictactoe";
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

// Counts come from the server and include only completed matches; abandoned ones are shown separately.
export function PlayRecord({ library, companions, onRetry }) {
  const { status, stats } = library;
  const favourite = companions.find(companion => companion.key === stats?.favourite_companion);
  return <section className="play-record" aria-labelledby="play-record-title" aria-busy={status === "loading"}>
    <div className="play-record-heading">
      <span className="game-section-icon"><Icon name="trophy" size={20}/></span>
      <h2 id="play-record-title">Your Tic-Tac-Toe record</h2>
    </div>
    {status === "loading" && !stats && <p role="status">Loading your games…</p>}
    {status === "error" && <p role="alert">{library.error} <button className="text-button" onClick={onRetry}>Try again</button></p>}
    {stats && status !== "error" && (stats.completed
      ? <>
        <dl className="play-record-stats">
          <div><dt>Played</dt><dd>{stats.completed}</dd></div>
          <div><dt>Won</dt><dd>{stats.wins}</dd></div>
          <div><dt>Lost</dt><dd>{stats.losses}</dd></div>
          <div><dt>Drawn</dt><dd>{stats.draws}</dd></div>
          <div><dt>Win rate</dt><dd>{percent(stats.win_rate)}</dd></div>
        </dl>
        <p className="play-record-note">
          {favourite && <>Most played with <strong>{favourite.name}</strong>. </>}
          {stats.abandoned > 0 && `${stats.abandoned} ended early and ${stats.abandoned === 1 ? "isn’t" : "aren’t"} counted.`}
        </p>
      </>
      : <p className="play-record-note">No finished matches yet. Your wins, losses and draws will show here after your first game.</p>)}
  </section>;
}

export default function PlayHistory({ kind, library, companions, onOpen }) {
  const section = SECTIONS[kind];
  const items = library[kind] ?? [];
  const game = gameById.get("tic-tac-toe");
  return <section className={`game-preview-section game-tone-${section.tone}`} aria-labelledby={section.id} aria-busy={library.status === "loading"}>
    <header><span className="game-section-icon"><Icon name={section.icon} size={20}/></span></header>
    <h2 id={section.id}>{section.title}</h2>
    {library.status === "loading" && !items.length && <p className="play-history-empty">Loading…</p>}
    {library.status === "error" && <p className="play-history-empty">Couldn’t load these matches.</p>}
    {library.status === "ready" && !items.length && <p className="play-history-empty">{section.empty}</p>}
    {items.length > 0 && <ul>{items.map(item => {
      const name = companions.find(companion => companion.key === item.companion)?.name ?? "A companion";
      const status = summaryStatus(item, name);
      const label = kind === "saved" ? `Resume ${game.name} with ${name}, ${status}` : `Open ${game.name} with ${name}, ${status}`;
      return <li key={item.id}><button onClick={() => onOpen(item.id)} aria-label={label}>
        <MiniBoard board={item.position.board}/>
        <span><strong>{game.name} with {name}</strong><small>{status} · {levelLabel(library.levels, item.difficulty)}</small></span>
        <Icon name="arrow" size={15}/>
      </button></li>;
    })}</ul>}
  </section>;
}
