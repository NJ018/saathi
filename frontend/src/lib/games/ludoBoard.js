export const boardSize = 15;
export const colours = ["red", "green", "blue", "yellow"];

// A token's progress, as the server sends it: -1 in the yard, 0 on its starting square,
// 1-50 around the shared track, 51-55 up its home lane, 56 home.
export const YARD = -1;
export const LAST_ON_TRACK = 50;
export const HOME = 56;
const TRACK_SQUARES = 52;
const QUARTER = 13;
const safeSquares = new Set([0, 8, 13, 21, 26, 34, 39, 47]);

export const yards = [
  { colour: "red", row: 0, col: 0 },
  { colour: "green", row: 0, col: 9 },
  { colour: "blue", row: 9, col: 9 },
  { colour: "yellow", row: 9, col: 0 },
];

export function rotateCell(row, col, turns) {
  for (let i = 0; i < turns; i++) [row, col] = [col, boardSize - 1 - row];
  return { row, col };
}

const cellKey = ({ row, col }) => `${row}:${col}`;
const trackDetails = new Map();
for (const [index, colour] of colours.entries()) {
  trackDetails.set(cellKey(rotateCell(6, 1, index)), { colour, start: index });
  trackDetails.set(cellKey(rotateCell(8, 2, index)), { safe: true });
  for (let col = 1; col <= 5; col++) trackDetails.set(cellKey(rotateCell(7, col, index)), { colour });
}

export const boardCells = Array.from({ length: boardSize ** 2 }, (_, index) => {
  const cell = { row: Math.floor(index / boardSize), col: index % boardSize };
  return { ...cell, ...trackDetails.get(cellKey(cell)) };
});

export function boardPosition({ row, col }) {
  return { left: `${(col / boardSize) * 100}%`, top: `${(row / boardSize) * 100}%` };
}

export function cellCentre({ row, col }) {
  return { row: row + 0.5, col: col + 0.5 };
}

export function yardSlots(yard) {
  return [1.9, 4.1].flatMap(row => [1.9, 4.1].map(col => ({ row: yard.row + row, col: yard.col + col })));
}

// Red's first 13 squares. The other three quarters are the same shape, turned.
const quarter = [[6, 1], [6, 2], [6, 3], [6, 4], [6, 5], [5, 6], [4, 6], [3, 6], [2, 6], [1, 6], [0, 6], [0, 7], [0, 8]];

// The board cell for a token out of the yard. The server's app/games/ludo/board.py uses the
// same path; both test suites check the same points.
export function tokenCell(colour, progress) {
  const turns = colours.indexOf(colour);
  if (progress > LAST_ON_TRACK) return rotateCell(7, progress - LAST_ON_TRACK, turns);
  const [row, col] = quarter[progress % QUARTER];
  return rotateCell(row, col, turns + Math.floor(progress / QUARTER));
}

// The shared track square a token is on (counted from red's start), or null off the track.
export function trackSquare(colour, progress) {
  if (progress < 0 || progress > LAST_ON_TRACK) return null;
  return (progress + QUARTER * colours.indexOf(colour)) % TRACK_SQUARES;
}

export function isSafe(colour, progress) {
  const square = trackSquare(colour, progress);
  return square == null ? progress > LAST_ON_TRACK : safeSquares.has(square);
}

// Where each seat's tokens are drawn. Tokens sharing a cell are spread out so all can be seen.
export function tokenLayout(seatColours, tokens) {
  const cells = new Map();
  const placed = tokens.flatMap((row, seat) => row.map((progress, token) => {
    const colour = seatColours[seat];
    if (progress === YARD) {
      return { seat, token, colour, centre: yardSlots(yards.find(yard => yard.colour === colour))[token] };
    }
    const cell = tokenCell(colour, progress);
    const entry = { seat, token, colour, centre: cellCentre(cell) };
    const key = cellKey(cell);
    cells.set(key, [...(cells.get(key) ?? []), entry]);
    return entry;
  }));
  for (const group of cells.values()) {
    if (group.length === 1) continue;
    const rows = Math.ceil(group.length / 2);
    group.forEach((entry, index) => {
      entry.stacked = true;
      entry.centre = { row: entry.centre.row + (rows > 1 ? (Math.floor(index / 2) / (rows - 1) - 0.5) * 0.5 : 0),
        col: entry.centre.col + (index % 2 - 0.5) * 0.5 };
    });
  }
  return placed;
}
