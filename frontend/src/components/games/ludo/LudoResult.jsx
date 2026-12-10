import { ordinal, resultTitle } from "../../../lib/games/ludo";
import { Icon, Portrait } from "../../Ui";

export default function LudoResult({ match, players, busy, onRematch, onExit }) {
  const { ranking, stats } = match.position;
  return <section className="game-dice-panel ludo-result" aria-labelledby="ludo-result-title">
    <div className="ttt-result">
      <span className="game-result-trophy"><Icon name="trophy" size={24}/></span>
      <div role="status"><h2 id="ludo-result-title">{resultTitle(match, players)}</h2></div>
      <p>{match.outcome === "win" ? "All four tokens home first. Nicely played." : "Everyone’s luck turns. Go again?"}</p>
    </div>
    <ol className="ludo-ranking" aria-label="Final places">
      {ranking.map((seat, index) => {
        const player = players[seat];
        const { sixes, captures, lost } = stats[seat];
        return <li key={seat} className={`ludo-${player.colour}`}>
          <span className="ludo-place">{ordinal(index + 1)}</span>
          {player.image ? <Portrait image={player.image}/> : <span className="table-seat-avatar"><Icon name="user" size={17}/></span>}
          <div><strong>{player.name}{seat === 0 && " (you)"}</strong>
            <small>{`${sixes} ${sixes === 1 ? "six" : "sixes"} · ${captures} captured · ${lost} lost`}</small></div>
        </li>;
      })}
    </ol>
    <div className="game-result-actions">
      <button className="button primary game-primary" onClick={onRematch} disabled={busy}>Rematch</button>
      <button className="button soft" onClick={onExit}>Back to games</button>
    </div>
  </section>;
}
