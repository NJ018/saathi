import { useEffect, useId, useRef, useState } from "react";
import { inLanguage, languageName } from "../../lib/relax/catalog";
import { intentionFor, saveIntention, saveReflection } from "../../lib/relax/session";
import { useDeviceVoice } from "../../lib/relax/speech";
import { breathAt, clock, elapsedAt, phaseName, remainingAt, spoken, stepAt, timeline } from "../../lib/relax/timer";
import { Icon } from "../Ui";
import { useNow } from "./useRelaxSession";

// One panel per activity. Each draws from the session the server sent and the time since it arrived;
// none of them changes the timer itself. Guided text comes in the session's language from the catalogue.

export function Countdown({ session, receivedAt, label }) {
  const running = session.status === "running";
  const now = useNow(running, 500);
  const remaining = remainingAt(session, receivedAt, now);
  if (remaining == null) return null;
  const done = session.phase_ms ? Math.round((session.phase_ms - remaining) * 100 / session.phase_ms) : 0;
  return <div className="relax-player-countdown">
    <p role="timer" aria-label={`${label}: ${spoken(remaining)} left`}>{clock(remaining)}</p>
    <span>{session.status === "paused" ? "Paused" : label}</span>
    <div className="relax-player-progress">
      <progress aria-label={`${label} progress`} value={done} max={100}/><span>{done}%</span>
    </div>
  </div>;
}

function Cue({ cues, id, language, className = "relax-cue" }) {
  const text = inLanguage(cues[id], language);
  return text ? <p className={className}>{text}</p> : null;
}

export function BreathingPanel({ session, receivedAt, catalog, reducedMotion }) {
  const running = session.status === "running";
  const now = useNow(running, reducedMotion ? 1000 : 100);
  const [announce, setAnnounce] = useState(false);
  const id = useId();
  const { inhale, exhale } = session.config;
  const breath = breathAt(elapsedAt(session, receivedAt, now), inhale, exhale);
  const cue = inLanguage(catalog.cues[breath.phase === "in" ? "breathe_in" : "breathe_out"], session.language);
  const scale = reducedMotion || !running ? undefined : { transform: `scale(${breath.scale.toFixed(3)})` };
  return <div className="relax-panel relax-breathing">
    <div className="relax-breath" data-phase={breath.phase} data-still={reducedMotion || !running}>
      <span className="relax-breath-circle" style={scale} aria-hidden="true"/>
      <p aria-live={announce && running ? "polite" : "off"}><strong>{running ? cue : "Paused"}</strong>
        {running && <span aria-hidden="true">{breath.secondsLeft}</span>}</p>
    </div>
    <Countdown session={session} receivedAt={receivedAt} label="Breathing time"/>
    <Cue cues={catalog.cues} id="breathing_intro" language={session.language}/>
    <Cue cues={catalog.cues} id="breathing_stop" language={session.language} className="relax-cue relax-care"/>
    <label className="relax-inline-toggle" htmlFor={id}>
      <input id={id} type="checkbox" checked={announce} onChange={event => setAnnounce(event.target.checked)}/>
      Announce each breath to screen readers
    </label>
  </div>;
}

