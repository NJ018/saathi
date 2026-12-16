const paths = {
  home: <><path d="m3 10 9-7 9 7v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z"/><path d="M9 21v-7h6v7"/></>,
  gamepad: <><path d="M7 7h10c2 0 3.4 1.4 4 3.8l1 4.2c.7 3.1-2.3 4.5-4.3 2.4L15.5 15h-7l-2.2 2.4C4.3 19.5 1.3 18.1 2 15l1-4.2C3.6 8.4 5 7 7 7Z"/><path d="M8 9.5v4M6 11.5h4M16 11.5h.01M19 11.5h.01"/></>,
  people: <><circle cx="9" cy="7" r="3"/><path d="M3 21v-3a4 4 0 0 1 4-4h4a4 4 0 0 1 4 4v3M16 4a3 3 0 0 1 0 6m5 11v-3a4 4 0 0 0-4-4"/></>,
  book: <><path d="M5 4h13a1 1 0 0 1 1 1v15H6a2 2 0 0 1-2-2V5a1 1 0 0 1 1-1Zm-1 14a2 2 0 0 1 2-2h13"/><path d="M8 8h7m-7 4h4"/></>,
  chart: <><path d="M4 4v15a1 1 0 0 0 1 1h15M8 16v-3m4 3v-6m4 6V7m4 9v-5"/></>,
  clock: <><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></>,
  bookmark: <path d="M6 5a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2v16l-6-4-6 4Z"/>,
  trash: <path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v5m4-5v5"/>,
  restart: <><path d="M4 10a8 8 0 1 1 1.2 7M4 4v6h6"/></>,
  flag: <path d="M5 22V3m0 1c5-3 8 3 14 0v11c-6 3-9-3-14 0"/>,
  trophy: <><path d="M8 3h8v5a4 4 0 0 1-8 0V3ZM8 5H4v2a3 3 0 0 0 4 3m8-5h4v2a3 3 0 0 1-4 3m-4 2v6m-4 3h8m-7-3h6"/></>,
  sun: <><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M19 5l-1.5 1.5m-11 11L5 19"/></>,
  wind: <><path d="M3 8h12a2 2 0 1 0-2-2M2 12h17a2 2 0 1 1-2 2M4 16h8a2 2 0 1 1-2 2"/></>,
  moon: <path d="M20.8 14.5A8.8 8.8 0 0 1 9.5 3.2 9 9 0 1 0 20.8 14.5Z"/>,
  more: <><circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/></>,
  "panel-close": <><rect x="3" y="5" width="18" height="14" rx="2"/><path d="M9 5v14m7-10-3 3 3 3"/></>,
  "panel-open": <><rect x="3" y="5" width="18" height="14" rx="2"/><path d="M9 5v14m5-10 3 3-3 3"/></>,
  chat: <><path d="M21 11.5a8.5 8.5 0 0 1-8.5 8.5H4l-2 2v-9.5A8.5 8.5 0 0 1 10.5 4h2A8.5 8.5 0 0 1 21 11.5Z"/><path d="M7 12h.01M12 12h.01M17 12h.01"/></>,
  mic: <><rect x="9" y="2" width="6" height="13" rx="3"/><path d="M5 10v2a7 7 0 0 0 14 0v-2M12 19v3M8 22h8"/></>,
  "mic-off": <><path d="M9 9v3a3 3 0 0 0 5.1 2.1M15 9V5a3 3 0 0 0-5.2-2M5 10v2a7 7 0 0 0 12.3 4.6M19 12v-2M12 19v3M8 22h8M3 3l18 18"/></>,
  stop: <rect x="6" y="6" width="12" height="12" rx="2"/>,
  "phone-end": <path d="M2.5 14.5c-.8-1-.7-2.1.4-3a15 15 0 0 1 18.2 0c1.1.9 1.2 2 .4 3l-1.1 1.4c-.4.5-1 .7-1.5.4l-3.1-1.6c-.5-.2-.7-.7-.7-1.2v-1.8a10 10 0 0 0-6.2 0v1.8c0 .5-.2 1-.7 1.2l-3.1 1.6c-.5.3-1.1.1-1.5-.4Z"/>,
  settings: <><path d="m9 3-1 3-3 1 1 3-2 2 2 2-1 3 3 1 1 3h6l1-3 3-1-1-3 2-2-2-2 1-3-3-1-1-3Z"/><circle cx="12" cy="12" r="3"/></>,
  heart: <path d="M20.8 4.6a5.5 5.5 0 0 0-7.8 0L12 5.7l-1.1-1.1a5.5 5.5 0 0 0-7.8 7.8L12 21l8.8-8.6a5.5 5.5 0 0 0 0-7.8Z"/>,
  gift: <><rect x="3" y="8" width="18" height="5" rx="1"/><path d="M5 13v7a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-7M12 8v13M12 8C10.5 4 6.5 4 7 6.5 7.3 8 12 8 12 8Zm0 0c1.5-4 5.5-4 5-1.5C16.7 8 12 8 12 8Z"/></>,
  smile: <><circle cx="12" cy="12" r="9"/><path d="M8.5 14.5c1.9 2 5.1 2 7 0M9 9.5h.01M15 9.5h.01"/></>,
  layers: <><path d="m12 3 10 6-10 6L2 9Z"/><path d="m2 14 10 6 10-6M2 18l10 6 10-6"/></>,
  leaf: <><path d="M20 3C8 2 2 7 5 15c7 6 16 0 15-12Z"/><path d="m3 22 13-14"/></>,
  bot: <><rect x="3" y="7" width="18" height="14" rx="4"/><path d="M12 3v4M9 3h6M7 12v2M17 12v2M9 17h6M1 11v5M23 11v5"/></>,
  support: <><circle cx="12" cy="12" r="4"/><path d="M12 2c5-3 9 3 5 6 6-1 8 6 2 8 3 5-3 9-7 5-4 4-10 0-7-5-6-2-4-9 2-8-4-3 0-9 5-6Z"/></>,
  user: <><circle cx="12" cy="7" r="4"/><path d="M4 22v-2a8 8 0 0 1 16 0v2Z"/></>,
  lock: <><rect x="5" y="10" width="14" height="12" rx="3"/><path d="M8 10V6a4 4 0 0 1 8 0v4M12 15v3"/></>,
  calendar: <><rect x="3" y="5" width="18" height="16" rx="2"/><path d="M16 3v4M8 3v4M3 10h18M8 14h.01m4 0h.01m4 0h.01M8 17h.01m4 0h.01"/></>,
  pen: <><path d="m16 4 4 4M4 20l4-.8L20.8 6.4a1.7 1.7 0 0 0 0-2.4l-.8-.8a1.7 1.7 0 0 0-2.4 0L4.8 16Z"/><path d="M12 20h8"/></>,
  arrow: <path d="M4 12h16m-6-6 6 6-6 6"/>,
  back: <path d="M20 12H4m6-6-6 6 6 6"/>,
  down: <path d="M12 4v16m-6-6 6 6 6-6"/>,
  send: <><path d="m22 2-7 20-4-9-9-4Z"/><path d="m11 13 11-11"/></>,
  close: <path d="m6 6 12 12M6 18 18 6"/>,
  help: <><circle cx="12" cy="12" r="9"/><path d="M9.5 8a2.5 2.5 0 1 1 4 2c-1.5 1-1.5 1-1.5 3M12 17h.01"/></>,
  star: <path d="m12 2 3.1 6.3 6.9 1-5 4.9 1.2 6.9-6.2-3.3-6.2 3.3 1.2-6.9-5-4.9 6.9-1Z"/>,
  monitor: <><rect x="3" y="4" width="18" height="13" rx="2"/><path d="M8 21h8m-4-4v4"/></>,
  bell: <><path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9m-8 12a2 2 0 0 0 4 0"/></>,
  globe: <><circle cx="12" cy="12" r="9"/><path d="M3 12h18m-9-9a15 15 0 0 1 0 18 15 15 0 0 1 0-18Z"/></>,
  info: <><circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7h.01"/></>,
  search: <><circle cx="10" cy="10" r="7"/><path d="m15 15 6 6"/></>,
  plus: <path d="M12 5v14M5 12h14"/>,
  chevron: <path d="m9 5 7 7-7 7"/>,
  at: <><circle cx="12" cy="12" r="4"/><path d="M16 8v5a2.5 2.5 0 0 0 5 0v-1a9 9 0 1 0-3 6.7"/></>,
  briefcase: <><rect x="3" y="7" width="18" height="13" rx="2"/><path d="M8 7V5a1 1 0 0 1 1-1h6a1 1 0 0 1 1 1v2M3 12a26 26 0 0 0 18 0m-9 1v2"/></>,
  play: <path d="m8 4 13 8-13 8Z"/>, pause: <><path d="M8 4v16M16 4v16"/></>,
  check: <path d="m4 12 5 5L20 6"/>,
  volume: <><path d="M3 9v6h4l5 4V5L7 9Z"/><path d="M16 9a4 4 0 0 1 0 6m3-9a8 8 0 0 1 0 12"/></>,
  "volume-off": <><path d="M3 9v6h4l5 4V5L7 9Z"/><path d="m16 9 6 6m0-6-6 6"/></>,
};
export function Icon({ name, size = 20, ...props }) {
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.65" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" {...props}>{paths[name] || paths.chat}</svg>;
}
export function Brand({ onClick }) {
  const mark = <><svg width="37" height="35" viewBox="0 0 40 36" aria-hidden="true"><path fill="#8b9662" d="M19 29C3 31 0 20 2 18c11-2 18 3 17 11Z"/><path fill="#adb17e" d="M21 29C12 16 19 3 29 1c4 12-1 23-8 28Z"/><path fill="#697748" d="M21 29C21 17 29 8 38 7c-1 12-8 19-17 22Z"/><path stroke="#78814e" fill="none" d="M15 32 29 12"/></svg><span>Saathi</span></>;
  return onClick ? <button className="brand" onClick={onClick} aria-label="Saathi home">{mark}</button> : <span className="brand">{mark}</span>;
}
export function Portrait({ image = "friend.jpg", className = "" }) {
  return <img className={`portrait ${className}`} src={`${import.meta.env.BASE_URL}images/personas/${image}`} alt="" decoding="async" />;
}
export function MoodFace({ mood }) {
  return <span className={`mood-face${mood.tone ? ` tone-${mood.tone}` : ""}`} data-mood={mood.id}>
    <svg viewBox="0 0 24 24" width="25" height="25" fill="none" stroke="currentColor" strokeWidth="1.35" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <circle cx="12" cy="12" r="9.5"/><path d={mood.eyes}/><path d={mood.mouth}/>
    </svg>
  </span>;
}
export function Waveform({ animated = false }) {
  return <span className={`wave-bars ${animated ? "is-active" : ""}`} aria-hidden="true">{Array.from({ length: 28 }, (_, i) => <i key={i} style={{ "--bar-height": `${8 + ((i * 17 + 9) % 25)}px`, "--delay": `${i * 35}ms` }} />)}</span>;
}
