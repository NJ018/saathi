import { useCallback, useEffect, useId, useRef, useState } from "react";
import { createAmbientPlayer } from "../../lib/relax/audio";
import { soundById, sounds } from "../../lib/relax/catalog";
import { readRelaxLocal, writeRelaxLocal } from "../../lib/relax/session";
import { Icon } from "../Ui";
import { Countdown } from "./RelaxActivities";

// Ambient sound for a session. Sound starts only when someone presses Play, stops when the session
// finishes or the player closes, and pauses here when another of the account's tabs starts playing.
export function useAmbient(accountId, { claimAudio, onOtherAudio }) {
  const [status, setStatus] = useState({ state: "idle", sound: null });
  const [level, setLevelState] = useState(() => {
    const { volume, muted } = readRelaxLocal(accountId);
    return { volume, muted };
  });
  const [elsewhere, setElsewhere] = useState(false);
  const player = useRef(null);
  const supported = Boolean(globalThis.AudioContext ?? globalThis.webkitAudioContext);

  useEffect(() => () => { player.current?.destroy(); player.current = null; }, []);
  useEffect(() => player.current?.setLevel(level.volume, level.muted), [level]);
  useEffect(() => onOtherAudio?.(() => {
    if (!player.current || !["playing", "loading"].includes(player.current.state)) return;
    player.current.pause();
    setElsewhere(true);
  }), [onOtherAudio]);

  const play = useCallback(sound => {
    if (!supported || !sound) return;
    player.current ??= createAmbientPlayer({ onChange: setStatus });
    player.current.setLevel(level.volume, level.muted);
    setElsewhere(false);
    claimAudio?.();
    player.current.play(sound);
  }, [supported, level, claimAudio]);
  const pause = useCallback(() => player.current?.pause(), []);
  const stop = useCallback(() => { player.current?.stop(); setElsewhere(false); }, []);
  const setLevel = useCallback(next => {
    setLevelState(next);
    writeRelaxLocal(accountId, next);
  }, [accountId]);

  return { ...status, ...level, supported, elsewhere, play, pause, stop, setLevel };
}

export function SoundPicker({ value, onChange, disabled, legend = "Choose a sound" }) {
  const name = useId();
  return <fieldset className="relax-sound-picker" disabled={disabled}>
    <legend>{legend}</legend>
    <div>{sounds.map(sound => <label key={sound.id} className="relax-sound-choice">
      <input className="sr-only" type="radio" name={name} checked={value === sound.id} onChange={() => onChange(sound.id)}/>
      <span>{sound.name}</span>{value === sound.id && <Icon name="check" size={14}/>}
    </label>)}</div>
  </fieldset>;
}

export function SoundControls({ ambient, sound }) {
  const id = useId();
  const mine = ambient.sound?.id === sound?.id;
  const playing = mine && ambient.state === "playing";
  const loading = mine && ambient.state === "loading";
  const paused = mine && ambient.state === "paused";
  const label = loading ? "Loading sound…" : playing ? "Pause sound" : paused ? "Resume sound" : "Play sound";
  if (!ambient.supported) return <p className="relax-player-note">This browser can't play Relax sounds.</p>;
  return <div className="relax-sound">
    <div className="relax-sound-controls">
      <button type="button" className="relax-quiet-button strong" disabled={!sound} aria-pressed={playing}
        onClick={() => (playing || loading ? ambient.pause() : ambient.play(sound))}>
        <Icon name={playing ? "pause" : "play"} size={16}/>{label}</button>
      {(playing || paused) && <button type="button" className="relax-quiet-button" onClick={ambient.stop}><Icon name="stop" size={15}/>Stop</button>}
      <label className="relax-volume" htmlFor={id}>
        <span className="sr-only">Volume</span>
        <Icon name={ambient.muted || ambient.volume === 0 ? "volume-off" : "volume"} size={17}/>
        <input id={id} type="range" min="0" max="100" step="5" value={Math.round(ambient.volume * 100)}
          aria-valuetext={`${Math.round(ambient.volume * 100)}%`}
          onChange={event => ambient.setLevel({ volume: Number(event.target.value) / 100, muted: false })}/>
      </label>
      <button type="button" className="relax-quiet-button" aria-pressed={ambient.muted}
        onClick={() => ambient.setLevel({ volume: ambient.volume, muted: !ambient.muted })}>{ambient.muted ? "Unmute" : "Mute"}</button>
    </div>
    {ambient.elsewhere && <p className="relax-player-note" role="status">Paused because sound started in another tab.</p>}
    {mine && ambient.state === "error" && <p className="relax-problem" role="alert">This sound couldn't load. Check your connection and try again.</p>}
  </div>;
}

export function AmbientPanel({ session, receivedAt, onPatch, ambient }) {
  const sound = soundById(session.config.sound) ?? sounds[0];
  const timed = session.phase_ms != null;
  const { pause } = ambient;
  useEffect(() => { if (session.status === "paused") pause(); }, [session.status, pause]);

  function choose(id) {
    onPatch({ sound: id });
    if (ambient.state === "playing" || ambient.state === "loading") ambient.play(soundById(id));
  }

  return <div className="relax-panel relax-ambient">
    <SoundPicker value={sound.id} onChange={choose}/>
    <SoundControls ambient={ambient} sound={sound}/>
    {timed ? <Countdown session={session} receivedAt={receivedAt} label="Sound timer"/>
      : <p className="relax-cue">{sound.name} loops until you stop it.</p>}
    {timed && <p className="relax-player-note">The sound stops when the timer ends.</p>}
  </div>;
}

// A background sound for focus and study sessions, chosen during setup or here. "None" just stops it;
// the session keeps the last sound chosen.
export function SoundStrip({ session, onPatch, ambient }) {
  const [choice, setChoice] = useState(session.config.sound ?? "");
  const [open, setOpen] = useState(Boolean(choice));
  const sound = soundById(choice);
  const { pause } = ambient;
  useEffect(() => { if (session.status === "paused") pause(); }, [session.status, pause]);
  if (!open) return <button type="button" className="relax-quiet-button" onClick={() => setOpen(true)}><Icon name="volume" size={15}/>Add a background sound</button>;
  return <div className="relax-sound-strip">
    <label className="relax-setup-field">Background sound
      <select value={choice} onChange={event => {
        const next = soundById(event.target.value);
        setChoice(next?.id ?? "");
        if (!next) { ambient.stop(); return; }
        onPatch({ sound: next.id });
        if (ambient.state === "playing" || ambient.state === "loading") ambient.play(next);
      }}>
        <option value="">None</option>
        {sounds.map(option => <option key={option.id} value={option.id}>{option.name}</option>)}
      </select>
    </label>
    {sound && <SoundControls ambient={ambient} sound={sound}/>}
  </div>;
}
