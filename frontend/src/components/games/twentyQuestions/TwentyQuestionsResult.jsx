import { useEffect, useRef } from "react";
import { joinNames } from "../../../lib/games/ludo";
import { durationText } from "../../../lib/games/truthOrDare";
import { nameOf, resultFacts, resultTitle } from "../../../lib/games/twentyQuestions";

// The end of a game: solved or not, the answer, and how the team got there, with nobody ranked. The
// questions, guesses and conversation aren't kept once a game ends, nor a secret of the user's own, so a
// game reopened later shows only these counts.
export default function TwentyQuestionsResult({ result, answer, position, players, match, busy, onRematch, onChangeCompanions,
  onChangeMode, onExit }) {
  const title = useRef(null);
  const { title: heading, detail } = resultTitle(result, players);
  const names = joinNames(players.slice(1).map(player => player.name));
  const duration = durationText(position.duration_s);
  const wrong = result.guesses.filter(guess => !guess.correct && guess.text);
  const solver = result.solved_by == null ? "" : nameOf(players, result.solved_by);

  useEffect(() => { title.current?.focus({ preventScroll: true }); }, []);

  return <section className="game-dice-panel ludo-result tod-result tq-result" aria-labelledby="tq-result-title">
    <div>
      <h2 id="tq-result-title" ref={title} tabIndex={-1}>{heading}</h2>
      {detail && <p>{detail}</p>}
      <p className="tq-result-answer">{answer
        ? <>The answer was <strong>{answer}</strong>.</>
        : "The secret isn’t kept once a game ends."}</p>
      <dl className="tq-result-facts">
        {solver && <div><dt>Solved by</dt><dd>{solver}</dd></div>}
        {resultFacts(result, position).map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}
      </dl>
      {wrong.length > 0 && <p>Wrong guesses: {wrong.map(guess => `${guess.text} (${nameOf(players, guess.seat)})`).join(", ")}.</p>}
      <p>Played with {names}{duration ? `, in ${duration}` : ""}.</p>
      <p className="tod-result-note">Everyone guessing plays as one team, so nobody wins or loses against anyone.
        {match.status === "completed" ? " What was asked and said isn’t kept, only these counts." : ""}</p>
    </div>
    <div className="game-result-actions">
      <button className="button primary game-primary" onClick={onRematch} disabled={busy}>Play again</button>
      <button className="button soft" onClick={onChangeCompanions} disabled={busy}>Change companions</button>
      <button className="button soft" onClick={onChangeMode} disabled={busy}>Change mode</button>
      <button className="button soft" onClick={onExit} disabled={busy}>Back to games</button>
    </div>
  </section>;
}
