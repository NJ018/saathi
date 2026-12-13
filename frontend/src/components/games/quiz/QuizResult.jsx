import { useEffect, useRef } from "react";
import { ordinal } from "../../../lib/games/ludo";
import { averageTime, letter, optionText, pointsText, resultTitle } from "../../../lib/games/quiz";
import { Icon, Portrait } from "../../Ui";

// The end of a quiz: places (equal scores share one), each player's numbers, what to do next,
// and every question with its answer. All of it comes from the server's final standings.
export default function QuizResult({ match, players, busy, onRematch, onChangeCategory, onChangeCompanions, onExit }) {
  const title = useRef(null);
  const { position } = match;
  const finished = match.status === "completed";
  const order = [...position.seats].sort((a, b) => a.rank - b.rank || a.seat - b.seat);
  const mine = position.seats[0];

  useEffect(() => { title.current?.focus({ preventScroll: true }); }, []);

  return <section className="game-dice-panel ludo-result quiz-result" aria-labelledby="quiz-result-title">
    <div>
      <h2 id="quiz-result-title" ref={title} tabIndex={-1}>{resultTitle(match, players)}</h2>
      <p>{finished
        ? `You answered ${mine.right} of ${position.length} right${mine.best > 1 ? `, with a best run of ${mine.best}` : ""}.`
        : "Quizzes that end early don’t count as a win or a loss."}</p>
    </div>
    {finished && <ol className="ludo-ranking quiz-ranking" aria-label="Final scores">
      {order.map(seat => {
        const player = players[seat.seat];
        return <li key={seat.seat} className={`quiz-${player.colour}`}>
          <span className="ludo-place">{ordinal(seat.rank)}</span>
          {player.image ? <Portrait image={player.image}/> : <span className="table-seat-avatar"><Icon name="user" size={17}/></span>}
          <div>
            <strong>{player.name}{seat.seat === 0 && " (you)"}</strong>
            <small>{pointsText(seat.points)} · {seat.right} right · best run {seat.best} · {averageTime(seat.average_ms)} a question</small>
          </div>
        </li>;
      })}
    </ol>}
    <div className="game-result-actions">
      <button className="button primary game-primary" onClick={onRematch} disabled={busy}>Play again</button>
      <button className="button soft" onClick={onChangeCategory} disabled={busy}>Change category</button>
      <button className="button soft" onClick={onChangeCompanions} disabled={busy}>Change companions</button>
      <button className="button soft" onClick={onExit}>Back to games</button>
    </div>
    {position.review?.length > 0 && <details className="quiz-review">
      <summary>Review the questions</summary>
      <ol>{position.review.map(item => {
        const given = item.answers[0];
        return <li key={item.number}>
          <p className="quiz-review-question">{item.text}</p>
          <p>Answer: <strong>{letter(item.answer)}. {optionText(item, item.answer)}</strong></p>
          <p className="quiz-review-mine" data-correct={String(given.correct)}>
            {given.correct ? "You got it right." : given.option ? `You chose ${letter(given.option)}. ${optionText(item, given.option)}` : "You didn’t answer in time."}
          </p>
        </li>;
      })}</ol>
    </details>}
  </section>;
}
