import { useState } from "react";
import Dialog from "../../Dialog";
import ChessPiece from "./ChessPiece";

const CLAIMS = {
  threefold_repetition: "The same position has come up three times, so you can end the game as a draw.",
  fifty_moves: "There have been fifty moves each without a capture or a pawn move, so you can end the game as a draw.",
};

function Ask({ title, children, yes, onYes, no = "Keep playing", onClose }) {
  return <Dialog title={title} onClose={onClose} className="game-preview-dialog">
    {children}
    <div className="game-result-actions">
      <button className="button soft" onClick={onClose}>{no}</button>
      <button className="button primary game-primary" onClick={onYes}>{yes}</button>
    </div>
  </Dialog>;
}

export default function ChessDialogs({ dialog, name, colour, claim, claims, onClose, onPromote, onResign, onOffer, onClaim, onRestart, onAbandon }) {
  const [announced, setAnnounced] = useState(claims[0]?.uci);

  if (dialog.kind === "promote") {
    return <Dialog title="Choose a piece" onClose={onClose} className="game-preview-dialog">
      <p>Your pawn has reached the far side of the board.</p>
      <div className="chess-promote">
        {dialog.options.map(move => <button key={move.uci} className="button soft" onClick={() => onPromote([move])}>
          <ChessPiece kind={move.promotion} colour={colour}/>{move.promotion}
        </button>)}
      </div>
    </Dialog>;
  }
  if (dialog.kind === "resign") {
    return <Ask title="Resign this game?" yes="Resign" onYes={onResign} onClose={onClose}>
      <p>It counts as a win for {name}. To stop without a result, choose End match instead.</p>
    </Ask>;
  }
  if (dialog.kind === "offer") {
    return <Ask title="Offer a draw?" yes="Offer draw" onYes={onOffer} onClose={onClose}>
      <p>If {name} agrees, the game ends there and nobody wins.</p>
    </Ask>;
  }
  if (dialog.kind === "claim" && claim) {
    return <Ask title="Claim a draw?" yes="Claim draw" onYes={() => onClaim()} onClose={onClose}><p>{CLAIMS[claim]}</p></Ask>;
  }
  if (dialog.kind === "claim" && claims.length) {
    const move = claims.find(option => option.uci === announced);
    return <Ask title="Claim a draw?" yes="Claim draw" onYes={() => onClaim(announced)} onClose={onClose}>
      <p>{claims.length > 1 ? "These moves let" : "This move lets"} you claim a draw. Claiming ends the game.</p>
      <label className="chess-claim">Move<select value={announced} onChange={event => setAnnounced(event.target.value)}>
        {claims.map(option => <option key={option.uci} value={option.uci}>{option.san}</option>)}
      </select></label>
      {move && <p>{move.claim === "fifty_moves" ? "That makes fifty moves each without a capture or a pawn move."
        : "That brings up the same position for the third time."}</p>}
    </Ask>;
  }
  if (dialog.kind === "restart") {
    return <Ask title="Start over?" yes="Start over" onYes={onRestart} onClose={onClose}>
      <p>This match will end without a result, and a new one starts with {name}. You’ll have the {colour === "white" ? "black" : "white"} pieces.</p>
    </Ask>;
  }
  if (dialog.kind === "abandon") {
    return <Ask title="End this match?" yes="End match" onYes={onAbandon} onClose={onClose}>
      <p>It won’t count as a win or a loss.</p>
    </Ask>;
  }
  return null;
}
