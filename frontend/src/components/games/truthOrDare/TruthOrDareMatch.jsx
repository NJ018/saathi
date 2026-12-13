import { useEffect, useRef, useState } from "react";
import { changeMatch, playMove, restartMatch, speakMatch } from "../../../api/client";
import { joinNames, tablePlayers } from "../../../lib/games/ludo";
import { EVERYONE } from "../../../lib/games/tableTalk";
import { conflictNotice } from "../../../lib/games/tictactoe";
import { kindName, line, lineDue, nameOf, talkFailure, thinking, turnStatus } from "../../../lib/games/truthOrDare";
import Dialog from "../../Dialog";
import { Icon, Portrait } from "../../Ui";
import { GameNotices } from "../GameDice";
import GameSoundSettings from "../GameSoundSettings";
import useGameAudio from "../useGameAudio";
import TruthOrDareResult from "./TruthOrDareResult";

const CHALLENGE_CHARS = 400;
const ANSWER_CHARS = 1000;
// Moves that mean the same whatever a companion said meanwhile, so a stale version is retried once.
const ANY_VERSION = new Set(["skip", "end", "spin"]);
const NOTICES = {
  not_now: "That isn’t possible right now. Here’s where the game is.",
  turn_budget_spent: "That’s all the replies this turn can have. Skip ahead to carry on.",
  prompts_exhausted: "There are no new prompts of that kind for this table. Try the other one.",
};

