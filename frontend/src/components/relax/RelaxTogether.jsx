import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { relaxActivities, relaxEnvironments } from "../../lib/relaxPreviews";
import { Icon } from "../Ui";
import RelaxPlayer, { RelaxScene } from "./RelaxPlayer";
import RelaxSetup from "./RelaxSetup";

const motionQuery = "(prefers-reduced-motion: reduce)";
const featured = relaxActivities[0];

function useSystemMotion() {
  const [reduced, setReduced] = useState(() => window.matchMedia?.(motionQuery).matches ?? false);
  useEffect(() => {
    const query = window.matchMedia?.(motionQuery);
    if (!query) return;
    const update = () => setReduced(query.matches);
    query.addEventListener("change", update);
    update();
    return () => query.removeEventListener("change", update);
  }, []);
  return reduced;
}

function MotionControl({ reducedMotion, systemMotion, onMotion }) {
  const id = useId();
  return <label className="relax-motion preference-toggle">
    <span><strong>Reduce motion</strong>{systemMotion && <small id={id}>Following your device</small>}</span>
    <input type="checkbox" role="switch" aria-label="Reduce motion" checked={reducedMotion} disabled={systemMotion} aria-describedby={systemMotion ? id : undefined}
      onChange={event => onMotion(event.target.checked)}/><i aria-hidden="true"/>
  </label>;
}

function Environments({ selected, onChange }) {
  const name = useId();
  return <fieldset className="relax-environments">
    <legend>Set the scene</legend>
    <div className="relax-environment-grid">
      {relaxEnvironments.map(environment => <label className="relax-environment" key={environment.id}>
        <input className="sr-only" type="radio" name={name} checked={environment.id === selected} onChange={() => onChange(environment.id)}/>
        <img src={environment.thumbnail} alt="" decoding="async"/>
        <span>{environment.name}</span>
        {environment.id === selected && <Icon className="relax-environment-check" name="check" size={14}/>}
      </label>)}
    </div>
  </fieldset>;
}

function ActivityCard({ activity, onSelect }) {
  return <article className="relax-activity-card" data-tone={activity.tone}>
    <span className="relax-activity-icon"><Icon name={activity.icon} size={22}/></span>
    <h3>{activity.name}</h3><p>{activity.description}</p>
    <button className="relax-text-button" data-relax-trigger={activity.id} aria-label={`Preview ${activity.name}`} onClick={() => onSelect(activity, activity.id)}>
      Preview <Icon name="arrow" size={15}/>
    </button>
  </article>;
}

export default function RelaxTogether({ companions, loading, error, onRetry, reduceMotion, onMotion }) {
  const systemMotion = useSystemMotion();
  const reduced = reduceMotion || systemMotion;
  const [environmentId, setEnvironment] = useState(relaxEnvironments[0].id);
  const [preferred, setPreferred] = useState("");
  const [setup, setSetup] = useState(null);
  const [activity, setActivity] = useState(null);
  const page = useRef(null);
  const libraryPosition = useRef(0);
  const returnTrigger = useRef("");
  const wasPlayer = useRef(false);
  const showsPlayer = Boolean(activity);
  const environment = relaxEnvironments.find(item => item.id === environmentId) ?? relaxEnvironments[0];
  const companion = companions.find(item => item.key === preferred);
  const motionControl = <MotionControl reducedMotion={reduced} systemMotion={systemMotion} onMotion={onMotion}/>;

  useLayoutEffect(() => {
    if (showsPlayer === wasPlayer.current) return;
    page.current.scrollTop = showsPlayer ? 0 : libraryPosition.current;
    const target = showsPlayer ? page.current : page.current.querySelector(`[data-relax-trigger="${returnTrigger.current}"]`);
    target?.focus({ preventScroll: true });
    wasPlayer.current = showsPlayer;
  }, [showsPlayer]);

  function chooseActivity(next, trigger) {
    libraryPosition.current = page.current.scrollTop;
    returnTrigger.current = trigger;
    setSetup(next);
  }

  function openPlayer(key) {
    setPreferred(key);
    setActivity(setup);
    setSetup(null);
  }

  return <main className="screen-page relax-page" ref={page} tabIndex={-1} data-reduce-motion={reduced}>
    <div className="relax-content">
      {activity ? <RelaxPlayer key={activity.id} activity={activity} environment={environment} environments={relaxEnvironments}
        companion={companion} onEnvironment={setEnvironment} onCompanion={() => setSetup(activity)} onExit={() => setActivity(null)}
        reducedMotion={reduced} motionControl={motionControl}/>
        : <>
          <header className="relax-heading">
            <div><h1>Relax Together</h1><p>Find a quiet moment, on your own or with a companion.</p></div>
            {motionControl}
          </header>
          <section className="relax-hero" aria-labelledby="relax-feature-title">
            <RelaxScene environment={environment} priority/>
            <div className="relax-hero-copy">
              <span className="relax-preview-badge">Featured preview</span>
              <h2 id="relax-feature-title">A moment to breathe</h2>
              <p>Picture a gentle breathing session in a setting you choose.</p>
              <button data-relax-trigger="featured" className="relax-feature-cta" onClick={() => chooseActivity(featured, "featured")}>
                <Icon name="wind" size={18}/>Preview breathing<Icon name="arrow" size={16}/>
              </button>
            </div>
            <span className="relax-hero-environment"><Icon name="leaf" size={15}/>{environment.name}</span>
          </section>
          <Environments selected={environment.id} onChange={setEnvironment}/>
          <section className="relax-library" aria-labelledby="relax-library-title">
            <header><h2 id="relax-library-title">Choose an activity</h2><span>Preview</span></header>
            <div className="relax-activity-grid">{relaxActivities.map(option => <ActivityCard key={option.id} activity={option} onSelect={chooseActivity}/>)}</div>
          </section>
        </>}
    </div>
    {setup && <RelaxSetup key={setup.id} activity={setup} environment={environment} companions={companions} preferred={companion?.key ?? ""}
      loading={loading} error={error} onRetry={onRetry} onPreview={openPlayer} onClose={() => setSetup(null)}/>}
  </main>;
}
