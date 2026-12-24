// Quiet drawings for Mood Insights: a sprig in daylight for the light theme, a moon and a few stars for the
// dark one. The stylesheet shows the one that fits the theme. Decoration only, hidden from assistive tech.
export default function MoodArt({ className = "" }) {
  return <svg className={`mood-art ${className}`} viewBox="0 0 160 120" aria-hidden="true" focusable="false">
    <g className="mood-art-day">
      <circle className="art-sun" cx="118" cy="34" r="22"/>
      <path className="art-stem" d="M38 112c6-26 18-48 40-70"/>
      <path className="art-stem" d="M58 74c-10-4-20-2-27 5M66 61c9-6 19-6 27-1M50 90c-9-1-16 3-21 9"/>
      <path className="art-leaf" d="M31 79c6-9 17-11 27-5-7 8-18 10-27 5Z"/>
      <path className="art-leaf art-leaf-light" d="M93 60c-7-8-18-9-27-1 8 6 19 7 27 1Z"/>
      <path className="art-leaf" d="M29 99c4-8 13-11 21-9-5 7-13 10-21 9Z"/>
      <path className="art-leaf art-leaf-light" d="M78 42c2-9 9-15 18-16-1 9-8 15-18 16Z"/>
    </g>
    <g className="mood-art-night">
      <path className="art-moon" d="M118 14a24 24 0 1 0 22 33 19 19 0 1 1-22-33Z"/>
      <path className="art-star" d="M52 30l1.6 4 4 1.6-4 1.6L52 41l-1.6-3.8-4-1.6 4-1.6Z"/>
      <path className="art-star" d="M84 64l1 2.6 2.6 1-2.6 1-1 2.6-1-2.6-2.6-1 2.6-1Z"/>
      <circle className="art-dot" cx="30" cy="62" r="1.4"/>
      <circle className="art-dot" cx="98" cy="96" r="1.2"/>
      <circle className="art-dot" cx="66" cy="16" r="1"/>
      <path className="art-hill" d="M0 120c26-16 52-20 80-14s54 4 80-8v22Z"/>
    </g>
  </svg>;
}
