import { useCallback, useEffect, useRef, useState } from "react";
import AudioPlayer from "./AudioPlayer";
import Dialog from "./Dialog";
import { Icon, Portrait, Waveform } from "./Ui";
import { formatChatTimestamp, formatDuration } from "../lib/state";
import useVoiceCapture from "../lib/useVoiceCapture";

const voiceLabels = { companion: "Companion voice", default: "JoySide AI default voice", text: "Text replies" };
const audioSource = audio => `data:audio/mpeg;base64,${audio}`;

function VoiceSettings({ voices, selectedVoice, speed, onChange, onClose }) {
  return <Dialog title="Voice settings" className="lounge-settings" onClose={onClose}>
    <label className="setting-field">Reply voice
      <select value={selectedVoice} onChange={event => onChange({ loungeVoice: event.target.value })}>
        {voices.map(voice => <option key={voice} value={voice}>{voiceLabels[voice]}</option>)}
      </select>
    </label>
    <p>{voices.length === 1 ? "This companion can hear voice notes and reply in text." : "Available voices come from JoySide AI’s voice configuration."}</p>
    <label className="setting-field">Speaking speed
      <select value={speed} onChange={event => onChange({ speed: event.target.value })}>
        <option value="0.85">Gentle · 0.85×</option><option value="1">Natural · 1×</option><option value="1.15">Brisk · 1.15×</option>
      </select>
    </label>
    <p>Speed applies to playback on this device.</p>
    <button className="button primary" onClick={onClose}>Done</button>
  </Dialog>;
}

function History({ persona, thread, threads, onThread, recordings, playerProps, canPlay, onClose, open, setOpen }) {
  const available = threads.filter(item => item.firstMessage || item.chat.id === thread?.id);
  return <details className="lounge-history" open={open} onToggle={event => {
    setOpen(event.currentTarget.open);
    if (!event.currentTarget.open) onClose();
  }}>
    <summary><Icon name="clock" size={18}/>Conversation history</summary>
    {open && <div className="lounge-history-content">
      {available.length > 1 && <label className="setting-field">Conversation
        <select value={thread?.id ?? ""} onChange={event => onThread(event.target.value)}>
          {available.map(({ chat, timestamp, firstMessage }, index) => <option key={chat.id} value={chat.id}>
            {index === 0 ? "Latest chat" : formatChatTimestamp(timestamp) || "Earlier chat"}{firstMessage && ` · ${firstMessage.text.slice(0, 55)}`}
          </option>)}
        </select>
      </label>}
      {!thread?.messages?.length ? <p>Your conversation will appear here after you send a note.</p>
        : <ol aria-label="Conversation messages">
          {thread.messages.map(entry => {
            const recording = recordings.get(entry.id);
            return <li key={entry.id}>
              <div className="lounge-entry-heading"><strong>{entry.from === "me" ? "You" : entry.from === "bot" ? persona.name : "JoySide AI"}</strong>
                {entry.createdAt && <span>{formatChatTimestamp(entry.createdAt)}</span>}</div>
              <p>{entry.text}</p>
              {canPlay && (entry.audio || recording) && <AudioPlayer src={entry.audio ? audioSource(entry.audio) : undefined}
                blob={recording?.blob} seconds={recording?.seconds} {...playerProps(entry.from === "bot" ? "companion" : "note", "history")}/>}
            </li>;
          })}
        </ol>}
    </div>}
  </details>;
}

