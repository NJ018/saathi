// Display helpers for Chess. The server decides which moves are legal, plays the companion's and
// settles every result; these functions only lay out and describe what it returned.

const FILES = [..."abcdefgh"];
const KINDS = { p: "pawn", n: "knight", b: "bishop", r: "rook", q: "queen", k: "king" };
const VALUES = { pawn: 1, knight: 3, bishop: 3, rook: 5, queen: 9, king: 0 };
const ALL_SQUARES = [8, 7, 6, 5, 4, 3, 2, 1].flatMap(rank => FILES.map(file => `${file}${rank}`));
const FROM_BLACK = ALL_SQUARES.toReversed();

// Every square in reading order, with `colour` at the bottom.
export function squaresFor(colour) {
  return colour === "black" ? FROM_BLACK : ALL_SQUARES;
}

export function readFen(fen) {
  return fen.split(" ")[0].split("/").flatMap((row, index) => {
    let file = 0;
    return [...row].flatMap(mark => {
      if (/\d/.test(mark)) {
        file += Number(mark);
        return [];
      }
      const square = `${FILES[file]}${8 - index}`;
      file += 1;
      return [{ square, kind: KINDS[mark.toLowerCase()], colour: mark === mark.toLowerCase() ? "black" : "white" }];
    });
  });
}

// The pieces in a position, each keeping the id it had before. A piece that keeps its id slides to
// its new square. A new queen takes over the id of the pawn it came from.
export function arrange(before, fen) {
  const left = [...before];
  let unused = Math.max(-1, ...before.map(man => man.id)) + 1;
  function take(test) {
    const index = left.findIndex(test);
    return index < 0 ? undefined : left.splice(index, 1)[0].id;
  }
  return readFen(fen)
    .map(man => ({ ...man, id: take(old => old.square === man.square && old.kind === man.kind && old.colour === man.colour) }))
    .map(man => ({ ...man, id: man.id ?? take(old => old.kind === man.kind && old.colour === man.colour)
      ?? (man.kind === "pawn" ? undefined : take(old => old.kind === "pawn" && old.colour === man.colour)) ?? unused++ }));
}

// The pieces as they'd stand after one of the server's legal moves, shown while it's being saved.
export function afterMove(men, move) {
  const squares = { [move.from]: move.to, ...(move.castle && { [move.castle.from]: move.castle.to }) };
  return men.filter(man => man.square !== move.captured?.square).map(man => {
    if (!squares[man.square]) return man;
    const kind = man.square === move.from ? move.promotion ?? man.kind : man.kind;
    return { ...man, kind, square: squares[man.square] };
  });
}

export function lastMove(match) {
  return match.moves.findLast(step => step.action.type === "move")?.action ?? null;
}

export function kingInCheck(position) {
  return position.check ? readFen(position.fen).find(man => man.kind === "king" && man.colour === position.turn).square : null;
}

// How far ahead `colour` is, counting the pieces on the board. Never below zero.
export function lead(position, colour) {
  const total = readFen(position.fen).reduce((sum, man) => sum + (man.colour === colour ? VALUES[man.kind] : -VALUES[man.kind]), 0);
  return Math.max(0, total);
}

// Taken pieces, strongest first.
export function takenBy(position, colour) {
  return position.captured[colour].toSorted((a, b) => VALUES[b] - VALUES[a]);
}

export function moveRows(san) {
  return Array.from({ length: Math.ceil(san.length / 2) }, (_, index) => ({ number: index + 1, white: san[index * 2], black: san[index * 2 + 1] }));
}

export function squareLabel(square, man, { selected, target, checked } = {}) {
  const parts = [square, man ? `${man.colour} ${man.kind}` : "empty"];
  if (checked) parts.push("in check");
  if (selected) parts.push("selected");
  if (target) parts.push(target.captured ? "can capture" : "can move here");
  return parts.join(", ");
}

// A step in words: "Aarav moved the knight to f6, taking a pawn. Check."
export function stepText({ seat, action }, name) {
  const who = seat === 0 ? "You" : name;
  if (action.type === "resign") return `${who} resigned.`;
  if (action.type === "claim_draw") return `${who} claimed a draw.`;
  if (action.type === "offer_draw") return action.accepted ? `${name} agreed to a draw.` : `${name} would rather play on.`;
  const move = action.castle ? `castled ${action.to.startsWith("g") ? "kingside" : "queenside"}`
    : `moved the ${action.piece} to ${action.to}`;
  const taken = action.captured ? `, taking a ${action.captured.piece}` : "";
  const became = action.promotion ? `, and it became a ${action.promotion}` : "";
  const end = action.result === "checkmate" ? " Checkmate." : action.check ? " Check." : "";
  return `${who} ${move}${taken}${became}.${end}`;
}

// What to say above the board while a game is going.
export function tableStatus(match, name) {
  const { position } = match;
  if (match.status === "paused") return { title: "Paused", detail: "Resume when you’re ready. The board is saved." };
  if (match.turn !== "human") return { title: `${name}’s turn`, detail: "" };
  const last = match.moves.at(-1)?.action;
  const detail = last?.type === "offer_draw" ? `${name} would rather play on.`
    : position.check ? "You’re in check."
      : position.claim ? "You can claim a draw."
        : position.san.length < 2 ? `You have the ${position.turn} pieces.` : "";
  return { title: "Your turn", detail };
}

const DRAWS = {
  stalemate: "Stalemate: no legal move left, and no check.",
  insufficient_material: "Neither side has enough pieces left to checkmate.",
  threefold_repetition: "The same position came up three times.",
  fivefold_repetition: "The same position came up five times.",
  fifty_moves: "Fifty moves each without a capture or a pawn move.",
  seventyfive_moves: "Seventy-five moves each without a capture or a pawn move.",
  draw_agreement: "You both agreed to call it even.",
};

export function resultText(match, name) {
  const { result, san } = match.position;
  const count = Math.ceil(san.length / 2);
  const inMoves = `in ${count} ${count === 1 ? "move" : "moves"}`;
  if (match.outcome === "draw") return { title: "It’s a draw", detail: DRAWS[result] };
  if (match.outcome === "win") return { title: "You won!", detail: `Checkmate ${inMoves}. Nicely played.` };
  return { title: `${name} won`, detail: result === "resignation" ? "You resigned. There’s always another game." : `Checkmate ${inMoves}. Every game is practice.` };
}
