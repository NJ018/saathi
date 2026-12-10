import { useId } from "react";
import { Icon, Portrait } from "../Ui";

export default function GameTable({ board, controls, conversation, boardTitle = "At your table" }) {
  const titleId = useId();
  return <div className="game-table-layout">
    <section className="game-board-panel" aria-labelledby={titleId}>
      <h2 id={titleId} className="sr-only">{boardTitle}</h2>
      {board}
    </section>
    {controls && <div className="game-table-controls">{controls}</div>}
    <div className="game-table-conversation">{conversation}</div>
  </div>;
}

// `renderDie` draws a player's own die in their seat.
export function TableSeats({ colours, players, active, renderDie }) {
  return <ul className="table-seats" aria-label="Players">
    {colours.map(colour => {
      const player = players.find(entry => entry.colour === colour);
      const hasTurn = player && player.key === active;
      return <li key={colour} className={`table-seat ludo-${colour}${player ? "" : " table-seat-empty"}`} aria-current={hasTurn ? "true" : undefined} aria-hidden={!player}>
        {player?.image ? <Portrait image={player.image}/> : <span className="table-seat-avatar"><Icon name={player ? "user" : "people"} size={19}/></span>}
        <div className="table-seat-name">
          <strong>{player?.name ?? "Open seat"}</strong>
          <span><i/>{colour}{player?.key === "you" && " · You"}</span>
          {player?.note && <small>{player.note}</small>}
          {player?.whereabouts && <span className="sr-only">{player.whereabouts}</span>}
        </div>
        {player && renderDie?.(player)}
        {hasTurn && <span className="table-turn-tag">{player.key === "you" ? "Your turn" : "On turn"}</span>}
      </li>;
    })}
  </ul>;
}
