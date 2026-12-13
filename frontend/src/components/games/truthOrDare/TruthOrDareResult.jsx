import { useEffect, useRef } from "react";
import { joinNames } from "../../../lib/games/ludo";
import { countsText, durationText } from "../../../lib/games/truthOrDare";

// The end of a game: what was played, with nobody ranked, and what to do next. The conversation
// itself isn't kept once a game ends, so there is nothing to look back through.
export default function TruthOrDareResult({ match, players, busy, onRematch, onChangeCompanions, onExit }) {
  const title = useRef(null);
  const { position } = match;
  const finished = match.status === "completed";
  const names = joinNames(players.slice(1).map(player => player.name));
  const turns = position.counts.turns;
  const duration = durationText(position.duration_s);

  useEffect(() => { title.current?.focus({ preventScroll: true }); }, []);

  return <section className="game-dice-panel ludo-result tod-result" aria-labelledby="tod-result-title">
    <div>
      <h2 id="tod-result-title" ref={title} tabIndex={-1}>{finished ? "Thanks for playing" : "Game ended early"}</h2>
      <p>{turns
        ? `${turns === 1 ? "One turn" : `${turns} turns`} with ${names}: ${countsText(position.counts)}${duration ? `, in ${duration}` : ""}.`
        : `No turns were played with ${names}.`}</p>
      <p className="tod-result-note">Nobody wins Truth or Dare. What was said isn’t kept once a game ends, only these counts.</p>
    </div>
    <div className="game-result-actions">
      <button className="button primary game-primary" onClick={onRematch} disabled={busy}>Play again</button>
      <button className="button soft" onClick={onChangeCompanions} disabled={busy}>Change companions</button>
      <button className="button soft" onClick={onExit}>Back to games</button>
    </div>
  </section>;
}
