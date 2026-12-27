// JoySide AI's own pieces, drawn for this board.
const SHAPES = {
  pawn: <>
    <path d="M22.5 19c-4.1 0-6.2 3.1-5 6.6-4 1.9-6.4 5.6-6.5 10.4h23c-.1-4.8-2.5-8.5-6.5-10.4 1.2-3.5-.9-6.6-5-6.6Z"/>
    <circle cx="22.5" cy="14.5" r="5.8"/>
  </>,
  rook: <>
    <path d="M10.5 8.5h5v3.4h4.3V8.5h5.4v3.4h4.3V8.5h5V16l-3.2 3v12l3.2 3.2V36h-24v-1.8l3.2-3.2V19l-3.2-3Z"/>
    <path className="chess-line" d="M14 19h17M14 31h17"/>
  </>,
  knight: <>
    <path d="M12.8 36c-.3-7.6 2.7-11.2 7.5-15 1.3-1.1 1-2.6-.6-2.3-2.4.5-4 2.6-6.7 3.4-1.8.5-3.6-.6-3.9-2.4-.2-1.3.4-2.2 1.1-3.2 1.9-2.6 2.8-4.4 4.8-6.4l-.3-4.9c2.1.3 3.9 1.3 5.1 2.8C28.8 8.6 34.6 15.4 34.6 26v10Z"/>
    <path className="chess-line" d="M24.5 12c4 2.5 6.2 7.5 6.3 13.5"/>
    <circle className="chess-eye" cx="18" cy="13.6" r="1.4"/>
  </>,
  bishop: <>
    <path d="M22.5 10.4c-5.9 3.8-8.9 8.4-8.9 13 0 3.1 1.6 5.3 4.1 6.4L16.1 36h12.8l-1.6-6.2c2.5-1.1 4.1-3.3 4.1-6.4 0-4.6-3-9.2-8.9-13Z"/>
    <circle cx="22.5" cy="7.8" r="2.7"/>
    <path className="chess-line" d="M22.5 16.5v8M18.5 20.5h8M17.7 29.8h9.6"/>
  </>,
  queen: <>
    <path d="M7.6 14.2 13 29.4 11.4 36h22.2L32 29.4l5.4-15.2-6.2 7.6-1.4-12-4.1 10.9-3.2-12.4-3.2 12.4-4.1-10.9-1.4 12Z"/>
    <circle cx="7.4" cy="12.6" r="2.3"/><circle cx="15.1" cy="8.6" r="2.3"/><circle cx="22.5" cy="7" r="2.3"/>
    <circle cx="29.9" cy="8.6" r="2.3"/><circle cx="37.6" cy="12.6" r="2.3"/>
    <path className="chess-line" d="M13 29.4h19"/>
  </>,
  king: <>
    <path d="M22.5 15.6c2.3-4 11.9-4.2 12.5 2.5.4 4.8-3.9 7.8-5.9 12.2l1.1 5.7H14.8l1.1-5.7c-2-4.4-6.3-7.4-5.9-12.2.6-6.7 10.2-6.5 12.5-2.5Z"/>
    <path className="chess-cross" d="M22.5 4.4v8.4M18.9 7.4h7.2"/>
    <path className="chess-line" d="M22.5 15.6v14M15.9 30.3h13.2"/>
  </>,
};

export default function ChessPiece({ kind, colour }) {
  return <svg className={`chess-piece chess-piece-${colour}`} viewBox="0 0 45 45" aria-hidden="true">
    {SHAPES[kind]}
    <rect x="9.2" y="35.6" width="26.6" height="4.6" rx="2.1"/>
  </svg>;
}
