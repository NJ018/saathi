import { useEffect, useRef } from "react";
import { countsText, modeOf } from "../../../lib/games/loveTalk";
import { durationText } from "../../../lib/games/truthOrDare";

// The end of a game: the mode, how many scenarios came up and how long it lasted, and what to do next. Nobody is
// scored and agreeing is never counted. The scenarios, choices and conversation aren't kept once a game ends, so
// there is nothing to look back through.
export default function LoveTalkResult({ match, partner, busy, onRematch, onChangeMode, onExit }) {
  const title = useRef(null);
  const { position } = match;
  const finished = match.status === "completed";
  const mode = modeOf(position.mode);
  const duration = durationText(position.duration_s);

  useEffect(() => { title.current?.focus({ preventScroll: true }); }, []);

  return <section className="game-dice-panel ludo-result tod-result love-talk-result" aria-labelledby="love-talk-result-title">
    <div>
      <h2 id="love-talk-result-title" ref={title} tabIndex={-1}>{finished ? "Thanks for playing" : "Game ended early"}</h2>
      <dl className="love-talk-summary">
        {mode && <div><dt>Mode</dt><dd>{mode.name}</dd></div>}
        <div><dt>Scenarios explored</dt><dd>{countsText(position.counts)}</dd></div>
        {duration && <div><dt>Time together</dt><dd>{duration}</dd></div>}
      </dl>
      <p className="tod-result-note">There are no right answers and no winners, just what you and {partner} each think.
        What was chosen and said isn’t kept once a game ends, only these counts.</p>
    </div>
    <div className="game-result-actions">
      <button className="button primary game-primary" onClick={onRematch} disabled={busy}>Play again</button>
      <button className="button soft" onClick={onChangeMode} disabled={busy}>Change mode</button>
      <button className="button soft" onClick={onExit}>Back to games</button>
    </div>
  </section>;
}
