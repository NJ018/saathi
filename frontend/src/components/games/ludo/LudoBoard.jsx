import { boardCells, boardPosition, tokenCell, tokenLayout, yards, yardSlots } from "../../../lib/games/ludoBoard";
import { Icon } from "../../Ui";

function sameCell(a, b) { return b && a.row === b.row && a.col === b.col; }

// Draws the position it is given. `choices` are the user's tokens the server says can move.
export default function LudoBoard({ colours, tokens, choices = [], hintFor, aim, landed, moving, onAim, onMove }) {
  const target = aim == null ? null : { colour: colours[0], ...tokenCell(colours[0], aim) };
  const last = landed ? { colour: colours[landed.seat], ...tokenCell(colours[landed.seat], landed.progress) } : null;

  return <div className="ludo-board-frame">
    <div className="ludo-board" role="group" aria-label="Ludo board" data-board-size="15">
      <div className="ludo-grid" aria-hidden="true">
        {boardCells.map(cell => <span key={`${cell.row}:${cell.col}`} data-cell={`${cell.row}:${cell.col}`}
          className={`ludo-cell${cell.colour ? ` ludo-${cell.colour}` : ""}${sameCell(cell, target) ? ` ludo-destination ludo-${target.colour}` : ""}${sameCell(cell, last) ? ` ludo-landed ludo-${last.colour}` : ""}`}>
          {cell.start != null && <Icon className="ludo-start" name="arrow" style={{ rotate: `${cell.start * 90}deg` }}/>}
          {cell.safe && <Icon className="ludo-safe" name="star"/>}
        </span>)}
      </div>
      {yards.map(yard => <div className={`ludo-yard ludo-${yard.colour}${colours.includes(yard.colour) ? "" : " ludo-yard-empty"}`} style={boardPosition(yard)} key={yard.colour} aria-hidden="true"/>)}
      {yards.flatMap(yard => yardSlots(yard).map((position, index) => <span key={`${yard.colour}:${index}`} className={`ludo-slot ludo-${yard.colour}`} style={boardPosition(position)} aria-hidden="true"/>))}
      <div className="ludo-centre" aria-hidden="true"/>
      {tokenLayout(colours, tokens).map(({ seat, token, colour, centre, stacked }) => {
        const canMove = seat === 0 && choices.includes(token);
        const hopping = moving?.seat === seat && moving.token === token;
        return <button type="button" key={`${seat}:${token}`} style={boardPosition(centre)} data-token={`${colour}:${token}`}
          className={`ludo-token ludo-${colour}${stacked ? " ludo-token-stacked" : ""}${canMove ? " ludo-token-ready" : ""}${hopping ? " ludo-token-hopping" : ""}`}
          disabled={!canMove} aria-hidden={!canMove} aria-label={`Move token ${token + 1}, ${canMove ? hintFor(token) : "not now"}`}
          onClick={() => onMove(token)} onMouseEnter={() => onAim(token)} onMouseLeave={() => onAim(null)}
          onFocus={() => onAim(token)} onBlur={() => onAim(null)}>
          <span className="ludo-token-body"/><span className="ludo-token-top"/>
        </button>;
      })}
    </div>
  </div>;
}
