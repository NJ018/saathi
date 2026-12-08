export const boardSize = 15;
export const colours = ["red", "green", "blue", "yellow"];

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
