const paths = {
  chat: <><path d="M21 11.5a8.5 8.5 0 0 1-8.5 8.5H4l-2 2v-9.5A8.5 8.5 0 0 1 10.5 4h2A8.5 8.5 0 0 1 21 11.5Z"/><path d="M7 12h.01M12 12h.01M17 12h.01"/></>,
  mic: <><rect x="9" y="2" width="6" height="13" rx="3"/><path d="M5 10v2a7 7 0 0 0 14 0v-2M12 19v3M8 22h8"/></>,
  history: <><rect x="3" y="4" width="18" height="16" rx="3"/><path d="M7 9h10M7 13h7M7 17h4"/></>,
  settings: <><path d="m9 3-1 3-3 1 1 3-2 2 2 2-1 3 3 1 1 3h6l1-3 3-1-1-3 2-2-2-2 1-3-3-1-1-3Z"/><circle cx="12" cy="12" r="3"/></>,
  heart: <path d="M20.8 4.6a5.5 5.5 0 0 0-7.8 0L12 5.7l-1.1-1.1a5.5 5.5 0 0 0-7.8 7.8L12 21l8.8-8.6a5.5 5.5 0 0 0 0-7.8Z"/>,
  layers: <><path d="m12 3 10 6-10 6L2 9Z"/><path d="m2 14 10 6 10-6M2 18l10 6 10-6"/></>,
  leaf: <><path d="M20 3C8 2 2 7 5 15c7 6 16 0 15-12Z"/><path d="m3 22 13-14"/></>,
  bot: <><rect x="3" y="7" width="18" height="14" rx="4"/><path d="M12 3v4M9 3h6M7 12v2M17 12v2M9 17h6M1 11v5M23 11v5"/></>,
  support: <><circle cx="12" cy="12" r="4"/><path d="M12 2c5-3 9 3 5 6 6-1 8 6 2 8 3 5-3 9-7 5-4 4-10 0-7-5-6-2-4-9 2-8-4-3 0-9 5-6Z"/></>,
  user: <><circle cx="12" cy="7" r="4"/><path d="M4 22v-2a8 8 0 0 1 16 0v2Z"/></>,
  lock: <><rect x="5" y="10" width="14" height="12" rx="3"/><path d="M8 10V6a4 4 0 0 1 8 0v4M12 15v3"/></>,
  arrow: <path d="M4 12h16m-6-6 6 6-6 6"/>,
  back: <path d="M20 12H4m6-6-6 6 6 6"/>,
  send: <><path d="m22 2-7 20-4-9-9-4Z"/><path d="m11 13 11-11"/></>,
  close: <path d="m6 6 12 12M6 18 18 6"/>,
  help: <><circle cx="12" cy="12" r="9"/><path d="M9.5 8a2.5 2.5 0 1 1 4 2c-1.5 1-1.5 1-1.5 3M12 17h.01"/></>,
  star: <path d="m12 2 3.1 6.3 6.9 1-5 4.9 1.2 6.9-6.2-3.3-6.2 3.3 1.2-6.9-5-4.9 6.9-1Z"/>,
  info: <><circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7h.01"/></>,
  search: <><circle cx="10" cy="10" r="7"/><path d="m15 15 6 6"/></>,
  chevron: <path d="m9 5 7 7-7 7"/>, plus: <path d="M12 5v14M5 12h14"/>,
  play: <path d="m8 4 13 8-13 8Z"/>, pause: <><path d="M8 4v16M16 4v16"/></>,
  check: <path d="m4 12 5 5L20 6"/>, menu: <path d="M4 6h16M4 12h16M4 18h16"/>,
};
export function Icon({ name, size = 20, ...props }) {
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.65" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" {...props}>{paths[name] || paths.chat}</svg>;
}
export function Brand({ onClick }) {
  return <button className="brand" onClick={onClick} aria-label="Saathi home"><svg width="37" height="35" viewBox="0 0 40 36" aria-hidden="true"><path fill="#8b9662" d="M19 29C3 31 0 20 2 18c11-2 18 3 17 11Z"/><path fill="#adb17e" d="M21 29C12 16 19 3 29 1c4 12-1 23-8 28Z"/><path fill="#697748" d="M21 29C21 17 29 8 38 7c-1 12-8 19-17 22Z"/><path stroke="#78814e" fill="none" d="M15 32 29 12"/></svg><span>Saathi</span></button>;
}
const crops = { friend: [878, 171, 139, 109], sibling: [1034, 171, 139, 109], parent: [1188, 171, 139, 109], counsellor: [1343, 171, 139, 109], partner: [1517, 190, 105, 83] };
export function Portrait({ persona, className = "" }) {
  const [x, y, width, height] = crops[persona] || crops.friend;
  return <svg className={`portrait ${className}`} viewBox={`0 0 ${width} ${height}`} aria-hidden="true"><image href="/images/saathi-reference.png" x={-x} y={-y} width="1672" height="941" /></svg>;
}
export function Waveform({ animated = false, large = false }) {
  if (large) return <svg className={`large-wave ${animated ? "is-active" : ""}`} viewBox="0 0 600 140" preserveAspectRatio="none" aria-hidden="true"><path d="M0 70C60 72 72 20 132 53S202 125 262 62 320 6 380 57 438 113 498 78 560 65 600 70C550 77 524 109 476 103S399 34 347 77 280 126 225 85 167 28 110 68 49 76 0 70"/><path d="M0 70C90 75 100 102 160 68S230 14 287 63 360 127 424 77 520 48 600 70C520 78 508 100 453 77S383 21 327 65 268 113 213 77 135 35 81 67 30 74 0 70"/><path d="M0 70C76 55 93 41 150 71S231 108 293 69 365 34 422 71 527 84 600 70C512 62 478 50 424 69S347 107 287 73 215 37 149 70 75 83 0 70"/></svg>;
  return <span className={`wave-bars ${animated ? "is-active" : ""}`} aria-hidden="true">{Array.from({ length: 28 }, (_, i) => <i key={i} style={{ "--bar-height": `${8 + ((i * 17 + 9) % 25)}px`, "--delay": `${i * 35}ms` }} />)}</span>;
}
