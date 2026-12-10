import { Icon } from "../Ui";

const pips = {
  1: [4], 2: [0, 8], 3: [0, 4, 8], 4: [0, 2, 6, 8], 5: [0, 2, 4, 6, 8], 6: [0, 2, 3, 5, 6, 8],
};

// Shows a die the server has rolled. `rolling` only animates it while the result is on its way.
export default function GameDice({ face, rolling, colour, turn, title, detail, children }) {
  const visibleFace = face ?? 1;
  return <section className={`game-dice-panel ludo-${colour}`} aria-labelledby="game-dice-title">
    <div className="game-panel-heading"><h2 id="game-dice-title">The roll</h2><span className="table-current-color"><i/>{turn}</span></div>
    <div className="game-dice-main">
      <div className="game-die-stage" aria-hidden="true"><div className={`game-die${rolling ? " game-die-rolling" : ""}`} data-face={visibleFace}>
        {Array.from({ length: 9 }, (_, index) => <i className={pips[visibleFace].includes(index) ? "game-pip game-pip-visible" : "game-pip"} key={index}/>)}
      </div></div>
      <div className="game-dice-detail" role="status">
        <p className="game-dice-status">{title}</p>
        {detail && <p>{detail}</p>}
      </div>
    </div>
    {children}
  </section>;
}

export function GameNotices({ notice, failure, busy }) {
  return <>
    {notice && <p className="ttt-notice">{notice}</p>}
    {failure && <div className="ttt-failure" role="alert"><p>{failure.text}</p>
      <button className="text-button" onClick={failure.retry} disabled={busy}>Try again</button></div>}
  </>;
}

export function GameLog({ lines }) {
  if (!lines.length) return null;
  return <section className="game-log" aria-labelledby="game-log-title">
    <h2 id="game-log-title"><Icon name="clock" size={13}/>Recent moves</h2>
    <ul>{lines.map(line => <li key={line.seq}>{line.text}</li>)}</ul>
  </section>;
}
