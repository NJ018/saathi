import { boardCells, boardPosition, cellCentre, yards, yardSlots } from "../../../lib/games/ludoBoard";
import { previewPositions } from "../../../lib/games/ludoPreview";
import { Icon } from "../../Ui";

function sameCell(a, b) { return b && a.row === b.row && a.col === b.col; }

export default function LudoBoard({ players, steps, movingColour, lastMove, onMove }) {
  const figures = players.map((player, index) => ({ ...player, ...previewPositions(player.colour, steps[index]) }));
  const moving = figures.find(figure => figure.colour === movingColour);
  const landed = lastMove ? previewPositions(lastMove.colour, lastMove.step).current : null;

  return <div className="ludo-board-frame">
    <div className="ludo-board" role="group" aria-label="15 by 15 Ludo board" data-board-size="15">
      <div className="ludo-grid" aria-hidden="true">
        {boardCells.map(cell => <span key={`${cell.row}:${cell.col}`} data-cell={`${cell.row}:${cell.col}`}
          className={`ludo-cell${cell.colour ? ` ludo-${cell.colour}` : ""}${sameCell(cell, moving?.next) ? ` ludo-destination ludo-${moving.colour}` : ""}${sameCell(cell, landed) ? ` ludo-landed ludo-${lastMove.colour}` : ""}`}>
          {cell.start != null && <Icon className="ludo-start" name="arrow" style={{ rotate: `${cell.start * 90}deg` }}/>}
          {cell.safe && <Icon className="ludo-safe" name="star"/>}
        </span>)}
      </div>
      {yards.map(yard => <div className={`ludo-yard ludo-${yard.colour}`} style={boardPosition(yard)} key={yard.colour} aria-hidden="true"/>)}
      {yards.flatMap(yard => yardSlots(yard).map((position, index) => <span key={`${yard.colour}:${index}`} className={`ludo-slot ludo-${yard.colour}`} style={boardPosition(position)} aria-hidden="true"/>))}
      <div className="ludo-centre" aria-hidden="true"/>
      {figures.flatMap(figure => {
        const yard = yards.find(item => item.colour === figure.colour);
        const positions = [cellCentre(figure.current), ...yardSlots(yard).slice(1)];
        return positions.map((position, index) => {
          const canMove = index === 0 && movingColour === figure.colour;
          return <button type="button" key={`${figure.colour}:${index}`} style={boardPosition(position)}
            className={`ludo-token ludo-${figure.colour}${canMove ? " ludo-token-ready" : ""}`}
            disabled={!canMove} aria-hidden={!canMove} aria-label={`Move ${figure.name}'s ${figure.colour} token`} onClick={onMove}>
            <span className="ludo-token-body"/><span className="ludo-token-top"/>
          </button>;
        });
      })}
    </div>
  </div>;
}