// The server's match is the whole game: turns, prompts, everyone's lines and what may happen next.
// The page sends the user's moves, and while the server has a companion line planned it asks for it
// (POST /speak), one at a time. Skip, Next turn and End never wait for a line to finish.
export default function TruthOrDareMatch({ accountId, initial, companions, profileName, onExit, onOpenMatch, onSetUp }) {
  const [match, setMatch] = useState(initial);
  const [pending, setPending] = useState(null);       // the user's move being sent
  const [speaking, setSpeaking] = useState(false);    // a companion line being written
  const [notice, setNotice] = useState("");
  const [failure, setFailure] = useState(null);
  const [dialog, setDialog] = useState(null);
  const [draft, setDraft] = useState("");
  const [talkTo, setTalkTo] = useState(initial.participants.length > 2 ? EVERYONE : initial.companion);
  const audio = useGameAudio();
  const live = useRef(true);
  const latest = useRef(initial);
  const sending = useRef(false);
  const writing = useRef(false);
  const log = useRef(null);
  const atEnd = useRef(true);
  const heard = useRef(initial.position.turn?.number ?? 0);

  const { position } = match;
  const players = tablePlayers(match, companions, profileName);
  const cast = players.slice(1);
  const turn = position.turn;
  const active = match.status === "active";
  const paused = match.status === "paused";
  const over = match.status === "completed" || match.status === "abandoned";
  const moves = active ? position.moves : [];
  const can = move => moves.includes(move) && !pending;
  const busy = Boolean(pending) || speaking;
  const kinds = Object.fromEntries(position.events.filter(event => event.kind).map(event => [event.turn, event.kind]));
  const lines = position.events.map(event => line(event, players, kinds)).filter(item => item.divider || item.text);

  useEffect(() => {
    live.current = true;
    return () => { live.current = false; };
  }, []);

  // Ask for the next planned line whenever there is one and nothing else is on its way.
  useEffect(() => {
    if (lineDue(match) && !failure && !writing.current && !sending.current) speakNext();
  }, [match, failure, pending]);

  // New lines scroll into view, unless the user has scrolled up to read.
  useEffect(() => {
    if (log.current && atEnd.current) log.current.scrollTop = log.current.scrollHeight;
  }, [position.events.length, speaking]);

  // What was typed belongs to the moment it was typed for.
  useEffect(() => setDraft(""), [turn?.number, turn?.phase]);

  useEffect(() => {
    if (!turn || turn.number <= heard.current) return;
    heard.current = turn.number;
    audio.chime(turn.active === 0 ? 660 : 520);
  }, [turn?.number]);

  function adopt(next) {
    const previous = latest.current;
    if (next.id === previous.id && next.version < previous.version) return;   // overtaken by a newer answer
    latest.current = next;
    setMatch(next);
  }

  async function speakNext() {
    const current = latest.current;
    if (!lineDue(current) || writing.current) return;
    writing.current = true;
    setSpeaking(true);
    try {
      const next = await speakMatch(accountId, current.id, current.version);
      if (live.current) adopt(next);
    } catch (error) {
      if (!live.current) return;
      if (error.match) {
        adopt(error.match);
        if (NOTICES[error.code]) setNotice(NOTICES[error.code]);
      } else {
        setFailure({ text: talkFailure(error), retry: () => setFailure(null) });
      }
    } finally {
      writing.current = false;
      if (live.current) setSpeaking(false);
    }
  }

  // One move at a time, however fast the clicks come.
  async function run(kind, request, done = adopt) {
    if (sending.current) return false;
    sending.current = true;
    setPending(kind);
    setFailure(null);
    setNotice("");
    try {
      const next = await request();
      if (live.current) done(next);
      return true;
    } catch (error) {
      if (!live.current) return false;
      if (error.match) {
        adopt(error.match);
        setNotice(NOTICES[error.code] ?? conflictNotice(error));
      } else {
        setFailure({ text: talkFailure(error), retry: () => run(kind, request, done) });
      }
      return false;
    } finally {
      sending.current = false;
      if (live.current) setPending(null);
    }
  }

  function act(action) {
    atEnd.current = true;
    // A retry resends the same action_id, so the server applies it only once.
    const actionId = crypto.randomUUID();
    const send = version => playMove(accountId, match.id, { action, version, action_id: actionId });
    return run(action.type, async () => {
      try {
        return await send(latest.current.version);
      } catch (error) {
        // A companion's line landed meanwhile. Skip, End and Next turn still mean the same.
        const fresh = error.code === "version_conflict" && error.match;
        if (!fresh || !ANY_VERSION.has(action.type) || !fresh.legal_moves.includes(action.type)) throw error;
        adopt(fresh);
        return send(fresh.version);
      }
    });
  }

  async function submit(event, type) {
    event.preventDefault();
    const text = draft.trim();
    if (!text || busy) return;
    const action = type === "say" ? { type, text, to: talkTo } : { type, text };
    if (await act(action)) setDraft("");
  }

  function setStatus(action) {
    setDialog(null);
    run(action, () => changeMatch(accountId, match.id, action));
  }

  function restart() {
    setDialog(null);
    const body = { request_id: crypto.randomUUID() };
    run("restart", () => restartMatch(accountId, match.id, body), next => onOpenMatch(next.id, next, { replace: true }));
  }

  function end() {
    setDialog(null);
    act({ type: "end" });
  }

  const status = turnStatus(match, players);
  const others = turn ? cast.filter(player => player.seat !== turn.active) : [];
  const activeName = turn ? nameOf(players, turn.active) : "";
  const unfinished = active || paused;

  return <div className="tod-page ludo-page" data-status={match.status}>
    <header className="ludo-preview-heading">
      <div>
        <button className="game-back text-button" onClick={onExit}><Icon name="back" size={17}/>Back to games</button>
        <div className="ludo-preview-title"><h1>Truth or Dare</h1>{turn && !over && <span className="game-tag">Turn {turn.number}</span>}</div>
        <p>With {joinNames(cast.map(companion => companion.name))}. No points and no winners: answer, dare, or skip whenever you like.</p>
      </div>
      <div className="game-table-tools" role="group" aria-label="Game controls">
        {active && <button onClick={() => setStatus("pause")} disabled={Boolean(pending)}><Icon name="pause" size={17}/>Pause</button>}
        {paused && <button onClick={() => setStatus("resume")} disabled={Boolean(pending)}><Icon name="play" size={17}/>Resume</button>}
        {unfinished && <>
          <button onClick={() => setDialog("restart")} disabled={Boolean(pending)}><Icon name="restart" size={17}/>Restart</button>
          <button onClick={() => setDialog("end")} disabled={Boolean(pending) || paused}><Icon name="close" size={17}/>End game</button>
        </>}
        <button onClick={() => setDialog("sound")} aria-label="Sound settings"><Icon name="settings" size={17}/>Sound</button>
      </div>
    </header>

    <ul className="tod-seats" aria-label="Players">
      {players.map(player => {
        const onTurn = turn && !over && turn.active === player.seat;
        const asking = turn && !over && turn.asker === player.seat && turn.active !== player.seat;
        const next = speaking && turn?.steps[0]?.speaker === player.seat;
        return <li key={player.seat} className="tod-seat" aria-current={onTurn ? "true" : undefined} data-speaking={next || undefined}>
          {player.image ? <Portrait image={player.image}/> : <span className="table-seat-avatar"><Icon name="user" size={19}/></span>}
          <span className="tod-seat-name"><strong>{player.name}{player.seat === 0 && <span className="sr-only"> (you)</span>}</strong>
            {(onTurn || asking) && <small>{onTurn ? (player.seat ? "On turn" : "Your turn") : "Asking"}</small>}</span>
        </li>;
      })}
    </ul>

    {over && <TruthOrDareResult match={match} players={players} busy={Boolean(pending)} onRematch={restart} onExit={onExit}
      onChangeCompanions={() => onSetUp?.({ game: "truth-or-dare", keys: cast.map(companion => companion.key), focus: "companions" })}/>}

    {!over && <section className="game-conversation tod-stage" data-paused={paused || undefined} aria-labelledby="tod-status">
      <div className="tod-status">
        <h2 id="tod-status">{status.title}</h2>
        {status.detail && <p>{status.detail}</p>}
      </div>
      <div ref={log} className="game-conversation-log tod-log" role="log" aria-label="The game so far" tabIndex={0}
        onScroll={({ currentTarget: { scrollHeight, scrollTop, clientHeight } }) => { atEnd.current = scrollHeight - scrollTop - clientHeight < 40; }}>
        {position.earlier && <p className="tod-earlier">Earlier turns are shortened here, and everyone still remembers them.</p>}
        {!lines.length && <p className="ttt-talk-empty">Everything said in this game shows here, and everyone at the table hears it.</p>}
        {lines.map(item => item.divider
          ? <p key={item.id} className="tod-divider"><span>{item.text}</span></p>
          : <div key={item.id} className={`game-table-message tod-message${item.you ? " game-table-message-you" : ""}${item.crisis ? " ttt-talk-crisis" : ""}`}
            data-challenge={item.challenge || undefined}>
            {item.you ? <span className="table-message-avatar"><Icon name="user" size={15}/></span> : <Portrait image={players[item.speaker]?.image}/>}
            <div>
              <strong>{item.name}{item.tag && <span className="tod-tag">{item.tag}</span>}</strong>
              {item.intro && <p>{item.intro}</p>}
              <p className={item.intro ? "tod-prompt" : undefined}>{item.text}</p>
            </div>
          </div>)}
        {speaking && <p className="ttt-talk-typing" role="status">{thinking(match, players)}</p>}
      </div>
      <GameNotices notice={notice} failure={failure} busy={busy}/>

      {paused && <div className="tod-actions"><button className="button primary game-primary" onClick={() => setStatus("resume")}
        disabled={Boolean(pending)}><Icon name="play" size={16}/>Resume</button></div>}

      {can("choose") && <div className="tod-actions" role="group" aria-label="Truth or dare">
        <button className="button primary game-primary tod-pick" onClick={() => act({ type: "choose", kind: "truth" })}>Truth</button>
        <button className="button primary game-primary tod-pick" onClick={() => act({ type: "choose", kind: "dare" })}>Dare</button>
      </div>}

      {moves.includes("challenge") && <form className="tod-composer" onSubmit={event => submit(event, "challenge")}>
        <label htmlFor="tod-challenge">Your {kindName(turn.kind).toLowerCase()} for {activeName}</label>
        <textarea id="tod-challenge" rows={2} value={draft} maxLength={CHALLENGE_CHARS} disabled={busy}
          placeholder={turn.kind === "dare" ? `Dare ${activeName} to…` : `Ask ${activeName}…`} onChange={event => setDraft(event.target.value)}/>
        <div className="tod-actions">
          <button className="button primary game-primary" type="submit" disabled={busy || !draft.trim()}>
            {pending === "challenge" ? "Sending…" : `Give ${kindName(turn.kind)}`}</button>
          {moves.includes("delegate") && others.map(player => <button key={player.key} type="button" className="button soft"
            disabled={busy} onClick={() => act({ type: "delegate", companion: player.key })}>Let {player.name} ask</button>)}
        </div>
      </form>}

      {moves.includes("respond") && <form className="tod-composer" onSubmit={event => submit(event, "respond")}>
        <label htmlFor="tod-answer">{turn.kind === "dare" ? "How you did the dare" : "Your answer"}</label>
        <textarea id="tod-answer" rows={2} value={draft} maxLength={ANSWER_CHARS} disabled={busy}
          placeholder={turn.kind === "dare" ? "Tell everyone how it went…" : "Answer as much or as little as you like…"}
          onChange={event => setDraft(event.target.value)}/>
        <div className="tod-actions">
          <button className="button primary game-primary" type="submit" disabled={busy || !draft.trim()}>
            {pending === "respond" ? "Sending…" : "Answer"}</button>
        </div>
      </form>}

      {moves.includes("say") && <form className="tod-composer" onSubmit={event => submit(event, "say")}>
        <label htmlFor="tod-say">Keep talking</label>
        {cast.length > 1 && <fieldset className="table-talk-cast" disabled={busy}>
          <legend className="sr-only">Who to talk to</legend>
          {[{ key: EVERYONE, name: "Everyone" }, ...cast].map(player => <label key={player.key}>
            <input className="sr-only" type="radio" name="tod-to" value={player.key} checked={talkTo === player.key}
              onChange={() => setTalkTo(player.key)}/>
            <span className={player.image ? undefined : "table-talk-everyone"}>{player.image ? <Portrait image={player.image}/> : <Icon name="people" size={15}/>}{player.name}</span>
          </label>)}
        </fieldset>}
        <textarea id="tod-say" rows={1} value={draft} maxLength={ANSWER_CHARS} disabled={busy}
          placeholder="Say something to the table…" onChange={event => setDraft(event.target.value)}/>
        <div className="tod-actions">
          <button className="button soft" type="submit" disabled={busy || !draft.trim()}>{pending === "say" ? "Sending…" : "Send"}</button>
        </div>
      </form>}

      {active && (moves.includes("spin") || moves.includes("skip")) && <div className="tod-actions tod-turn-actions">
        {moves.includes("spin") && <button className="button primary game-primary" onClick={() => act({ type: "spin" })} disabled={Boolean(pending)}>
          {pending === "spin" ? "Starting…" : turn ? "Next turn" : "Start the first turn"} <Icon name="arrow" size={16}/></button>}
        {moves.includes("skip") && <button className="button soft" onClick={() => act({ type: "skip" })} disabled={Boolean(pending)}>
          {pending === "skip" ? "Skipping…" : "Skip"}</button>}
      </div>}
    </section>}

    {dialog === "sound" && <GameSoundSettings audio={audio} onClose={() => setDialog(null)}/>}
    {dialog === "restart" && <Dialog title="Start over?" onClose={() => setDialog(null)} className="game-preview-dialog">
      <p>This game ends and a new one starts with the same companions. What was said here won’t be kept.</p>
      <div className="game-result-actions">
        <button className="button soft" onClick={() => setDialog(null)}>Keep playing</button>
        <button className="button primary game-primary" onClick={restart}>Start over</button>
      </div>
    </Dialog>}
    {dialog === "end" && <Dialog title="End the game?" onClose={() => setDialog(null)} className="game-preview-dialog">
      <p>You’ll see a short summary. What was said here won’t be kept once the game ends.</p>
      <div className="game-result-actions">
        <button className="button soft" onClick={() => setDialog(null)}>Keep playing</button>
        <button className="button primary game-primary" onClick={end}>End game</button>
      </div>
    </Dialog>}
  </div>;
}
