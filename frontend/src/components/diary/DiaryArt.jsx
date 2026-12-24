// Decorative drawings for My Diary. Inline SVG coloured from diary.css, so both themes share one drawing
// and nothing is fetched. Every piece is hidden from assistive technology and never depends on entry content.

const leaf = "M0 0C5-5 13-5 18 0C13 5 5 5 0 0Z";
const blade = "M0 0C9-3 19-12 26-25C16-17 7-9 0 0Z";

// Buds of a lavender spike, from its tip down the stem.
function Lavender({ x, y, length, lean = 0, buds = 7 }) {
  return <g className="art-bud">{Array.from({ length: buds }, (_, index) => {
    const t = index / (buds - 1);
    const side = index % 2 ? 1 : -1;
    return <ellipse key={index} cx={x + lean * (1 - t) + side * 2.1} cy={y + t * length} rx={2.1 + t * .5} ry={3.6 + t * .6}
      transform={`rotate(${side * 24} ${x + lean * (1 - t) + side * 2.1} ${y + t * length})`}/>;
  })}</g>;
}

export function Sprig({ className = "" }) {
  return <svg className={`diary-art diary-sprig ${className}`} viewBox="0 0 48 64" aria-hidden="true" focusable="false">
    <path className="art-stem" d="M23 63C22 49 24 31 29 8"/>
    <g className="art-leaf">
      <path d={leaf} transform="translate(23 52) rotate(-152) scale(.9)"/>
      <path d={leaf} transform="translate(23 46) rotate(-32)"/>
      <path d={leaf} transform="translate(24 36) rotate(-156) scale(.8)"/>
      <path d={leaf} transform="translate(25.5 30) rotate(-38) scale(.7)"/>
    </g>
    <Lavender x={29} y={6} length={16} lean={-1} buds={5}/>
  </svg>;
}

// Lavender in daylight for the light theme; a moonlit ridge with one lit window for the dark theme.
export function PromptArt() {
  return <svg className="diary-art diary-prompt-art" viewBox="0 0 280 180" preserveAspectRatio="xMaxYMax meet" aria-hidden="true" focusable="false">
    <g className="diary-art-day">
      <circle className="art-sun" cx="210" cy="64" r="42"/>
      <path className="art-ground" d="M86 180C136 162 218 158 280 166V180Z"/>
      <g className="art-stem">
        <path d="M197 180C198 146 201 108 205 74"/>
        <path d="M215 180C218 140 224 96 231 56"/>
        <path d="M236 180C240 150 247 118 256 88"/>
        <path d="M156 180C158 156 163 134 172 114"/>
      </g>
      <Lavender x={205} y={58} length={30} lean={-1}/>
      <Lavender x={231} y={38} length={34} lean={-2} buds={8}/>
      <Lavender x={256} y={72} length={26} lean={-2} buds={6}/>
      <g className="art-leaf">
        <path d={blade} transform="translate(198 178) scale(-1 1)"/>
        <path d={blade} transform="translate(214 178) scale(1.1)"/>
        <path d={blade} transform="translate(236 178) scale(.9)"/>
        <circle cx="165" cy="150" r="6"/><circle cx="153" cy="140" r="5.2"/><circle cx="169" cy="128" r="4.6"/><circle cx="160" cy="120" r="4"/>
      </g>
    </g>
    <g className="diary-art-night">
      <circle className="art-glow" cx="214" cy="54" r="38"/>
      <path className="art-moon" d="M12 3a9 9 0 1 0 9 9 7 7 0 0 1-9-9Z" transform="translate(190 30) scale(2)"/>
      <g className="art-star">
        <circle cx="150" cy="40" r="1.3"/><circle cx="172" cy="22" r="1"/><circle cx="256" cy="30" r="1.2"/><circle cx="246" cy="78" r=".9"/><circle cx="130" cy="74" r=".9"/>
        <path d="M268 54l1.2 3.3 3.3 1.2-3.3 1.2-1.2 3.3-1.2-3.3-3.3-1.2 3.3-1.2Z"/>
      </g>
      <path className="art-ridge-far" d="M96 180L146 122L172 140L210 100L246 130L280 108V180Z"/>
      <path className="art-ridge-near" d="M118 180L166 146L196 162L234 126L280 154V180Z"/>
      <circle className="art-lamp-glow" cx="236" cy="153" r="7"/>
      <path className="art-lamp" d="M234.5 151.5h3v4h-3Z"/>
    </g>
  </svg>;
}

export function CloudGlyph() {
  return <svg className="diary-cloud-glyph" viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" strokeWidth="1.6"
    strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
    <path d="M7 18h10.5a4 4 0 0 0 .6-7.95A6 6 0 0 0 6.6 9.2 4.4 4.4 0 0 0 7 18Z"/>
  </svg>;
}

// Empty states: an open book for a new journal, a magnifier for a search, a page for a chosen day and a
// heart for gratitude.
export function EmptyArt({ kind }) {
  return <svg className={`diary-art diary-empty-art diary-empty-art-${kind}`} viewBox="0 0 120 90" aria-hidden="true" focusable="false">
    <ellipse className="art-wash" cx="60" cy="50" rx="52" ry="36"/>
    {kind === "journal" && <>
      <path className="art-page" d="M60 32C48 25 31 25 18 29V75C31 71 48 71 60 77Z"/>
      <path className="art-page" d="M60 32C72 25 89 25 102 29V75C89 71 72 71 60 77Z"/>
      <path className="art-line" d="M27 39c8-2 16-2 24 1M27 47c8-2 16-2 24 1M27 55c8-2 13-2 18 0M69 40c8-3 16-3 24-1M69 48c8-3 16-3 24-1"/>
      <path className="art-stem" d="M95 74C94 58 96 40 101 22"/>
      <g className="art-leaf"><path d={leaf} transform="translate(95 62) rotate(-148) scale(.7)"/><path d={leaf} transform="translate(96 52) rotate(-34) scale(.7)"/></g>
      <Lavender x={101} y={16} length={14} lean={-1} buds={5}/>
    </>}
    {kind === "search" && <>
      <path className="art-page" d="M30 20H76L86 30V78H30Z"/>
      <path className="art-line" d="M39 34h30M39 43h38M39 52h22"/>
      <circle className="art-lens" cx="78" cy="56" r="13"/>
      <path className="art-handle" d="M88 66l11 11"/>
    </>}
    {kind === "day" && <>
      <rect className="art-page" x="30" y="22" width="60" height="56" rx="6"/>
      <path className="art-line" d="M30 36h60"/>
      <path className="art-ring" d="M44 16v12M76 16v12"/>
      <circle className="art-mark" cx="60" cy="57" r="9"/>
      <path className="art-stem" d="M92 80C92 70 94 60 98 50"/>
      <g className="art-leaf"><path d={leaf} transform="translate(92 72) rotate(-150) scale(.6)"/><path d={leaf} transform="translate(94 62) rotate(-36) scale(.6)"/></g>
    </>}
    {kind === "gratitude" && <>
      <path className="art-heart" d="M60 76C40 62 30 52 30 40a14 14 0 0 1 30-6 14 14 0 0 1 30 6c0 12-10 22-30 36Z"/>
      <path className="art-stem" d="M26 80C30 70 36 62 44 56"/>
      <g className="art-leaf"><path d={leaf} transform="translate(30 72) rotate(-112) scale(.7)"/><path d={leaf} transform="translate(36 64) rotate(-12) scale(.7)"/></g>
    </>}
  </svg>;
}
