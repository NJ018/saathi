import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { activities, activityById, contentLanguage, environmentById, environments } from "../../lib/relax/catalog";
import { clock, remainingAt, spoken } from "../../lib/relax/timer";
import Dialog from "../Dialog";
import { Icon } from "../Ui";
import RelaxPlayer, { RelaxScene } from "./RelaxPlayer";
import RelaxHistory from "./RelaxHistory";
import RelaxSetup from "./RelaxSetup";
import useRelaxSession, { isOpen, useNow } from "./useRelaxSession";

const motionQuery = "(prefers-reduced-motion: reduce)";
const featured = activities[0];
// Activities that work end to end. Any added later stays labelled as a preview until it does.
export const PLAYABLE = new Set(["breathing", "story", "ambient", "relaxation", "gratitude", "quiet", "focus", "study"]);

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

// `following` says why the switch can't be turned off here: the device, or Settings for the whole app.
function MotionControl({ reducedMotion, following, onMotion }) {
  const id = useId();
  return <label className="relax-motion preference-toggle">
    <span><strong>Reduce motion</strong>{following && <small id={id}>{following}</small>}</span>
    <input type="checkbox" role="switch" aria-label="Reduce motion" checked={reducedMotion} disabled={Boolean(following)} aria-describedby={following ? id : undefined}
      onChange={event => onMotion(event.target.checked)}/><i aria-hidden="true"/>
  </label>;
}

function Environments({ selected, onChange }) {
  const name = useId();
  return <fieldset className="relax-environments">
    <legend>Set the scene</legend>
    <div className="relax-environment-grid">
      {environments.map(environment => <label className="relax-environment" key={environment.id}>
        <input className="sr-only" type="radio" name={name} checked={environment.id === selected} onChange={() => onChange(environment.id)}/>
        <img src={environment.thumbnail} alt="" decoding="async"/>
        <span>{environment.name}</span>
        {environment.id === selected && <Icon className="relax-environment-check" name="check" size={14}/>}
      </label>)}
    </div>
  </fieldset>;
}

function ActivityCard({ activity, disabled, onSelect }) {
  const playable = PLAYABLE.has(activity.id);
  return <article className="relax-activity-card" data-tone={activity.tone}>
    <span className="relax-activity-icon"><Icon name={activity.icon} size={22}/></span>
    {!playable && <span className="relax-card-badge">Preview</span>}
    <h3>{activity.name}</h3><p>{activity.description}</p>
    {playable ? <button className="relax-text-button" data-relax-trigger={activity.id} aria-label={`Start ${activity.name}`} disabled={disabled}
      onClick={() => onSelect(activity, activity.id)}>Start <Icon name="arrow" size={15}/></button>
      : <span className="relax-text-button" aria-disabled="true">Coming soon</span>}
  </article>;
}

function ResumeCard({ session, receivedAt, companion, busy, onResume, onEnd }) {
  const activity = activityById(session.activity);
  const now = useNow(session.status === "running", 1000);
  const remaining = remainingAt(session, receivedAt, now);
  const status = { running: "In progress", paused: "Paused", waiting: "Waiting for you", ready: "Ready to start" }[session.status];
  return <section className="relax-resume" aria-labelledby="relax-resume-title" data-tone={activity.tone}>
    <span className="relax-activity-icon"><Icon name={activity.icon} size={22}/></span>
    <div>
      <h2 id="relax-resume-title">{activity.name}</h2>
      <p>{status}{remaining != null && session.status !== "waiting" ? ` · ${clock(remaining)} left` : ""}{companion ? ` · with ${companion.name}` : ""}</p>
    </div>
    <div className="relax-resume-actions">
      <button type="button" className="button primary" data-relax-trigger="resume" onClick={onResume}>Resume <Icon name="arrow" size={15}/></button>
      <button type="button" className="button soft" disabled={Boolean(busy)} onClick={onEnd}>End it</button>
    </div>
  </section>;
}

