import { useEffect, useRef, useState } from "react";
import { markSeen, seenLine } from "../../lib/relax/session";
import { Icon, Portrait } from "../Ui";
import { BreathingPanel, Countdown, FocusPanel, Finished, GratitudePanel, RelaxationPanel, StudyPanel } from "./RelaxActivities";
import { CompanionWords, QuietPanel, ShareReflection } from "./RelaxQuiet";
import { AmbientPanel, SoundStrip, useAmbient } from "./RelaxSound";
import { StoryPanel } from "./RelaxStory";
import { isOpen } from "./useRelaxSession";

export function RelaxScene({ environment, priority = false }) {
  return <img className="relax-scene-art" data-environment={environment.id} src={environment.image} alt="" decoding="async" fetchPriority={priority ? "high" : undefined}/>;
}

// The companion's latest line, shown once: a line already seen in this browser, in any tab, isn't shown again.
function CompanionLine({ accountId, session, companion }) {
  const line = session.encouragement;
  const [shown, setShown] = useState(null);
  useEffect(() => {
    if (!line || !companion) return;
    if (seenLine(accountId, session.id, line.seq) && shown?.seq !== line.seq) return;
    markSeen(accountId, session.id, line.seq);
    setShown(line);
  }, [accountId, session.id, line, companion, shown?.seq]);
  if (!shown || !companion) return null;
  return <figure className="relax-companion-line">
    <blockquote>{shown.text}</blockquote>
    <figcaption>{companion.name}</figcaption>
  </figure>;
}

function Panel(props) {
  const { session, activity } = props;
  if (!isOpen(session)) return <Finished session={session} catalog={props.catalog} activity={activity}/>;
  switch (activity.id) {
    case "breathing": return <BreathingPanel {...props}/>;
    case "relaxation": return <RelaxationPanel {...props}/>;
    case "gratitude": return <GratitudePanel {...props} onFinish={() => props.onAction("finish")}
      share={props.companion ? text => <ShareReflection accountId={props.accountId} session={session} companion={props.companion} text={text}/> : null}/>;
    case "quiet": return <QuietPanel {...props}/>;
    case "focus": return <><FocusPanel {...props}/><SoundStrip {...props}/></>;
    case "study": return <><StudyPanel {...props}/><SoundStrip {...props}/></>;
    case "story": return <StoryPanel {...props}/>;
    case "ambient": return <AmbientPanel {...props}/>;
    default: return <Countdown session={session} receivedAt={props.receivedAt} label="Time"/>;
  }
}

