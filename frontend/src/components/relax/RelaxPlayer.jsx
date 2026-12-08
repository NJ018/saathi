import { useState } from "react";
import { formatDuration } from "../../lib/state";
import { Icon, Portrait } from "../Ui";

export function RelaxScene({ environment, priority = false }) {
  return <img className="relax-scene-art" data-environment={environment.id} src={environment.image} alt="" decoding="async" fetchPriority={priority ? "high" : undefined}/>;
}

export default function RelaxPlayer({ activity, environment, environments, companion, onEnvironment, onCompanion, onExit, reducedMotion, motionControl }) {
  const [paused, setPaused] = useState(false);
  const progress = Math.round(activity.elapsed * 100 / activity.duration);

  return <>
    <header className="relax-player-header">
      <button className="relax-exit" onClick={onExit}><Icon name="back" size={18}/>Exit preview</button>
      {motionControl}
    </header>
    <div className="relax-player-layout">
      <section className="relax-player-stage" aria-labelledby="relax-player-title" data-paused={paused}>
        <RelaxScene environment={environment} priority/>
        <div className="relax-stage-top"><span>{environment.name}</span><span role="status">{paused ? "Preview paused" : "Player preview"}</span></div>
        <div className="relax-player-identity">
          {companion ? <div className="relax-player-portrait"><Portrait image={companion.image}/></div>
            : <span className="relax-player-solo"><Icon name={activity.icon} size={34}/></span>}
          <h1 id="relax-player-title">{activity.name}</h1>
          <p>{companion ? <>With <strong>{companion.name}</strong> · {companion.role}</> : "On your own"}</p>
        </div>
        <div className="relax-player-countdown">
          <p role="timer" aria-label="Sample time remaining">{formatDuration(activity.duration - activity.elapsed)}</p>
          <span>Sample time remaining</span>
          <div className="relax-player-progress">
            <progress aria-label="Sample session progress" value={activity.elapsed} max={activity.duration}/><span>{progress}%</span>
          </div>
        </div>
        <button type="button" className="relax-pause" disabled={reducedMotion} onClick={() => setPaused(value => !value)}>
          <Icon name={paused ? "play" : "pause"} size={19}/>{paused ? "Resume preview" : "Pause preview"}
        </button>
      </section>
      <aside className="relax-player-details" aria-label="Player settings">
        <section className="relax-detail-card relax-player-settings" aria-labelledby="relax-settings-title">
          <h2 id="relax-settings-title">Your setting</h2>
          <label>Environment<select value={environment.id} onChange={event => onEnvironment(event.target.value)}>
            {environments.map(option => <option key={option.id} value={option.id}>{option.name}</option>)}
          </select></label>
          <button className="button soft" onClick={onCompanion}><Icon name="people" size={18}/>Change companion</button>
        </section>
        {activity.breakMinutes && <section className="relax-detail-card" aria-labelledby="relax-pomodoro-title">
          <h2 id="relax-pomodoro-title">Pomodoro preview</h2>
          <dl className="relax-pomodoro"><div><dt>Focus</dt><dd>{activity.duration / 60} min</dd></div><div><dt>Short break</dt><dd>{activity.breakMinutes} min</dd></div></dl>
        </section>}
        <section className="relax-detail-card relax-audio-settings" aria-labelledby="relax-audio-title">
          <h2 id="relax-audio-title"><Icon name="volume" size={20}/>Audio controls</h2>
          <p>Playback will be available in future activities.</p>
          <div className="relax-audio-actions"><button className="icon-button" aria-label="Play audio" disabled><Icon name="play" size={18}/></button>
            <button className="icon-button" aria-label="Mute audio" disabled><Icon name="volume-off" size={18}/></button>
            <label className="sr-only" htmlFor="relax-audio-volume">Volume</label><input id="relax-audio-volume" type="range" min="0" max="100" value="50" readOnly disabled/>
          </div>
        </section>
        <p className="relax-player-note"><Icon name="info" size={17}/>The timer and progress show a sample moment. {reducedMotion ? "Reduced motion keeps the scene still." : "Pause controls the scene animation."}</p>
      </aside>
    </div>
  </>;
}