function LoungeRoom({ persona, rows, thread, threads, busy, voicePending, preferences, recordings,
  onChangePreferences, onCompanion, onThread, onPin, onSend, onReading, historyOpen, setHistoryOpen }) {
  const capture = useVoiceCapture();
  const [ended, setEnded] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [speakerMuted, setSpeakerMuted] = useState(false);
  const [volume, setVolume] = useState(1);
  const [turn, setTurn] = useState(null);
  const [sending, setSending] = useState(false);
  const [sendError, setSendError] = useState("");
  const [playing, setPlaying] = useState(null);
  const activeAudio = useRef(null);
  const version = useRef(0);
  const playbackSettings = useRef({ speakerMuted, volume });
  const submitting = useRef(false);
  const live = capture.status === "recording";
  const waitingForMic = capture.status === "requesting";
  const captureActive = live || waitingForMic || capture.status === "stopping";
  const draft = capture.status === "recorded" ? capture.recording : null;
  const processing = !ended && (sending || voicePending);
  const reading = historyOpen || (!ended && (sending || Boolean(turn)));
  const voices = [...(persona.lounge_voices ?? (persona.voice_enabled ? ["companion"] : [])), "text"];
  const selectedVoice = voices.includes(preferences.loungeVoice) ? preferences.loungeVoice : voices[0];
  const audible = !speakerMuted && volume > 0;
  const state = ended ? "ended" : live && !capture.muted ? "listening" : processing ? "processing"
    : playing === "companion" && audible ? "speaking" : "idle";
  const status = {
    ended: "Voice session ended",
    listening: "Listening · recording a voice note",
    processing: "Processing your voice note…",
    speaking: `${persona.name} is speaking`,
    idle: capture.muted && live ? "Microphone muted · recording continues"
      : waitingForMic ? "Waiting for microphone access…" : capture.status === "stopping" ? "Preparing your voice note…"
      : draft ? "Voice note ready to send" : busy ? "A reply is on its way in Chats" : turn ? "Reply ready" : "Ready to record",
  }[state];

  const stopPlayback = useCallback(() => {
    const player = activeAudio.current?.player;
    if (player && !player.paused) player.pause();
    activeAudio.current = null;
    setPlaying(null);
  }, []);

  useEffect(() => { playbackSettings.current = { speakerMuted, volume }; }, [speakerMuted, volume]);
  useEffect(() => { onReading(reading); }, [reading, onReading]);
  useEffect(() => () => {
    version.current++;
    const player = activeAudio.current?.player;
    if (player && !player.paused) player.pause();
    activeAudio.current = null;
  }, []);

  function playerProps(kind, surface) {
    return {
      speed: preferences.speed, volume, muted: speakerMuted,
      onPlayback(player) {
        const previous = activeAudio.current?.player;
        if (previous && previous !== player && !previous.paused) previous.pause();
        activeAudio.current = { player, surface };
        setPlaying(null);
        if (surface === "reply") setTurn(previous => previous?.autoPlay ? { ...previous, autoPlay: false } : previous);
      },
      onPlayingChange(nowPlaying, player) {
        if (activeAudio.current?.player === player) setPlaying(nowPlaying ? kind : null);
      },
    };
  }

  function record() {
    if (capture.muted || busy || sending) return;
    setEnded(false);
    setSendError("");
    setTurn(previous => previous?.autoPlay ? { ...previous, autoPlay: false } : previous);
    stopPlayback();
    onPin();
    capture.start();
  }

  async function send() {
    if (!draft?.blob.size) { setSendError("Record a voice note before sending."); return; }
    if (submitting.current || busy) return;
    const revision = version.current;
    submitting.current = true;
    setSending(true);
    setEnded(false);
    setTurn(null);
    setSendError("");
    stopPlayback();
    try {
      const response = await onSend(draft, selectedVoice);
      if (revision !== version.current) return;
      if (!response || response.error) {
        setSendError(response?.error || "Your voice note couldn’t be sent. Please try again.");
        return;
      }
      capture.discard();
      const playback = playbackSettings.current;
      setTurn({ ...response, autoPlay: !playback.speakerMuted && playback.volume > 0 });
    } finally {
      submitting.current = false;
      if (revision === version.current) setSending(false);
    }
  }

  function end() {
    version.current++;
    capture.discard();
    stopPlayback();
    setTurn(null);
    setSendError("");
    setSending(false);
    setEnded(true);
  }

  const micAction = live ? capture.stop : draft ? send : record;
  const micLabel = live ? "Stop recording" : draft ? "Send voice note" : "Record voice note";
  const micIcon = live ? "stop" : draft ? "send" : "mic";

  return <div className="lounge-layout" data-companion={persona.key}>
    <section className="lounge-stage" aria-labelledby="lounge-companion-name">
      <div className="lounge-stage-toolbar">
        <label className="lounge-switch"><Icon name="people" size={18}/><span className="sr-only">Switch companion</span>
          <select value={persona.key} onChange={event => onCompanion(event.target.value)}>
            {rows.map(row => <option key={row.character.key} value={row.character.key}>{row.character.name}</option>)}
          </select>
        </label>
        <button className="icon-button lounge-settings-button" aria-label="Voice settings" title="Voice settings" aria-haspopup="dialog"
          disabled={captureActive} onClick={() => setSettingsOpen(true)}><Icon name="settings" size={20}/></button>
      </div>
      <div className="lounge-identity" data-state={state}>
        <div className="lounge-portrait"><Portrait image={persona.image}/></div>
        <h2 id="lounge-companion-name">{persona.name}</h2>
        <p>{persona.role} <span>· AI companion</span></p>
        <div className="lounge-wave" aria-hidden="true"><Waveform animated={["listening", "processing", "speaking"].includes(state)}/></div>
        <p className="lounge-state"><span aria-hidden="true"/><b role="status">{status}</b>{live && <time>{formatDuration(capture.seconds)}</time>}</p>
      </div>

      {draft && !processing && <div className="lounge-draft">
        <AudioPlayer blob={draft.blob} seconds={draft.seconds} {...playerProps("note", "draft")}/>
        <button className="text-button" onClick={() => { stopPlayback(); capture.discard(); setSendError(""); }}>Discard note</button>
      </div>}
      {(capture.error || sendError) && <p className="lounge-error" role="alert">{capture.error || sendError}</p>}
      {ended && voicePending && <p className="lounge-session-note">Your sent note will finish in conversation history.</p>}
      <div className="lounge-controls" role="group" aria-label="Voice controls">
        <button className="lounge-control" aria-label="Mute microphone" aria-pressed={capture.muted}
          onClick={() => capture.setMicrophoneMuted(!capture.muted)}><span><Icon name={capture.muted ? "mic-off" : "mic"} size={21}/></span><small>{capture.muted ? "Mic muted" : "Mute mic"}</small></button>
        <button className="lounge-control lounge-primary" onClick={micAction}
          disabled={processing || busy || waitingForMic || capture.status === "stopping" || (!live && !draft && capture.muted)}>
          <span><Icon name={micIcon} size={25}/></span><small>{micLabel}</small></button>
        <button className="lounge-control" aria-label="Mute speaker" aria-pressed={speakerMuted} onClick={() => setSpeakerMuted(!speakerMuted)}>
          <span><Icon name={speakerMuted || volume === 0 ? "volume-off" : "volume"} size={21}/></span><small>{speakerMuted ? "Speaker muted" : "Speaker"}</small></button>
        <button className="lounge-control lounge-end" onClick={end} disabled={ended}><span><Icon name="phone-end" size={22}/></span><small>End conversation</small></button>
      </div>
      <label className="lounge-volume"><span>Speaker volume</span><input type="range" min="0" max="100" step="1" value={Math.round(volume * 100)} onChange={event => setVolume(Number(event.target.value) / 100)}/><output>{Math.round(volume * 100)}%</output></label>
    </section>

    <aside className="lounge-side" aria-label="Transcript and history">
      <section className="lounge-transcript" aria-labelledby="lounge-transcript-title">
        <header><Icon name="book" size={21}/><h2 id="lounge-transcript-title">Transcript</h2></header>
        <div className="lounge-transcript-content" aria-live="polite" aria-busy={processing}>
          {turn ? <>
            {turn.transcript && <article><h3>You</h3><p>{turn.transcript}</p></article>}
            <article><h3>{persona.name}</h3><p>{turn.reply}</p></article>
            {turn.ai_notice && <p className="lounge-inline-notice">{turn.ai_notice}</p>}
            {turn.audio_b64 && !captureActive && <AudioPlayer key="reply" src={audioSource(turn.audio_b64)} autoPlay={turn.autoPlay && !speakerMuted && volume > 0}
              {...playerProps("companion", "reply")}/>}
            {!turn.audio_b64 && <p className="lounge-inline-notice">Text reply</p>}
          </> : <p>{processing ? "Transcribing your note and preparing a reply." : "Your words and your companion’s reply appear here once the note is processed."}</p>}
        </div>
      </section>
      <History persona={persona} thread={thread} threads={threads} onThread={onThread} recordings={recordings} playerProps={playerProps}
        open={historyOpen} setOpen={setHistoryOpen}
        canPlay={!captureActive && !processing} onClose={() => { if (activeAudio.current?.surface === "history") stopPlayback(); }}/>
    </aside>
    {settingsOpen && <VoiceSettings voices={voices} selectedVoice={selectedVoice} speed={preferences.speed} onChange={onChangePreferences} onClose={() => setSettingsOpen(false)}/>}
  </div>;
}

export default function VoiceLounge({ roomKey, persona, loading, error, onRetry, ...props }) {
  const [historyOpen, setHistoryOpen] = useState(false);
  return <main className="screen-page voice-lounge" tabIndex={-1}>
    <div className="screen-content lounge-content">
      <header className="lounge-header">
        <div><h1>Voice Lounge</h1><p>Share a voice note and hear your companion’s reply when it’s ready.</p></div>
        <div className="lounge-mode"><span><Icon name="mic" size={15}/>Voice-message mode</span><small>Real-time calling is planned.</small></div>
      </header>
      {persona ? <LoungeRoom key={roomKey} persona={persona} historyOpen={historyOpen} setHistoryOpen={setHistoryOpen} {...props}/>
        : <div className="lounge-empty">
          {error ? <p role="alert">{error} <button className="text-button" onClick={onRetry}>Try again</button></p>
            : <p role="status">{loading ? "Finding your companions…" : "No companions are available."}</p>}
        </div>}
    </div>
  </main>;
}
