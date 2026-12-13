import { useEffect, useRef } from "react";
import { joinNames } from "../../../lib/games/ludo";
import { durationText } from "../../../lib/games/truthOrDare";
import { agreementText, playedText } from "../../../lib/games/wouldYouRather";

// The end of a game: what was played and how the choices fell, with nobody ranked or scored, and what to
// do next. The questions, choices and conversation aren't kept once a game ends, so there is nothing to
// look back through.
export default function WouldYouRatherResult({ match, players, busy, onRematch, onChangeCompanions, onExit }) {
  const title = useRef(null);
  const { position } = match;
  const finished = match.status === "completed";
  const names = joinNames(players.slice(1).map(player => player.name));
  const { rounds } = position.counts;
  const duration = durationText(position.duration_s);
  const agreement = agreementText(position.counts);

  useEffect(() => { title.current?.focus({ preventScroll: true }); }, []);

  return <section className="game-dice-panel ludo-result tod-result wyr-result-panel" aria-labelledby="wyr-result-title">
    <div>
      <h2 id="wyr-result-title" ref={title} tabIndex={-1}>{finished ? "Thanks for playing" : "Game ended early"}</h2>
      <p>{rounds
        ? `${rounds === 1 ? "One question" : `${rounds} questions`} with ${names}: ${playedText(position.counts)}${duration ? `, in ${duration}` : ""}.`
        : `No questions were played with ${names}.`}</p>
      {agreement && <p>{agreement}</p>}
      <p className="tod-result-note">There are no right answers and no winners: agreeing or not is just how the choices fell.
        What was chosen and said isn’t kept once a game ends, only these counts.</p>
    </div>
    <div className="game-result-actions">
      <button className="button primary game-primary" onClick={onRematch} disabled={busy}>Play again</button>
      <button className="button soft" onClick={onChangeCompanions} disabled={busy}>Change companions</button>
      <button className="button soft" onClick={onExit}>Back to games</button>
    </div>
  </section>;
}