function AwayNotice({ session, onDismiss }) {
  const activity = activityById(session.activity);
  const time = session.activity === "study" ? (session.progress.focus_ms ?? 0) + (session.progress.break_ms ?? 0) : session.elapsed_ms;
  return <section className="relax-away" role="status">
    <Icon name="clock" size={18}/>
    <p>Your {activity.name.toLowerCase()} session finished while you were away ({spoken(time)}). It's in your history.</p>
    <button type="button" className="icon-button" aria-label="Dismiss" onClick={onDismiss}><Icon name="close" size={16}/></button>
  </section>;
}

// Activities another screen may open by link (`?activity=<id>`, from Mood Insights' suggestions). A link opens
// the activity's setup and nothing more: it never starts a session or plays a sound. Any other ID is ignored.
export const LINKABLE_ACTIVITIES = ["breathing", "relaxation", "ambient", "gratitude", "quiet", "focus"];

export default function RelaxTogether({ accountId, companions, language, loading, error, onRetry, reduceMotion, onMotion,
  appReduceMotion = false, requested = null, onRequestHandled = () => {} }) {
  const systemMotion = useSystemMotion();
  const reduced = reduceMotion || systemMotion || appReduceMotion;
  const relax = useRelaxSession(accountId);
  const { session, catalog } = relax;
  const [environmentId, setEnvironment] = useState(environments[0].id);
  const [preferred, setPreferred] = useState("");
  const [setup, setSetup] = useState(null);
  const [blocked, setBlocked] = useState(null);
  const [playerOpen, setPlayerOpen] = useState(false);
  const page = useRef(null);
  const libraryPosition = useRef(0);
  const returnTrigger = useRef("");
  const wasPlayer = useRef(false);
  const showsPlayer = Boolean(playerOpen && session && catalog);
  const environment = environmentById(showsPlayer ? session.environment : environmentId);
  const sessionCompanion = companions.find(item => item.key === session?.companion);
  const motionControl = <MotionControl reducedMotion={reduced} onMotion={onMotion}
    following={systemMotion ? "Following your device" : appReduceMotion ? "Reduced for all of JoySide AI in Settings" : null}/>;

  useLayoutEffect(() => {
    if (showsPlayer === wasPlayer.current) return;
    page.current.scrollTop = showsPlayer ? 0 : libraryPosition.current;
    const target = showsPlayer ? page.current : page.current.querySelector(`[data-relax-trigger="${returnTrigger.current}"]`);
    target?.focus({ preventScroll: true });
    wasPlayer.current = showsPlayer;
  }, [showsPlayer]);

  // A session another tab finished or deleted takes this page back to the library.
  useEffect(() => { if (!session) setPlayerOpen(false); }, [session]);

  // A linked activity waits until the catalogue is here and the open session, if any, is known.
  useEffect(() => {
    if (!requested) return;
    if (!LINKABLE_ACTIVITIES.includes(requested)) { onRequestHandled(); return; }
    if (!catalog || !relax.restored) return;
    onRequestHandled();
    const activity = activities.find(item => item.id === requested);
    returnTrigger.current = activity.id;
    if (isOpen(session)) setBlocked(activity);
    else setSetup(activity);
  }, [requested, catalog, relax.restored]);

  function chooseActivity(next, trigger) {
    libraryPosition.current = page.current.scrollTop;
    returnTrigger.current = trigger;
    relax.clearError();
    if (isOpen(session)) setBlocked(next);
    else setSetup(next);
  }

  async function start(body) {
    setPreferred(body.companion ?? "");
    const wanted = setup;
    const { session: created, error: problem } = await relax.create(body);
    if (created) {
      setSetup(null);
      setPlayerOpen(true);
    } else if (problem?.code === "session_open") {
      // Opened in another tab since this page last looked.
      setSetup(null);
      relax.clearError();
      setBlocked(wanted);
    }
  }

  async function endAndChoose() {
    const next = blocked;
    setBlocked(null);
    const ended = await relax.act("end");
    if (ended) { relax.clear(); setSetup(next); }
  }

  function exitPlayer() {
    setPlayerOpen(false);
    if (session && !isOpen(session)) relax.clear();
  }

  function again() {
    const activity = activityById(session.activity);
    returnTrigger.current = activity.id;
    relax.clear();
    setPlayerOpen(false);
    setSetup(activity);
  }

  return <main className="screen-page relax-page" ref={page} tabIndex={-1} data-reduce-motion={reduced}>
    <div className="relax-content">
      {showsPlayer ? <RelaxPlayer key={session.id} accountId={accountId} session={session} receivedAt={relax.receivedAt} catalog={catalog}
        activity={activityById(session.activity)} environment={environment} environments={environments} companion={sessionCompanion}
        busy={relax.busy} error={relax.error} onAction={relax.act} onPatch={relax.patch} onEncourage={relax.encourage}
        onExit={exitPlayer} onAgain={again} reducedMotion={reduced} motionControl={motionControl}
        claimAudio={relax.claimAudio} onOtherAudio={relax.onOtherAudio}/>
        : <>
          <header className="relax-heading">
            <div><h1>Relax Together</h1><p>Find a quiet moment, on your own or with a companion.</p></div>
            {motionControl}
          </header>
          {relax.catalogError && <p className="relax-load-error" role="alert">{relax.catalogError} <button type="button" className="text-button" onClick={relax.retryCatalog}>Try again</button></p>}
          {relax.awayNotice && <AwayNotice session={relax.awayNotice} onDismiss={relax.dismissAway}/>}
          {isOpen(session) && <ResumeCard session={session} receivedAt={relax.receivedAt} companion={sessionCompanion} busy={relax.busy}
            onResume={() => { returnTrigger.current = "resume"; setPlayerOpen(true); }} onEnd={() => relax.act("end").then(value => value && relax.clear())}/>}
          {!showsPlayer && relax.error && !setup && <p className="relax-load-error" role="alert">{relax.error}</p>}
          <section className="relax-hero" aria-labelledby="relax-feature-title">
            <RelaxScene environment={environment} priority/>
            <div className="relax-hero-copy">
              <span className="relax-preview-badge">Featured</span>
              <h2 id="relax-feature-title">A moment to breathe</h2>
              <p>A few minutes of slow, comfortable breathing in a setting you choose.</p>
              <button data-relax-trigger="featured" className="relax-feature-cta" disabled={!catalog} onClick={() => chooseActivity(featured, "featured")}>
                <Icon name="wind" size={18}/>Start breathing<Icon name="arrow" size={16}/>
              </button>
            </div>
            <span className="relax-hero-environment"><Icon name="leaf" size={15}/>{environment.name}</span>
          </section>
          <Environments selected={environment.id} onChange={setEnvironment}/>
          <section className="relax-library" aria-labelledby="relax-library-title">
            <header><h2 id="relax-library-title">Choose an activity</h2></header>
            <div className="relax-activity-grid">{activities.map(option => <ActivityCard key={option.id} activity={option} disabled={!catalog} onSelect={chooseActivity}/>)}</div>
          </section>
          <RelaxHistory accountId={accountId} refreshKey={session ? `${session.id}:${session.status}` : ""}
            openSession={isOpen(session) ? session.id : null}/>
        </>}
    </div>
    {setup && catalog && <RelaxSetup key={setup.id} accountId={accountId} activity={setup} catalog={catalog} environment={environmentById(environmentId)} companions={companions}
      preferred={companions.some(item => item.key === preferred) ? preferred : ""} language={contentLanguage(language)}
      loading={loading} error={error} onRetry={onRetry} busy={relax.busy === "create"} problem={relax.error}
      onStart={start} onClose={() => { setSetup(null); relax.clearError(); }}/>}
    {blocked && session && <Dialog title="Another session is still open" className="relax-setup relax-blocked" onClose={() => setBlocked(null)}>
      <p>Your {activityById(session.activity).name.toLowerCase()} session hasn't finished. Resume it, or end it to start {blocked.name.toLowerCase()}.</p>
      <div className="relax-setup-actions">
        <button type="button" className="button soft" onClick={() => setBlocked(null)}>Cancel</button>
        <button type="button" className="button soft" onClick={() => { setBlocked(null); setPlayerOpen(true); }}>Resume it</button>
        <button type="button" className="button primary" disabled={Boolean(relax.busy)} onClick={endAndChoose}>End it and continue</button>
      </div>
    </Dialog>}
  </main>;
}
