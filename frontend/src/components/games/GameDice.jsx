import { Icon } from "../Ui";

const pips = {
  1: [4], 2: [0, 8], 3: [0, 4, 8], 4: [0, 2, 6, 8], 5: [0, 2, 4, 6, 8], 6: [0, 2, 3, 5, 6, 8],
};

export default function GameDice({ face, phase, player, onRoll, onMove, onResult }) {
  const rolling = phase === "rolling";
  const visibleFace = face ?? 1;
  return <section className={`game-dice-panel ludo-${player.colour}`} aria-labelledby="game-dice-title">
    <div className="game-panel-heading"><h2 id="game-dice-title">The roll</h2><span className="table-current-color"><i/>{player.key === "you" ? "Your turn" : `${player.name}’s turn`}</span></div>
    <div className="game-dice-main">
      <div className="game-die-stage" aria-hidden="true"><div className={`game-die${rolling ? " game-die-rolling" : ""}`} data-face={visibleFace}>
        {Array.from({ length: 9 }, (_, index) => <i className={pips[visibleFace].includes(index) ? "game-pip game-pip-visible" : "game-pip"} key={index}/>)}
      </div></div>
      <div className="game-dice-detail">
        <p className="game-dice-status" role="status">{rolling ? "Rolling the dice…" : phase === "move" ? `Sample roll: ${face}` : phase === "complete" ? "Demo moves complete" : "Ready to roll"}</p>
        <p>{phase === "move" ? "Select the highlighted token to see it move." : phase === "complete" ? "You can open a sample result from this table." : "Each roll reveals a scripted move."}</p>
      </div>
    </div>
    <div className="game-dice-actions">
      {phase === "move" ? <button className="button primary game-primary" onClick={onMove}>Move token <Icon name="arrow" size={16}/></button> :
        <button className="button primary game-primary" onClick={onRoll} disabled={phase !== "ready"}>Roll preview</button>}
      <button className="text-button" onClick={onResult}>Preview result</button>
    </div>
  </section>;
}