export function RelaxationPanel({ session, receivedAt, catalog, onPatch, busy }) {
  const now = useNow(session.status === "running", 1000);
  const voice = useDeviceVoice(session.language);
  const [aloud, setAloud] = useState(false);
  const read = useRef(null);
  const script = catalog.scripts.find(item => item.id === session.config.script);
  const step = script ? stepAt(timeline(script, session.config.minutes), elapsedAt(session, receivedAt, now), session.progress.step ?? 0) : 0;
  const text = script ? inLanguage(script.steps[step].text, session.language) ?? script.steps[step].text.english : "";
  const running = session.status === "running";
  const { speak, stop } = voice;
  // Read aloud with the device's own voice: each step once as it begins, and only while the timer runs.
  // Pausing or turning it off stops the voice; resuming reads the current step again.
  useEffect(() => {
    if (aloud && running && text) {
      if (read.current !== text) { read.current = text; speak(text); }
    } else {
      read.current = null;
      stop();
    }
  }, [aloud, running, text, speak, stop]);
  if (!script) return <p className="relax-cue">This relaxation is no longer available. End this session and choose another.</p>;
  const last = step === script.steps.length - 1;
  return <div className="relax-panel relax-relaxation">
    <p className="relax-step-count">Step {step + 1} of {script.steps.length}</p>
    <blockquote className="relax-step" aria-live="polite">{text}</blockquote>
    <div className="relax-story-pages">
      <button type="button" className="relax-quiet-button" disabled={last || busy || session.status === "completed"}
        onClick={() => onPatch({ step: step + 1 })}>Skip to the next step <Icon name="arrow" size={15}/></button>
      {voice.available && <button type="button" className="relax-quiet-button" aria-pressed={aloud} onClick={() => setAloud(value => !value)}>
        <Icon name="volume" size={15}/>{aloud ? "Stop reading steps aloud" : "Read steps aloud"}</button>}
    </div>
    {voice.available && aloud && <p className="relax-player-note">Read by this device's own voice. Nothing is sent to JoySide AI.</p>}
    {!voice.available && voice.supported && <p className="relax-player-note">This device has no {languageName(session.language)} voice of its own for reading the steps aloud, and online voices aren't used. The steps stay here to read.</p>}
    <Countdown session={session} receivedAt={receivedAt} label="Relaxation time"/>
    <Cue cues={catalog.cues} id="relaxation_intro" language={session.language}/>
  </div>;
}

export function GratitudePanel({ session, catalog, accountId, onFinish, busy, share }) {
  const prompts = catalog.prompts;
  const first = Math.max(0, prompts.findIndex(item => item.id === session.config.prompt));
  const [offset, setOffset] = useState(0);
  const [text, setText] = useState("");
  const [savedText, setSavedText] = useState(null);
  const [entryId] = useState(() => crypto.randomUUID());
  const [problem, setProblem] = useState("");
  const [leaving, setLeaving] = useState(false);
  const id = useId();
  const prompt = prompts[(first + offset) % prompts.length];
  const promptText = prompt ? inLanguage(prompt.text, session.language) ?? prompt.text.english : "";
  const unsaved = text.trim() !== "" && text.trim() !== savedText;

  function save() {
    const entry = saveReflection(accountId, { entryId, prompt: promptText, body: text });
    if (!entry) { setProblem("This browser couldn't save your reflection. Copy it somewhere safe before you leave."); return false; }
    setProblem("");
    setSavedText(entry.body);
    return true;
  }

  return <div className="relax-panel relax-gratitude">
    <Cue cues={catalog.cues} id="gratitude_intro" language={session.language}/>
    <label className="relax-prompt" htmlFor={id}>{promptText}</label>
    <textarea id={id} value={text} maxLength={4000} rows={6} onChange={event => { setText(event.target.value); setLeaving(false); }}
      placeholder="Write as much or as little as you like…"/>
    <p className="relax-privacy"><Icon name="lock" size={14}/>Your reflection stays in this browser. It's sent to a companion only if you choose Share and confirm.</p>
    {share?.(text)}
    <div className="relax-panel-actions">
      <button type="button" className="relax-quiet-button" onClick={() => setOffset(value => value + 1)} disabled={prompts.length < 2}>Another prompt</button>
      <button type="button" className="relax-quiet-button" onClick={save} disabled={!unsaved}>
        <Icon name="book" size={15}/>{savedText === null ? "Save to My Diary" : unsaved ? "Save changes" : "Saved"}</button>
      <button type="button" className="relax-quiet-button strong" disabled={busy}
        onClick={() => { if (unsaved) setLeaving(true); else onFinish(); }}>Finish</button>
    </div>
    {savedText !== null && !unsaved && <p role="status" className="relax-saved">Saved as a gratitude note in My Diary, in this browser only.</p>}
    {problem && <p role="alert" className="relax-problem">{problem}</p>}
    {leaving && <div className="relax-confirm" role="alert">
      <p>Your reflection isn't saved yet.</p>
      <button type="button" className="relax-quiet-button strong" onClick={() => { if (save()) onFinish(); }}>Save and finish</button>
      <button type="button" className="relax-quiet-button" onClick={onFinish}>Finish without saving</button>
    </div>}
  </div>;
}

function Intention({ accountId, sessionId }) {
  const [text, setText] = useState(() => intentionFor(accountId, sessionId));
  const id = useId();
  useEffect(() => {
    const timer = setTimeout(() => saveIntention(accountId, sessionId, text), 300);
    return () => clearTimeout(timer);
  }, [accountId, sessionId, text]);
  return <div className="relax-intention">
    <label htmlFor={id}>What will you focus on? <small>(optional)</small></label>
    <input id={id} value={text} maxLength={200} onChange={event => setText(event.target.value)} placeholder="For example: chapter 4 notes"/>
    <small>Kept in this browser only.</small>
  </div>;
}

export function FocusPanel({ session, receivedAt, catalog, accountId }) {
  return <div className="relax-panel relax-focus">
    <Countdown session={session} receivedAt={receivedAt} label="Focus time"/>
    <Intention accountId={accountId} sessionId={session.id}/>
    <Cue cues={catalog.cues} id="focus_intro" language={session.language}/>
  </div>;
}

function Rounds({ session }) {
  const { rounds } = session.config;
  const { completed_rounds: done = 0, away_rounds: away = 0, round = 1, phase } = session.progress;
  return <ol className="relax-rounds" aria-label={`${done} of ${rounds} rounds completed`}>
    {Array.from({ length: rounds }, (_, index) => {
      const state = index < done + away ? (index < done ? "done" : "away") : index === round - 1 && phase === "focus" && session.status !== "waiting" ? "now" : "later";
      return <li key={index} data-state={state} title={`Round ${index + 1}`}/>;
    })}
  </ol>;
}

export function StudyPanel({ session, receivedAt, catalog, accountId, onAction, busy }) {
  const now = useNow(session.status === "running", 1000);
  const { progress, config } = session;
  const running = session.status === "running" || session.status === "paused";
  const current = running ? elapsedAt(session, receivedAt, now) : 0;
  const focusMs = (progress.focus_ms ?? 0) + (running && progress.phase === "focus" ? current : 0);
  const breakMs = (progress.break_ms ?? 0) + (running && progress.phase !== "focus" ? current : 0);
  const cue = id => inLanguage(catalog.cues[id], session.language);
  return <div className="relax-panel relax-study">
    <p className="relax-step-count">{session.status === "waiting" ? "Waiting for you" : phaseName(progress, config.rounds)}</p>
    <Rounds session={session}/>
    {running && <Countdown session={session} receivedAt={receivedAt} label={progress.phase === "focus" ? "Focus time" : "Break time"}/>}
    {session.status === "waiting" && <div className="relax-waiting" role="status">
      {progress.next === "short_break" && <>
        <p>{cue("study_break")}</p>
        <div className="relax-panel-actions">
          <button type="button" className="relax-quiet-button strong" disabled={Boolean(busy)} onClick={() => onAction("next")}>Start {config.short_break}-minute break</button>
          <button type="button" className="relax-quiet-button" disabled={Boolean(busy)} onClick={() => onAction("skip_break")}>Skip break</button>
        </div>
      </>}
      {progress.next === "focus" && <>
        <p>{cue(progress.round + 1 === config.rounds ? "study_last" : "study_focus")}</p>
        <button type="button" className="relax-quiet-button strong" disabled={Boolean(busy)} onClick={() => onAction("next")}>Start round {progress.round + 1}</button>
      </>}
      {progress.next === "long_break" && <>
        <p>{cue("study_done")}</p>
        <div className="relax-panel-actions">
          <button type="button" className="relax-quiet-button strong" disabled={Boolean(busy)} onClick={() => onAction("next")}>Take a {config.long_break}-minute break</button>
          <button type="button" className="relax-quiet-button" disabled={Boolean(busy)} onClick={() => onAction("finish")}>Finish now</button>
        </div>
      </>}
    </div>}
    {running && progress.phase !== "focus" && <button type="button" className="relax-quiet-button" disabled={Boolean(busy)}
      onClick={() => onAction("skip_break")}>{progress.phase === "long_break" ? "End break and finish" : "End break early"}</button>}
    <dl className="relax-pomodoro relax-study-totals">
      <div><dt>Focus so far</dt><dd>{spoken(focusMs)}</dd></div>
      <div><dt>Breaks so far</dt><dd>{spoken(breakMs)}</dd></div>
    </dl>
    <Intention accountId={accountId} sessionId={session.id}/>
  </div>;
}

// How a finished session went, from the server's own record.
export function Finished({ session, catalog, activity }) {
  const how = {
    timer: "Complete", user: "Finished", away: "Finished while you were away",
    early: "Ended early", idle: "Closed after a week without activity",
  }[session.finished] ?? "Finished";
  const done = { breathing: "breathing_done", relaxation: "relaxation_done", focus: "focus_done", study: "study_done", story: "story_done" }[activity.id];
  const study = activity.id === "study";
  const time = study ? (session.progress.focus_ms ?? 0) + (session.progress.break_ms ?? 0) : session.phase_ms == null ? null : session.elapsed_ms;
  return <div className="relax-panel relax-finished" role="status">
    <span className="relax-finished-mark"><Icon name={session.status === "completed" ? "check" : "flag"} size={26}/></span>
    <h2>{how}</h2>
    {session.status === "completed" && done && <p className="relax-cue">{inLanguage(catalog.cues[done], session.language)}</p>}
    {session.finished === "early" && <p className="relax-cue">{inLanguage(catalog.cues.ended_early, session.language)}</p>}
    {session.finished === "away" && <p className="relax-cue">{inLanguage(catalog.cues.away, session.language)}</p>}
    <dl className="relax-pomodoro">
      {time != null && <div><dt>{study ? "Total time" : "Time"}</dt><dd>{spoken(time)}</dd></div>}
      {study && <>
        <div><dt>Focus</dt><dd>{spoken(session.progress.focus_ms)}</dd></div>
        <div><dt>Rounds completed</dt><dd>{session.progress.completed_rounds} of {session.config.rounds}</dd></div>
        {session.progress.away_rounds > 0 && <div><dt>Rounds that ended while you were away</dt><dd>{session.progress.away_rounds}</dd></div>}
      </>}
    </dl>
  </div>;
}
