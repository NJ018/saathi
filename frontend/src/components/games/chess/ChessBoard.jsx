import { useEffect, useMemo, useRef, useState } from "react";
import { squareLabel, squaresFor } from "../../../lib/games/chess";
import ChessPiece from "./ChessPiece";

const ARROWS = { ArrowLeft: [0, -1], ArrowRight: [0, 1], ArrowUp: [-1, 0], ArrowDown: [1, 0] };
const DRAG_FROM = 7;      // pixels before a press counts as a drag

// Squares are buttons, in reading order with `colour` at the bottom, and pieces are drawn on top.
// `legal` is what the server says may be played now; empty when it isn't the user's turn. Arrow keys
// walk the board, and only one square takes part in tabbing.
export default function ChessBoard({ colour, men, legal, last, picked, checked, leaving = [], slide, onMove }) {
  const [selected, setSelected] = useState(null);
  const [home, setHome] = useState(null);      // the square that takes keyboard focus
  const [drag, setDrag] = useState(null);
  const press = useRef(null);
  const board = useRef(null);
  const squares = squaresFor(colour);
  const places = useMemo(() => new Map(squares.map((square, index) => [square, { row: Math.floor(index / 8), col: index % 8 }])), [squares]);
  const standing = new Map(men.map(man => [man.square, man]));
  const movable = new Set(legal.map(move => move.from));
  const targets = new Map(legal.filter(move => move.from === selected).map(move => [move.to, move]));
  const tabStop = home ?? men.find(man => man.kind === "king" && man.colour === colour)?.square ?? squares[0];

  useEffect(() => {
    setSelected(null);
    setDrag(null);
    press.current = null;
  }, [legal]);

  function choose(from, to) {
    const options = legal.filter(move => move.from === from && move.to === to);
    if (!options.length) return false;
    setSelected(null);
    onMove(options);
    return true;
  }

  function tap(square) {
    if (press.current === "dragged") return;      // the click that ends a drag
    if (selected && choose(selected, square)) return;
    setSelected(movable.has(square) && square !== selected ? square : null);
  }

  function walk(event, index) {
    if (event.key === "Escape") setSelected(null);
    const step = ARROWS[event.key];
    if (!step) return;
    event.preventDefault();
    const [row, col] = [Math.floor(index / 8) + step[0], index % 8 + step[1]];
    if (row < 0 || row > 7 || col < 0 || col > 7) return;
    board.current.querySelector(`[data-square="${squares[row * 8 + col]}"]`).focus();
  }

  function squareAt({ clientX, clientY }) {
    const { left, top, width } = board.current.getBoundingClientRect();
    const [col, row] = [Math.floor((clientX - left) / width * 8), Math.floor((clientY - top) / width * 8)];
    return row < 0 || row > 7 || col < 0 || col > 7 ? null : squares[row * 8 + col];
  }

  // Dragging is for a mouse or pen. On a touch screen a finger still scrolls the page, and tapping moves.
  function grab(event) {
    press.current = null;
    if (event.button !== 0 || event.pointerType === "touch") return;
    const square = squareAt(event);
    if (movable.has(square)) press.current = { square, x: event.clientX, y: event.clientY };
  }

  function pull(event) {
    const from = press.current;
    if (!from?.square || !event.buttons) return;
    const [x, y] = [event.clientX - from.x, event.clientY - from.y];
    if (!drag) {
      if (Math.hypot(x, y) < DRAG_FROM) return;
      board.current.setPointerCapture?.(event.pointerId);
      setSelected(from.square);
    }
    setDrag({ square: from.square, x, y });
  }

  function drop(event) {
    press.current = null;
    if (!drag) return;
    press.current = "dragged";
    setTimeout(() => { press.current = null; });
    setDrag(null);
    choose(drag.square, squareAt(event));
  }

  function letGo() {
    press.current = null;
    setDrag(null);
  }

  return <div className="ludo-board-frame chess-board-frame">
    <div ref={board} className="chess-board" role="group" aria-label={`Chess board, with ${colour} at the bottom`}
      onPointerDown={grab} onPointerMove={pull} onPointerUp={drop} onPointerCancel={letGo} style={slide ? { "--slide": `${slide}ms` } : undefined}>
      {squares.map((square, index) => {
        const { row, col } = places.get(square);
        const target = targets.get(square);
        const classes = ["chess-square", (row + col) % 2 ? "chess-dark" : "chess-light",
          (square === last?.from || square === last?.to) && "chess-last", square === selected && "chess-selected",
          target && (target.captured ? "chess-capture" : "chess-target"), square === checked && "chess-checked",
          square === picked && "chess-picked", movable.has(square) && "chess-movable"];
        return <button key={square} type="button" data-square={square} className={classes.filter(Boolean).join(" ")}
          tabIndex={square === tabStop ? 0 : -1} aria-disabled={!movable.has(square) && !target} aria-pressed={square === selected}
          aria-label={squareLabel(square, standing.get(square), { selected: square === selected, target, checked: square === checked })}
          onClick={() => tap(square)} onFocus={() => setHome(square)} onKeyDown={event => walk(event, index)}>
          {col === 0 && <span className="chess-rank" aria-hidden="true">{square[1]}</span>}
          {row === 7 && <span className="chess-file" aria-hidden="true">{square[0]}</span>}
        </button>;
      })}
      <div className="chess-men" aria-hidden="true">
        {leaving.map(man => <Man key={`gone-${man.id}`} man={man} place={places.get(man.square)} className="chess-man-leaving"/>)}
        {/* In a fixed order, because moving an element in the page would cut its slide short. */}
        {men.toSorted((a, b) => a.id - b.id).map(man => <Man key={man.id} man={man} place={places.get(man.square)}
          className={man.square === drag?.square ? "chess-man-dragged" : man.square === picked ? "chess-man-picked" : ""}
          offset={man.square === drag?.square ? drag : null}/>)}
      </div>
    </div>
  </div>;
}

function Man({ man, place, className, offset }) {
  const style = { "--row": place.row, "--col": place.col, ...(offset && { "--x": `${offset.x}px`, "--y": `${offset.y}px` }) };
  return <span className={`chess-man ${className}`} style={style} data-man={`${man.colour} ${man.kind} ${man.square}`}>
    <ChessPiece kind={man.kind} colour={man.colour}/>
  </span>;
}
