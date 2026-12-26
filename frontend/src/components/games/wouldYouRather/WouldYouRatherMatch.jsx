import { useEffect, useRef, useState } from "react";
import { changeMatch, playMove, restartMatch, speakMatch } from "../../../api/client";
import { joinNames, tablePlayers } from "../../../lib/games/ludo";
import { EVERYONE } from "../../../lib/games/tableTalk";
import { conflictNotice } from "../../../lib/games/tictactoe";
import { CHOICE_CATEGORIES, LETTERS, categoryName, due, line, lineDelay, nameOf, paced, results, roundStatus, talkFailure, thinking }
  from "../../../lib/games/wouldYouRather";
import Dialog from "../../Dialog";
import { Icon, Portrait } from "../../Ui";
import { GameNotices } from "../GameDice";
import GameTable from "../GameTable";
import GameSoundSettings from "../GameSoundSettings";
import useGameAudio from "../useGameAudio";
import WouldYouRatherResult from "./WouldYouRatherResult";
import { prefersReducedMotion } from "../../../lib/motion";

const QUESTION_CHARS = 300;
const OPTION_CHARS = 200;
const MESSAGE_CHARS = 1000;
const REVEAL_MS = 2400;
const NOTICES = {
  not_now: "That isn’t possible right now. Here’s where the game is.",
  turn_budget_spent: "That’s all the replies this round can have. Go on to the next question.",
  questions_exhausted: "There are no new questions of that kind for this table. Try another category.",
};
const SEAT_STATUS = { thinking: "Thinking…", ready: "Ready", failed: "Couldn’t choose", unavailable: "Couldn’t choose" };
const newest = events => events.at(-1)?.seq ?? 0;

