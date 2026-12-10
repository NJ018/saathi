import { Icon } from "../Ui";

const pips = {
  1: [4], 2: [0, 8], 3: [0, 4, 8], 4: [0, 2, 6, 8], 5: [0, 2, 4, 6, 8], 6: [0, 2, 3, 5, 6, 8],
};

// One player's own die, showing only what the server has rolled (`face`, or none yet). The faces that
// flicker past while it spins come from the stylesheet. With `onRoll` it is the user's: a button.
export default function GameDie({ name, face, rolling, landed, ready, onRoll }) {
  const motion = rolling ? " game-die-rolling" : landed ? " game-die-landed" : "";
  const die = <span className={`game-die${motion}`} data-face={face ?? undefined} aria-hidden="true">
    {Array.from({ length: 9 }, (_, index) => <i className={`game-pip${pips[face]?.includes(index) ? " game-pip-visible" : ""}`} key={index}/>)}
  </span>;
  const showing = rolling ? ", rolling" : face ? `, showing ${face}` : ", not rolled yet";
  if (!onRoll) return <span className="seat-die" role="img" aria-label={`${name}’s die${showing}`}>{die}</span>;
  return <button type="button" className="seat-die" disabled={!ready} onClick={onRoll} aria-label={ready ? "Roll dice" : `Your die${showing}`}>{die}</button>;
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
