import { useEffect, useId, useRef, useState } from "react";
import { gameById } from "../../../lib/games";
import { MODES, modeByKey } from "../../../lib/games/loveTalk";
import { Icon, Portrait } from "../../Ui";
import LoveTalkTable from "./LoveTalkTable";

const game = gameById.get("love-talk");

// A design preview with no engine behind it: nothing here sends a request or saves anything.
// The partner is the one the app already chose for this account (`partnerOf`); there is no
// other way in, so eligibility stays exactly where it is.
export default function LoveTalkPreview({ partner, profileName, loading, error, onRetry, onBack }) {
  const [chosen, setChosen] = useState(null);
  const [playing, setPlaying] = useState(false);
  const heading = useRef(null);

  // Each screen starts at its heading, which also brings it into view.
  useEffect(() => { heading.current?.focus(); }, [playing, Boolean(partner)]);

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

  if (playing) return <LoveTalkTable mode={modeByKey.get(chosen)} partner={partner} profileName={profileName}
    heading={heading} onModes={() => setPlaying(false)} onExit={onBack}/>;

  return <div className="love-talk">
    {back}
    <Hero heading={heading}>
      <Couple partner={partner} profileName={profileName}/>
      <p>A private game for you and {partner.name}. Pick the kind of question you’d like to talk about.</p>
    </Hero>
    <form className="love-talk-modes" onSubmit={event => { event.preventDefault(); if (chosen) setPlaying(true); }}>
      <fieldset>
        <legend className="game-section-heading"><h2>Choose a game mode</h2></legend>
        <div className="love-talk-mode-grid">
          {MODES.map(mode => <ModeCard key={mode.key} mode={mode} checked={chosen === mode.key} onChoose={setChosen}/>)}
        </div>
      </fieldset>
      <div className="love-talk-start">
        <button className="button primary game-primary" type="submit" disabled={!chosen}>Start Game <Icon name="arrow" size={16}/></button>
        <p>{chosen ? `${modeByKey.get(chosen).name}, with ${partner.name}.` : "Choose a mode to start."} In this preview the questions
          and {partner.name}’s answers are written samples, and nothing is sent or saved.</p>
      </div>
    </form>
  </div>;
}

function Hero({ heading, children }) {
  return <header className="game-feature game-match-header game-tone-rose love-talk-hero">
    <div className="game-feature-copy">
      <span className="game-tag">Preview</span>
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
