import { useEffect, useRef } from "react";
import { lead, moveRows, takenBy } from "../../../lib/games/chess";
import { Icon, Portrait } from "../../Ui";
import ChessPiece from "./ChessPiece";

// A player's card, with the pieces they've taken and how far ahead they are.
export function ChessSeat({ colour, name, image, you = false, active, position }) {
  const taken = takenBy(position, colour);
  const ahead = lead(position, colour);
  return <ul className="table-seats chess-seats" aria-label={you ? "You" : "Your companion"}>
    <li className={`table-seat chess-seat-${colour}`} aria-current={active ? "true" : undefined}>
      {image ? <Portrait image={image}/> : <span className="table-seat-avatar"><Icon name="user" size={19}/></span>}
      <div className="table-seat-name">
        <strong>{name}</strong>
        <span><i/>{colour}{you && " · You"}</span>
      </div>
      {(taken.length > 0 || ahead > 0) && <div className="chess-taken">
        {taken.length > 0 && <span role="img" aria-label={`Taken: ${taken.join(", ")}`}>
          {taken.map((kind, index) => <ChessPiece key={index} kind={kind} colour={colour === "white" ? "black" : "white"}/>)}
        </span>}
        {ahead > 0 && <b aria-label={`Ahead by ${ahead}`}>+{ahead}</b>}
      </div>}
      {active && <span className="table-turn-tag">{you ? "Your turn" : "On turn"}</span>}
    </li>
  </ul>;
}

// Every move in notation, on one line that keeps its end in view.
export function ChessMoves({ san }) {
  const list = useRef(null);
  useEffect(() => { list.current.scrollLeft = list.current.scrollWidth; }, [san.length]);
  return <ol ref={list} className="chess-moves" aria-label="Moves" tabIndex={0}>
    {!san.length && <li className="chess-moves-empty">Moves will be listed here.</li>}
    {moveRows(san).map(({ number, white, black }) => <li key={number}><span>{number}.</span> {white}{black && ` ${black}`}</li>)}
  </ol>;
}
