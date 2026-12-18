import { useEffect, useId, useRef, useState } from "react";
import { gameById } from "../../../lib/games";
import { LOVE_TALK, MODES, modeByKey, talkFailure } from "../../../lib/games/loveTalk";
import { Icon, Portrait } from "../../Ui";

const game = gameById.get(LOVE_TALK);

// Love Talk's start: choose a mode and the server creates the match. The partner is the one the app already
// chose for this account (`partnerOf`); there is no other way in, and the server checks again that it is a
// Partner companion and that the user is an adult.
export default function LoveTalkStart({ partner, profileName, loading, error, initialMode = null, onRetry, onBack, onStart }) {
  const [chosen, setChosen] = useState(initialMode);
  // A new id for each choice of mode; starting the same one again after a failure reuses it, so the server
  // creates the match at most once.
  const [requestId, setRequestId] = useState(() => crypto.randomUUID());
  const [starting, setStarting] = useState(false);
  const [startError, setStartError] = useState("");
  const heading = useRef(null);

  // The screen starts at its heading, which also brings it into view.
  useEffect(() => { heading.current?.focus(); }, [Boolean(partner)]);

  function choose(key) {
    if (key === chosen) return;
    setChosen(key);
    setRequestId(crypto.randomUUID());
    setStartError("");
  }

  async function start(event) {
    event.preventDefault();
    if (!chosen || starting) return;
    setStarting(true);
    setStartError("");
    try {
      await onStart({ game: LOVE_TALK, companion: partner.key, difficulty: "standard",
        love_talk: { mode: modeByKey.get(chosen).mode }, request_id: requestId });
    } catch (failure) {
      const text = talkFailure(failure);
      if (text) setStartError(text);
      setStarting(false);
    }
  }

  const back = <button className="game-back text-button" onClick={onBack}><Icon name="back" size={18}/>Back to games</button>;
  if (!partner) return <div className="love-talk">
    {back}
    <Hero heading={heading}>
      {loading ? <p role="status">Finding your partner…</p>
        : error ? <><p role="alert">{error}</p><button className="button soft" onClick={onRetry}>Try again</button></>
        : <p className="love-talk-unavailable">Love Talk is a game for you and your Partner companion. Partner companions are
          available from age 18, based on the age saved in your profile.</p>}
    </Hero>
  </div>;

  return <div className="love-talk">
    {back}
    <Hero heading={heading}>
      <Couple partner={partner} profileName={profileName}/>
      <p>A private game for you and {partner.name}. Pick the kind of question you’d like to talk about.</p>
    </Hero>
    <form className="love-talk-modes" onSubmit={start}>
      <fieldset disabled={starting}>
        <legend className="game-section-heading"><h2>Choose a game mode</h2></legend>
        <div className="love-talk-mode-grid">
          {MODES.map(mode => <ModeCard key={mode.key} mode={mode} checked={chosen === mode.key} onChoose={choose}/>)}
        </div>
      </fieldset>
      <div className="love-talk-start">
        <button className="button primary game-primary" type="submit" disabled={!chosen || starting}>
          {starting ? "Starting…" : "Start Game"} <Icon name="arrow" size={16}/></button>
        <p>{chosen ? `${modeByKey.get(chosen).name}, with ${partner.name}.` : "Choose a mode to start."} You both choose
          without seeing the other’s answer, then talk it over. Nobody scores or wins.</p>
      </div>
      {startError && <p className="game-picker-error" role="alert">{startError}</p>}
    </form>
  </div>;
}

function Hero({ heading, children }) {
  return <header className="game-feature game-match-header game-tone-rose love-talk-hero">
    <div className="game-feature-copy">
      <h1 ref={heading} tabIndex={-1}>Love Talk</h1>
      {children}
    </div>
    <div className="game-feature-art"><img src={game.image} alt=""/></div>
  </header>;
}

export function Couple({ partner, profileName }) {
  return <div className="love-talk-couple" role="group" aria-label="Players">
    <span className="love-talk-person">
      <span className="table-seat-avatar"><Icon name="user" size={20}/></span>
      <span><strong>{profileName || "You"}</strong><small>You</small></span>
    </span>
    <span className="love-talk-heart" aria-hidden="true"><Icon name="heart" size={13}/></span>
    <span className="love-talk-person">
      <Portrait image={partner.image}/>
      <span><strong>{partner.name}</strong><small>Your partner</small></span>
    </span>
  </div>;
}

function ModeCard({ mode, checked, onChoose }) {
  const about = useId();
  return <label className="love-talk-mode" data-mode={mode.key}>
    <input className="sr-only" type="radio" name="love-talk-mode" value={mode.key} checked={checked}
      aria-label={mode.name} aria-describedby={about} onChange={() => onChoose(mode.key)}/>
    <img className="love-talk-mode-art" src={mode.image} alt="" width="1200" height="428" decoding="async"/>
    <span className="love-talk-mode-copy">
      <strong>{mode.name}</strong>
      <small id={about}>{mode.description}</small>
    </span>
    <span className="love-talk-mode-check" aria-hidden="true"><Icon name="check" size={12}/></span>
  </label>;
}
