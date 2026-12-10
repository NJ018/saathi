import { resultText } from "../../../lib/games/chess";
import { Icon } from "../../Ui";

export default function ChessResult({ match, name, busy, onRematch, onSave, onExit }) {
  const ended = match.status === "abandoned";
  const { title, detail } = ended
    ? { title: "Match ended early", detail: "Matches that end early don’t count as a win or a loss." }
    : resultText(match, name);
  return <section className="game-dice-panel ludo-result chess-result" aria-label="Result">
    <div className="ttt-result">
      {!ended && <span className="game-result-trophy"><Icon name={match.outcome === "draw" ? "people" : "trophy"} size={24}/></span>}
      <div role="status"><h2>{title}</h2><p>{detail}</p></div>
      <div className="game-result-actions">
        <button className="button primary game-primary" onClick={onRematch} disabled={busy}>{ended ? "Play again" : "Rematch"}</button>
        <button className="button soft" onClick={onSave} disabled={busy}>Save game (PGN)</button>
        <button className="button soft" onClick={onExit}>Back to games</button>
      </div>
    </div>
  </section>;
}
