import { useState } from "react";
import Dialog from "../Dialog";
import { Icon, Portrait } from "../Ui";

export default function CompanionPicker({ setup, companions, loading, error, onRetry, onClose, onPreview }) {
  const { game } = setup;
  const [players, setPlayers] = useState(setup.players);
  const [picks, setPicks] = useState(setup.keys);
  const seats = players - 1;
  const eligible = new Set(companions.map(companion => companion.key));
  const selected = picks.filter(key => eligible.has(key));

  function changePlayers(count) {
    setPlayers(count);
    setPicks(selected.slice(0, count - 1));
  }

  function changeCompanion(key) {
    if (seats === 1) setPicks([key]);
    else if (selected.includes(key)) setPicks(selected.filter(pick => pick !== key));
    else if (selected.length < seats) setPicks([...selected, key]);
  }

  function submit(event) {
    event.preventDefault();
    if (selected.length === seats) onPreview({ game, players, keys: selected });
  }

  return <Dialog title={`Set up ${game.name}`} onClose={onClose} className="game-picker">
    <form onSubmit={submit} className="game-picker-form">
      <div className="game-picker-summary">
        <img src={game.image} alt=""/>
        <p>Pick your lineup to preview the match. The player count includes you.</p>
      </div>
      <fieldset className="game-picker-count">
        <legend>Total players</legend>
        <div className="game-count-options">
          {game.players.map(count => <label key={count}>
            <input className="sr-only" type="radio" name="game-player-count" value={count} checked={players === count} onChange={() => changePlayers(count)}/>
            <span>{count} players</span>
          </label>)}
        </div>
      </fieldset>
      <fieldset className="game-picker-companions" aria-describedby="game-seat-count">
        <legend>{seats === 1 ? "Choose a companion" : "Choose companions"}</legend>
        <p id="game-seat-count" className="game-seat-count" role="status">{selected.length} of {seats} {seats === 1 ? "companion" : "companions"} selected</p>
        {loading && !companions.length && <p role="status">Loading companions…</p>}
        {error && <p role="alert">{error} <button type="button" className="text-button" onClick={onRetry}>Try again</button></p>}
        {!loading && !error && !companions.length && <p>No companions are available for setup.</p>}
        {companions.length > 0 && <ul className="game-picker-roster">
          {companions.map(companion => {
            const checked = selected.includes(companion.key);
            const roleId = `game-role-${companion.key}`;
            return <li key={companion.key}><label className="game-picker-option">
              <input className="sr-only" type={seats === 1 ? "radio" : "checkbox"} name="game-companion" value={companion.key}
                checked={checked} disabled={seats > 1 && !checked && selected.length >= seats}
                onChange={() => changeCompanion(companion.key)} aria-label={companion.name} aria-describedby={roleId}/>
              <Portrait image={companion.image}/>
              <span className="picker-character"><strong>{companion.name}</strong><small id={roleId}>{companion.role}</small></span>
              <span className="picker-check" aria-hidden="true">{checked && <Icon name="check" size={14}/>}</span>
            </label></li>;
          })}
        </ul>}
      </fieldset>
      <div className="game-picker-actions">
        <button type="button" className="button soft" onClick={onClose}>Cancel</button>
        <button className="button primary game-primary" type="submit" disabled={selected.length !== seats}>Preview match <Icon name="arrow" size={16}/></button>
      </div>
    </form>
  </Dialog>;
}