export default function RelaxPlayer({ accountId, session, receivedAt, catalog, activity, environment, environments, companion,
  busy, error, onAction, onPatch, onEncourage, onExit, onAgain, reducedMotion, motionControl, claimAudio, onOtherAudio }) {
  const [confirmEnd, setConfirmEnd] = useState(false);
  const [zen, setZen] = useState(false);
  const zenButton = useRef(null);
  const controlsButton = useRef(null);
  const zenEntered = useRef(false);
  const open = isOpen(session);
  const ambient = useAmbient(accountId, { claimAudio, onOtherAudio });
  const { stop } = ambient;
  // A finished session's sound stops with it; closing the player stops it too (useAmbient cleans up).
  useEffect(() => { if (!open) stop(); }, [open, stop]);
  // Zen mode hides the settings and the app's navigation until Esc or Show controls. Focus follows the
  // button that replaces the one just pressed, and a finished session leaves Zen mode.
  useEffect(() => { if (!open) setZen(false); }, [open]);
  useEffect(() => {
    if (zen) { zenEntered.current = true; controlsButton.current?.focus(); }
    else if (zenEntered.current) zenButton.current?.focus();
    if (!zen) return undefined;
    const leave = event => { if (event.key === "Escape" && !event.defaultPrevented) setZen(false); };
    window.addEventListener("keydown", leave);
    return () => window.removeEventListener("keydown", leave);
  }, [zen]);
  const timed = session.phase_ms != null;
  const paused = session.status === "paused";
  const presence = companion && session.companion_available;
  const wording = { running: "In progress", paused: "Paused", waiting: "Waiting for you", ready: "Ready" }[session.status] ?? "Finished";

  return <>
    {zen ? <header className="relax-player-header relax-zen-header">
      <button ref={controlsButton} type="button" className="relax-exit" onClick={() => setZen(false)}><Icon name="layers" size={18}/>Show controls</button>
    </header>
      : <header className="relax-player-header">
        <button className="relax-exit" onClick={onExit}><Icon name="back" size={18}/>{open ? "Back to activities" : "Done"}</button>
        <div className="relax-player-header-tools">
          {open && <button ref={zenButton} type="button" className="relax-exit" onClick={() => setZen(true)}
            title="Hide everything but the activity. Press Esc to bring the controls back."><Icon name="moon" size={18}/>Zen mode</button>}
          {motionControl}
        </div>
      </header>}
    <div className="relax-player-layout" data-zen={zen}>
      <section className="relax-player-stage" aria-labelledby="relax-player-title" data-paused={paused || !open} data-activity={activity.id}>
        <RelaxScene environment={environment} priority/>
        <div className="relax-stage-top"><span>{environment.name}</span><span>{wording}</span></div>
        <div className="relax-player-identity">
          {presence ? <div className="relax-player-portrait"><Portrait image={companion.image}/></div>
            : <span className="relax-player-solo"><Icon name={activity.icon} size={34}/></span>}
          <h1 id="relax-player-title">{activity.name}</h1>
          <p>{presence ? <>With <strong>{companion.name}</strong> · {companion.role}</> : "On your own"}</p>
        </div>
        {presence && <CompanionLine accountId={accountId} session={session} companion={companion}/>}
        <Panel session={session} receivedAt={receivedAt} catalog={catalog} activity={activity} accountId={accountId}
          busy={busy} onAction={onAction} onPatch={onPatch} reducedMotion={reducedMotion} ambient={ambient}
          companion={presence ? companion : null} claimAudio={claimAudio}/>
        {error && <p className="relax-stage-error" role="alert">{error}</p>}
        {open && <div className="relax-controls">
          {timed && session.status !== "waiting" && <button type="button" className="relax-pause" disabled={Boolean(busy)}
            onClick={() => onAction(paused ? "resume" : "pause")}>
            <Icon name={paused ? "play" : "pause"} size={19}/>{paused ? "Resume" : "Pause"}</button>}
          {timed && <button type="button" className="relax-pause soft" disabled={Boolean(busy)} onClick={() => onAction("restart")}>
            <Icon name="restart" size={18}/>Restart</button>}
          <button type="button" className="relax-pause soft" disabled={Boolean(busy)} onClick={() => setConfirmEnd(true)}>
            <Icon name="stop" size={18}/>End session</button>
        </div>}
        {confirmEnd && open && <div className="relax-confirm" role="alertdialog" aria-label="End this session?">
          <p>End this session now? It will be saved as ended early.</p>
          <button type="button" className="relax-pause" onClick={() => { setConfirmEnd(false); onAction("end"); }}>End session</button>
          <button type="button" className="relax-pause soft" onClick={() => setConfirmEnd(false)}>Keep going</button>
        </div>}
        {!open && <div className="relax-controls">
          <button type="button" className="relax-pause" onClick={onAgain}><Icon name="restart" size={18}/>Start a new session</button>
          <button type="button" className="relax-pause soft" onClick={onExit}>Back to activities</button>
        </div>}
      </section>
      <aside className="relax-player-details" aria-label="Session settings" hidden={zen}>
        <section className="relax-detail-card relax-player-settings" aria-labelledby="relax-settings-title">
          <h2 id="relax-settings-title">Your setting</h2>
          <label>Scene<select value={environment.id} disabled={!open} onChange={event => onPatch({ environment: event.target.value })}>
            {environments.map(option => <option key={option.id} value={option.id}>{option.name}</option>)}
          </select></label>
          <p className="relax-player-note"><Icon name="info" size={17}/>Changing the scene doesn't touch the timer.</p>
        </section>
        {companion && <section className="relax-detail-card" aria-labelledby="relax-companion-title">
          <h2 id="relax-companion-title"><Icon name="heart" size={18}/>Companion</h2>
          {!session.companion_available ? <p className="relax-player-note">{companion.name} isn't available for this account any more, so this session continues on your own.</p>
            : session.config.encouragement === false ? <p className="relax-player-note">Encouragement is off for this session.</p>
              : <>
                <p className="relax-player-note">{companion.name} offers a short line at the start, at breaks and at the end. These are written in advance; no AI reply is used.</p>
                {open && <button type="button" className="button soft" disabled={Boolean(busy)} onClick={onEncourage}>A word from {companion.name}</button>}
                {open && <CompanionWords accountId={accountId} session={session} companion={companion}/>}
              </>}
        </section>}
        <p className="relax-player-note"><Icon name="clock" size={17}/>{timed ? "The timer keeps going if you leave this page or close the tab. Pause it if you're stepping away." : "Take as long as you like. There's no timer."}</p>
        <p className="relax-player-note"><Icon name="info" size={17}/>Relax Together is for unwinding and isn't medical care. If you feel unwell or unsafe, please contact a doctor or your local emergency number.</p>
      </aside>
    </div>
  </>;
}
