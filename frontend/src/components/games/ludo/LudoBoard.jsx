import { boardCells, boardPosition, tokenCell, tokenLayout, yards, yardSlots } from "../../../lib/games/ludoBoard";
import { Icon } from "../../Ui";

function sameCell(a, b) { return b && a.row === b.row && a.col === b.col; }

function sameToken(a, seat, token) { return a?.seat === seat && a.token === token; }

// Tokens are small on a phone, so a tap this close to the middle of one counts: half of a 44px target.
const REACH = 22;

// Draws the position it is given. `choices` are the user's tokens the server says can move, and
// `targets` where they could land. `scene` is the frame of playback being shown, if any, and `time`
// how long it lasts.
export default function LudoBoard({ colours, tokens, choices = [], hintFor, targets = [], scene, time, onAim, onMove }) {
  const { stage, landed, picked, moving, captured, cheer } = scene ?? {};
  const destinations = targets.map(progress => tokenCell(colours[0], progress));
  const last = landed ? { colour: colours[landed.seat], ...tokenCell(colours[landed.seat], landed.progress) } : null;

  function motion(seat, token) {
    if (stage === "hop" && sameToken(moving, seat, token)) return " ludo-token-hopping";
    if (stage === "home" && sameToken(moving, seat, token)) return " ludo-token-arrived";
    if (sameToken(picked, seat, token)) return " ludo-token-picked";
    return captured?.some(victim => sameToken(victim, seat, token)) ? " ludo-token-captured" : "";
  }

  function tapNearest(event) {
    if (event.target.closest("button")) return;   // the token itself was tapped
    const near = [...event.currentTarget.querySelectorAll(".ludo-token-ready")].map(token => {
      const box = token.getBoundingClientRect();
      return { token, away: Math.hypot(event.clientX - box.left - box.width / 2, event.clientY - box.top - box.height / 2) };
    }).sort((a, b) => a.away - b.away)[0];
    if (near?.away <= REACH) near.token.click();
  }

  return <div className="ludo-board-frame" style={scene ? { "--step": `${time}ms`, "--cheer": cheer } : undefined}>
    <div className="ludo-board" role="group" aria-label="Ludo board" data-board-size="15" onClick={tapNearest}>
      <div className="ludo-grid" aria-hidden="true">
        {boardCells.map(cell => <span key={`${cell.row}:${cell.col}`} data-cell={`${cell.row}:${cell.col}`}
          className={`ludo-cell${cell.colour ? ` ludo-${cell.colour}` : ""}${destinations.some(spot => sameCell(cell, spot)) ? ` ludo-destination ludo-${colours[0]}` : ""}${sameCell(cell, last) ? ` ludo-landed ludo-${last.colour}` : ""}`}>
          {cell.start != null && <Icon className="ludo-start" name="arrow" style={{ rotate: `${cell.start * 90}deg` }}/>}
          {cell.safe && <Icon className="ludo-safe" name="star"/>}
        </span>)}
      </div>
      {yards.map(yard => <div className={`ludo-yard ludo-${yard.colour}${colours.includes(yard.colour) ? "" : " ludo-yard-empty"}`} style={boardPosition(yard)} key={yard.colour} aria-hidden="true"/>)}
      {yards.flatMap(yard => yardSlots(yard).map((position, index) => <span key={`${yard.colour}:${index}`} className={`ludo-slot ludo-${yard.colour}`} style={boardPosition(position)} aria-hidden="true"/>))}
      <div className={`ludo-centre${stage === "home" ? ` ludo-centre-arrival ludo-${last.colour}` : ""}`} aria-hidden="true"/>
      {tokenLayout(colours, tokens).map(({ seat, token, colour, centre, stacked }) => {
        const canMove = seat === 0 && choices.includes(token);
        return <button type="button" key={`${seat}:${token}`} style={boardPosition(centre)} data-token={`${colour}:${token}`}
          className={`ludo-token ludo-${colour}${stacked ? " ludo-token-stacked" : ""}${canMove ? " ludo-token-ready" : ""}${motion(seat, token)}`}
          disabled={!canMove} aria-hidden={!canMove} aria-label={`Move token ${token + 1}, ${canMove ? hintFor(token) : "not now"}`}
          onClick={() => onMove(token)} onMouseEnter={() => onAim(token)} onMouseLeave={() => onAim(null)}
          onFocus={event => { if (event.target.matches(":focus-visible")) onAim(token); }} onBlur={() => onAim(null)}>
          <span className="ludo-token-body"/><span className="ludo-token-top"/>
        </button>;
      })}
    </div>
  </div>;
}
