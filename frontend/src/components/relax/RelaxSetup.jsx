import { useId, useState } from "react";
import Dialog from "../Dialog";
import { Icon, Portrait } from "../Ui";

export default function RelaxSetup({ activity, environment, companions, preferred, loading, error, onRetry, onClose, onPreview }) {
  const name = useId();
  const [selected, setSelected] = useState(preferred);
  const choice = companions.some(companion => companion.key === selected) ? selected : "";

  return <Dialog title={`Set up ${activity.name}`} className="relax-setup" onClose={onClose}>
    <form onSubmit={event => { event.preventDefault(); onPreview(choice); }}>
      <div className="relax-setup-scene">
        <img src={environment.thumbnail} alt=""/><div><strong>{environment.name}</strong><span>Activity preview</span></div>
      </div>
      <fieldset>
        <legend>Choose a companion</legend>
        {loading && <p role="status">Loading companions…</p>}
        {error && <p role="alert">{error} <button type="button" className="text-button" onClick={onRetry}>Try again</button></p>}
        <div className="relax-setup-roster">
          <label className="relax-setup-choice">
            <input className="sr-only" type="radio" name={name} checked={choice === ""} onChange={() => setSelected("")}/>
            <span className="relax-solo-icon"><Icon name="leaf" size={21}/></span><span><strong>On my own</strong><small>Solo preview</small></span>
            {choice === "" && <Icon name="check" size={16}/>}
          </label>
          {companions.map(companion => <label className="relax-setup-choice" key={companion.key}>
            <input className="sr-only" type="radio" name={name} value={companion.key} checked={choice === companion.key}
              onChange={() => setSelected(companion.key)} aria-label={companion.name}/>
            <Portrait image={companion.image}/><span><strong>{companion.name}</strong><small>{companion.role}</small></span>
            {choice === companion.key && <Icon name="check" size={16}/>}
          </label>)}
        </div>
      </fieldset>
      <footer className="relax-setup-actions">
        <button type="button" className="button soft" onClick={onClose}>Cancel</button>
        <button type="submit" className="button primary">Open player preview <Icon name="arrow" size={16}/></button>
      </footer>
    </form>
  </Dialog>;
}