// The server's match is the whole game: the question, the options in the order shown, everyone's
// choices and what may happen next. The page sends the user's moves; while companions owe a choice or a
// line it asks for them (POST /speak). Choices stay hidden until the server reveals them together.
// Every move means the same whatever a companion did meanwhile, so a stale version is retried once.
// Companions' words that arrive together, such as everyone's explanations at a reveal, go up one at a
// time after a "typing" pause (`CHOICE_PACE`). The server already has them all; the page only holds
// them back, and shows the rest at once when the user moves the game on.
export default function WouldYouRatherMatch({ accountId, initial, companions, profileName, onExit, onOpenMatch, onSetUp }) {
  const [match, setMatch] = useState(initial);
  const [pending, setPending] = useState(null);       // the user's move being sent
  const [speaking, setSpeaking] = useState(false);    // companions choosing, or a line being written
  const [notice, setNotice] = useState("");
  const [failure, setFailure] = useState(null);
  const [dialog, setDialog] = useState(null);
  const [draft, setDraft] = useState("");
  const [talkTo, setTalkTo] = useState(initial.participants.length > 2 ? EVERYONE : initial.companion);
  const [asking, setAsking] = useState(false);
  const [own, setOwn] = useState({ question: "", a: "", b: "", to: EVERYONE });
  const [ownError, setOwnError] = useState("");
  const [category, setCategory] = useState(initial.position.category);
  const [animating, setAnimating] = useState(false);
  const audio = useGameAudio();
  const live = useRef(true);
  const latest = useRef(initial);
  const sending = useRef(false);
  const writing = useRef(false);
  const log = useRef(null);
  const atEnd = useRef(true);
  const heard = useRef(initial.position.round?.number ?? 0);
  const shown = useRef(initial.position.round?.revealed ? initial.position.round.number : 0);
  const [upTo, setUpTo] = useState(() => newest(initial.position.events));   // lines on screen, by seq
  const lineAt = useRef(Date.now());   // when the last line went up, or play resumed

  const { position } = match;
  const players = tablePlayers(match, companions, profileName);
  const cast = players.slice(1);
  const round = position.round;
  const active = match.status === "active";
  const paused = match.status === "paused";
  const over = match.status === "completed" || match.status === "abandoned";
  const moves = active ? position.moves : [];
  const busy = Boolean(pending) || speaking;
  const voting = round?.phase === "voting";
  const choiceOf = Object.fromEntries((round?.choices ?? []).map(choice => [choice.seat, choice]));
  const voterOf = Object.fromEntries((round?.voters ?? []).map(voter => [voter.seat, voter]));
  const lines = position.events.filter(event => event.seq <= upTo).map(event => line(event, players));
  const upcoming = position.events.find(event => event.seq > upTo);
  // The companion whose line is next, shown as typing until it goes up. Nothing plays while paused.
  const typist = upcoming && paced(upcoming) && !paused ? upcoming.speaker : null;
  const typing = typist != null ? `${nameOf(players, typist)} is typing…` : speaking ? thinking(match, players) : "";

  useEffect(() => {
    live.current = true;
    return () => { live.current = false; };
  }, []);

  // Ask for what the companions owe whenever there is something and nothing else is on its way.
  useEffect(() => {
    if (due(match) && !failure && !writing.current && !sending.current) speakNext();
  }, [match, failure, pending]);

  // New lines scroll into view, unless the user has scrolled up to read.
  useEffect(() => {
    if (log.current && atEnd.current) log.current.scrollTop = log.current.scrollHeight;
  }, [lines.length, typing]);

  // After a pause, the next line gets its whole wait again.
  useEffect(() => { if (!paused) lineAt.current = Date.now(); }, [paused]);

  // One line at a time, in order: a companion's words wait until long enough after the line before
  // them, which covers any time the server took to write them; anything else goes up at once.
  useEffect(() => {
    if (!upcoming) return undefined;
    if (!paced(upcoming)) {
      showUpTo(upcoming.seq);
      return undefined;
    }
    if (paused) return undefined;
    const timer = setTimeout(() => showUpTo(upcoming.seq), Math.max(0, lineDelay(upcoming.seq) - (Date.now() - lineAt.current)));
    return () => clearTimeout(timer);
  }, [upcoming?.seq, paused]);

  // A new question shows whatever is still waiting from the last one.
  useEffect(() => catchUp(), [round?.number]);

  // What was typed belongs to the round it was typed for.
  useEffect(() => setDraft(""), [round?.number]);

  useEffect(() => {
    if (!round || round.number <= heard.current) return;
    heard.current = round.number;
    audio.chime(560);
  }, [round?.number]);

  // A reveal seen as it happens is animated (and can be skipped); one already revealed on opening isn't.
  useEffect(() => {
    if (!round?.revealed || round.number <= shown.current) return undefined;
    shown.current = round.number;
    audio.chime(700);
    if (prefersReducedMotion()) return undefined;
    setAnimating(true);
    const timer = setTimeout(() => setAnimating(false), REVEAL_MS);
    return () => clearTimeout(timer);
  }, [round?.revealed, round?.number]);

  function showUpTo(seq) {
    lineAt.current = Date.now();
    setUpTo(current => Math.max(current, seq));
  }

  // Everything the server has sent goes up now, and the line being waited for stops waiting.
  function catchUp() {
    const last = newest(latest.current.position.events);
    if (last > upTo) showUpTo(last);
  }

  function adopt(next) {
    const previous = latest.current;
    if (next.id === previous.id && next.version < previous.version) return;   // overtaken by a newer answer
    latest.current = next;
    setMatch(next);
  }

  async function speakNext() {
    const current = latest.current;
    if (!due(current) || writing.current) return;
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
    catchUp();
    // A retry resends the same action_id, so the server applies it only once.
    const actionId = crypto.randomUUID();
    const send = version => playMove(accountId, match.id, { action, version, action_id: actionId });
    return run(action.type, async () => {
      try {
        return await send(latest.current.version);
      } catch (error) {
        // A companion's choice or line landed meanwhile; the move still means the same.
        const fresh = error.code === "version_conflict" && error.match;
        if (!fresh || !fresh.legal_moves.includes(action.type)) throw error;
        adopt(fresh);
        return send(fresh.version);
      }
    });
  }

  async function askOwn(event) {
    event.preventDefault();
    const question = own.question.trim();
    const a = own.a.trim();
    const b = own.b.trim();
    if (!question || !a || !b) return setOwnError("Write the question and both options.");
    if (a.toLowerCase() === b.toLowerCase()) return setOwnError("Give two different options.");
    if (busy) return undefined;
    setOwnError("");
    if (await act({ type: "ask", question, option_a: a, option_b: b, to: own.to })) {
      setAsking(false);
      setOwn({ question: "", a: "", b: "", to: own.to });
    }
    return undefined;
  }

  async function say(event) {
    event.preventDefault();
    const text = draft.trim();
    if (!text || busy) return;
    if (await act({ type: "say", text, to: talkTo })) setDraft("");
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

  function seatNote(seat) {
    if (!round || over) return "";
    if (round.revealed) {
      const choice = choiceOf[seat];
      if (!choice) return "";
      return choice.option ? `Chose ${choice.option}` : seat === 0 ? "Passed" : "Didn’t choose";
    }
    if (round.result === "skipped") return "";
    if (seat === 0) return round.user_votes ? (round.my_choice ? "Chosen" : "Choosing") : "";
    return voting && voterOf[seat] ? SEAT_STATUS[voterOf[seat].status] : "";
  }

  const status = roundStatus(match, players);
  const unfinished = active || paused;
  const canVote = moves.includes("vote") && !pending;
  const asked = round?.mode === "ask";
  const tally = results(round);
  const whoAsked = round && (round.source === "custom" ? (asked ? `You asked ${nameOf(players, round.to)}` : "Your question")
    : round.by ? `From ${nameOf(players, round.by)}` : "");

  const seats = <ul className="tod-seats" aria-label="Players">
    {players.map(player => {
      const note = seatNote(player.seat);
      const next = speaking && !voting && round?.steps[0]?.speaker === player.seat;
      const choosing = speaking && voting && voterOf[player.seat]?.status === "thinking";
      const lit = typist != null ? typist === player.seat : next || choosing;
      return <li key={player.seat} className="tod-seat" data-speaking={lit || undefined}>
        {player.image ? <Portrait image={player.image}/> : <span className="table-seat-avatar"><Icon name="user" size={19}/></span>}
        <span className="tod-seat-name"><strong>{player.name}{player.seat === 0 && <span className="sr-only"> (you)</span>}</strong>
          {note && <small>{note}</small>}</span>
      </li>;
    })}
  </ul>;

  return <div className="wyr-page tod-page ludo-page" data-status={match.status}>
    <header className="ludo-preview-heading">
      <div>
        <button className="game-back text-button" onClick={onExit}><Icon name="back" size={17}/>Back to games</button>
        <div className="ludo-preview-title"><h1>Would You Rather</h1>{round && !over && <span className="game-tag">Question {round.number}</span>}</div>
        <p>With {joinNames(cast.map(companion => companion.name))}. No scores and no right answers: choose, explain, and see where everyone lands.</p>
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

    {over && <>
      {seats}
      <WouldYouRatherResult match={match} players={players} busy={Boolean(pending)} onRematch={restart} onExit={onExit}
        onChangeCompanions={() => onSetUp?.({ game: "would-you-rather", keys: cast.map(companion => companion.key),
          wouldYouRather: { category: position.category }, focus: "companions" })}/>
    </>}

    {/* Ludo's table: the question and everything that moves the game on beside the conversation, which scrolls on its own. */}
    {!over && <GameTable boardTitle="Would You Rather table" board={<>
      {seats}
      <section className="tod-stage wyr-stage" data-paused={paused || undefined} aria-labelledby="wyr-status">
        <div className="tod-status">
          <h2 id="wyr-status">{status.title}</h2>
          {status.detail && <p role="status">{status.detail}</p>}
        </div>

        {round && round.result !== "skipped" && <div className="wyr-card" data-animate={animating || undefined}>
          <p className="wyr-card-meta">
            <span>{round.source === "custom" ? "Your own question" : categoryName(round.question.category) || "Question"}</span>
            {whoAsked && <span>{whoAsked}</span>}
          </p>
          <h3 className="wyr-question" id="wyr-question">{round.question.text}</h3>
          <ul className="wyr-options" aria-labelledby="wyr-question">
            {round.question.options.map((text, index) => {
              const letter = LETTERS[index];
              const mine = round.my_choice === letter;
              const result = tally[index];
              if (!round.revealed && round.user_votes) {
                return <li key={letter}><button type="button" className="wyr-option" aria-pressed={mine}
                  disabled={!canVote} onClick={() => act({ type: "vote", option: letter })}>
                  <span className="quiz-letter" aria-hidden="true">{letter}</span><span>{text}</span>
                  {mine && <small>Your choice</small>}
                </button></li>;
              }
              return <li key={letter} className="wyr-option" data-mine={mine || undefined}>
                <span className="quiz-letter" aria-hidden="true">{letter}</span><span>{text}</span>
                {result && <span className="wyr-result">
                  <span className="wyr-bar" aria-hidden="true"><i style={{ "--wyr-share": `${result.percent}%` }}/></span>
                  <span className="wyr-count">{result.count} {result.count === 1 ? "vote" : "votes"} · {result.percent}%</span>
                  {result.seats.length > 0 && <span className="wyr-voters" aria-label={`Chosen by ${joinNames(result.seats.map(seat => nameOf(players, seat, { you: "you" })))}`}>
                    {result.seats.map(seat => players[seat]?.image
                      ? <Portrait key={seat} image={players[seat].image}/>
                      : <span key={seat} className="table-seat-avatar"><Icon name="user" size={13}/></span>)}
                  </span>}
                </span>}
              </li>;
            })}
          </ul>
          {animating && <button type="button" className="text-button wyr-skip-animation" onClick={() => setAnimating(false)}>Skip animation</button>}
          {(moves.includes("pass") || moves.includes("retry") || moves.includes("reveal")) && <div className="tod-actions">
            {moves.includes("pass") && <button className="button soft" onClick={() => act({ type: "pass" })} disabled={Boolean(pending)}>
              {pending === "pass" ? "Passing…" : "Pass on this one"}</button>}
            {moves.includes("retry") && <button className="button soft" onClick={() => act({ type: "retry" })} disabled={busy}>
              {pending === "retry" ? "Trying…" : "Try again"}</button>}
            {moves.includes("reveal") && <button className="button soft" onClick={() => act({ type: "reveal" })} disabled={busy}>
              {pending === "reveal" ? "Revealing…" : "Go on without them"}</button>}
          </div>}
        </div>}

        {paused && <div className="tod-actions"><button className="button primary game-primary" onClick={() => setStatus("resume")}
          disabled={Boolean(pending)}><Icon name="play" size={16}/>Resume</button></div>}

        {active && <div className="tod-actions tod-turn-actions">
          {moves.includes("next") && <>
            <button className="button primary game-primary" onClick={() => act({ type: "next", category })} disabled={Boolean(pending)}>
              {pending === "next" ? "Finding one…" : round ? "Next question" : "Show the first question"} <Icon name="arrow" size={16}/></button>
            <label className="wyr-category"><span>From</span>
              <select value={category} disabled={Boolean(pending)} onChange={event => setCategory(event.target.value)}>
                {CHOICE_CATEGORIES.filter(option => !option.alone || cast.length === 1).map(option =>
                  <option key={option.key} value={option.key}>{option.name}</option>)}
              </select></label>
          </>}
          {moves.includes("ask") && !asking && <button className="button soft" onClick={() => setAsking(true)} disabled={Boolean(pending)}>
            Ask your own</button>}
          {moves.includes("skip") && <button className="button soft" onClick={() => act({ type: "skip" })} disabled={Boolean(pending)}>
            {pending === "skip" ? "Skipping…" : "Skip"}</button>}
        </div>}
        <GameNotices notice={notice} failure={failure} busy={busy}/>

        {asking && moves.includes("ask") && <form className="tod-composer wyr-ask" onSubmit={askOwn} noValidate>
          <fieldset disabled={Boolean(pending)}>
            <legend>Ask your own question</legend>
            <label htmlFor="wyr-own-question">Would you rather…</label>
            <textarea id="wyr-own-question" rows={2} value={own.question} maxLength={QUESTION_CHARS}
              placeholder="Would you rather…" onChange={event => setOwn({ ...own, question: event.target.value })}/>
            <div className="wyr-ask-options">
              <label htmlFor="wyr-own-a">Option A</label>
              <input id="wyr-own-a" value={own.a} maxLength={OPTION_CHARS} onChange={event => setOwn({ ...own, a: event.target.value })}/>
              <label htmlFor="wyr-own-b">Option B</label>
              <input id="wyr-own-b" value={own.b} maxLength={OPTION_CHARS} onChange={event => setOwn({ ...own, b: event.target.value })}/>
            </div>
            <fieldset className="table-talk-cast">
              <legend>Who answers</legend>
              {[{ key: EVERYONE, name: "Everyone" }, ...cast.map(player => ({ ...player, name: `Just ${player.name}` }))].map(player => <label key={player.key}>
                <input className="sr-only" type="radio" name="wyr-own-to" value={player.key} checked={own.to === player.key}
                  onChange={() => setOwn({ ...own, to: player.key })}/>
                <span className={player.image ? undefined : "table-talk-everyone"}>{player.image ? <Portrait image={player.image}/> : <Icon name="people" size={15}/>}{player.name}</span>
              </label>)}
            </fieldset>
            {ownError && <p className="game-picker-error" role="alert">{ownError}</p>}
            <div className="tod-actions">
              <button className="button primary game-primary" type="submit">{pending === "ask" ? "Asking…" : "Ask"}</button>
              <button className="button soft" type="button" onClick={() => { setAsking(false); setOwnError(""); }}>Cancel</button>
            </div>
          </fieldset>
        </form>}
      </section>
    </>} conversation={<section className="game-conversation ttt-talk game-conversation-tall wyr-talk" aria-labelledby="wyr-talk-title">
      <div className="game-panel-heading"><h2 id="wyr-talk-title">Table talk</h2></div>
      <div ref={log} className="game-conversation-log wyr-log" role="log" aria-label="The game so far" tabIndex={0}
        onScroll={({ currentTarget: { scrollHeight, scrollTop, clientHeight } }) => { atEnd.current = scrollHeight - scrollTop - clientHeight < 40; }}>
        {position.earlier && <p className="tod-earlier">Earlier questions are shortened here, and everyone still remembers them.</p>}
        {!lines.length && <p className="ttt-talk-empty">Questions, everyone’s choices and what they say about them show here once they’re revealed.</p>}
        {lines.map((item, index) => <div key={item.id}>
          {item.question && index > 0 && <p className="tod-divider"><span>Question {item.round}</span></p>}
          <div className={`game-table-message tod-message${item.you ? " game-table-message-you" : ""}${item.crisis ? " ttt-talk-crisis" : ""}`}
            data-challenge={item.question || undefined}>
            {item.you ? <span className="table-message-avatar"><Icon name="user" size={15}/></span> : <Portrait image={players[item.speaker]?.image}/>}
            <div>
              <strong>{item.name}{item.tag && <span className="tod-tag">{item.tag}</span>}</strong>
              <p className={item.question ? "tod-prompt" : undefined}>{item.text}</p>
              {item.question && item.options.length === 2 && <p className="wyr-line-options">A: {item.options[0]} · B: {item.options[1]}</p>}
              {item.choice && item.option && item.text !== `${item.option}: ${item.picked}` && <p className="wyr-line-picked">{item.option}: {item.picked}</p>}
            </div>
          </div>
        </div>)}
        {typing && <p className="ttt-talk-typing" role="status">{typing}</p>}
      </div>
      {moves.includes("say") && cast.length > 1 && <fieldset className="table-talk-cast" disabled={busy}>
        <legend className="sr-only">Who to talk to</legend>
        {[{ key: EVERYONE, name: "Everyone" }, ...cast].map(player => <label key={player.key}>
          <input className="sr-only" type="radio" name="wyr-to" value={player.key} checked={talkTo === player.key}
            onChange={() => setTalkTo(player.key)}/>
          <span className={player.image ? undefined : "table-talk-everyone"}>{player.image ? <Portrait image={player.image}/> : <Icon name="people" size={15}/>}{player.name}</span>
        </label>)}
      </fieldset>}
      {moves.includes("say") && <form className="ttt-talk-form wyr-say" onSubmit={say}>
        <label className="sr-only" htmlFor="wyr-say">Talk it over</label>
        <textarea id="wyr-say" rows={1} value={draft} maxLength={MESSAGE_CHARS} disabled={busy}
          placeholder="Say something about it…" onChange={event => setDraft(event.target.value)}/>
        <button className="button primary game-primary" type="submit" disabled={busy || !draft.trim()}>{pending === "say" ? "Sending…" : "Send"}</button>
      </form>}
    </section>}/>}

    {dialog === "sound" && <GameSoundSettings audio={audio} onClose={() => setDialog(null)}/>}
    {dialog === "restart" && <Dialog title="Start over?" onClose={() => setDialog(null)} className="game-preview-dialog">
      <p>This game ends and a new one starts with the same companions. What was chosen and said here won’t be kept.</p>
      <div className="game-result-actions">
        <button className="button soft" onClick={() => setDialog(null)}>Keep playing</button>
        <button className="button primary game-primary" onClick={restart}>Start over</button>
      </div>
    </Dialog>}
    {dialog === "end" && <Dialog title="End the game?" onClose={() => setDialog(null)} className="game-preview-dialog">
      <p>You’ll see a short summary. What was chosen and said here won’t be kept once the game ends.</p>
      <div className="game-result-actions">
        <button className="button soft" onClick={() => setDialog(null)}>Keep playing</button>
        <button className="button primary game-primary" onClick={end}>End game</button>
      </div>
    </Dialog>}
  </div>;
}
