import { useRef } from "react";
import { cellLabel } from "../../../lib/games/tictactoe";

const STEPS = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -3, ArrowDown: 3 };

// Squares stay focusable when they can't be played, so arrow keys can move around
// the whole board; aria-disabled tells assistive technology which ones are open.
export default function TicTacToeBoard({ board, winning, playable, pendingCell, pendingMark, onPlay }) {
  const cells = useRef([]);

  function move(event, index) {
    const step = STEPS[event.key];
    if (!step) return;
    const next = index + step;
    const sameRow = Math.abs(step) === 3 || Math.floor(next / 3) === Math.floor(index / 3);
    if (next < 0 || next > 8 || !sameRow) return;
    event.preventDefault();
    cells.current[next]?.focus();
  }

  return <div className="ttt-board" role="group" aria-label="Tic-Tac-Toe board, 3 by 3">
    {board.map((mark, index) => {
      const pending = !mark && index === pendingCell;
      const shown = mark ?? (pending ? pendingMark : null);
      const win = Boolean(winning?.includes(index));
      const open = playable && !mark;
      const classes = ["ttt-cell", shown && `ttt-mark-${shown.toLowerCase()}`, win && "ttt-win", pending && "ttt-pending"];
      return <button key={index} type="button" ref={node => { cells.current[index] = node; }}
        className={classes.filter(Boolean).join(" ")} aria-label={cellLabel(index, mark, win)} aria-disabled={!open}
        onClick={() => { if (open) onPlay(index); }} onKeyDown={event => move(event, index)}>
        {shown && <span aria-hidden="true">{shown}</span>}
      </button>;
    })}
  </div>;
}
