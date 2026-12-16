import { useEffect, useRef } from "react";
import { durationText } from "../../../lib/games/truthOrDare";
import { COMPANION, YOU, nameOf, resultFacts, resultTitle } from "../../../lib/games/twentyQuestions";

// The end of a game: who guessed first, or a draw, both secrets, and how each player got there. The
// questions, guesses and conversation aren't kept once a game ends, nor a secret of the user's own, so a
// game reopened later shows only these counts and the companion's secret.
export default function TwentyQuestionsResult({ result, answers, position, players, match, busy, onRematch, onChangeCompanion, onExit }) {
  const title = useRef(null);
  const { title: heading, detail } = resultTitle(result, players);
  const name = nameOf(players, COMPANION);
  const duration = durationText(position.duration_s);
  const missed = seat => result.guesses.filter(guess => guess.seat === seat && !guess.correct && guess.text).map(guess => guess.text);
  const facts = resultFacts(result);

  useEffect(() => { title.current?.focus({ preventScroll: true }); }, []);

  return <section className="game-dice-panel ludo-result tod-result tq-result" data-outcome={result.outcome} aria-labelledby="tq-result-title">
    <div>
      <h2 id="tq-result-title" ref={title} tabIndex={-1}>{heading}</h2>
      {detail && <p>{detail}</p>}
      {result.winning_guess && <p>The winning guess: <strong>{result.winning_guess}</strong>.</p>}
      <dl className="tq-result-secrets">
        <div><dt>Your secret</dt><dd>{answers[YOU] ?? <small>Not kept once the game ends</small>}</dd></div>
        <div><dt>{name}’s secret</dt><dd>{answers[COMPANION] ?? <small>None was drawn</small>}</dd></div>
      </dl>
      <table className="tq-result-facts">
        <caption className="sr-only">How each of you played</caption>
        <thead><tr><td/><th scope="col">You</th><th scope="col">{name}</th></tr></thead>
        <tbody>{facts.map(fact => <tr key={fact.label}><th scope="row">{fact.label}</th>
          {fact.values.map((value, seat) => <td key={seat}>{value}</td>)}</tr>)}</tbody>
      </table>
      {[YOU, COMPANION].map(seat => missed(seat).length > 0 && <p key={seat}>
        {seat === YOU ? "Your" : `${name}’s`} wrong guesses: {missed(seat).join(", ")}.</p>)}
      {duration && <p>Played in {duration}.</p>}
      <p className="tod-result-note">Every game is a fresh pair of secrets, so there’s always a next round.
        {match.status === "completed" ? " What was asked and said isn’t kept, only these counts." : ""}</p>
    </div>
    <div className="game-result-actions">
      <button className="button primary game-primary" onClick={onRematch} disabled={busy}>Play again</button>
      <button className="button soft" onClick={onChangeCompanion} disabled={busy}>Change companion</button>
      <button className="button soft" onClick={onExit} disabled={busy}>Back to Play Together</button>
    </div>
  </section>;
}
