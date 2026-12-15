import { useEffect, useRef, useState } from "react";
import { changeMatch, playMove, restartMatch, speakMatch } from "../../../api/client";
import { joinNames, tablePlayers } from "../../../lib/games/ludo";
import { EVERYONE } from "../../../lib/games/tableTalk";
import { conflictNotice } from "../../../lib/games/tictactoe";
import { ANSWERS, ANY, GUESS_CHARS, MYSTERY_CATEGORIES, QUESTION_CHARS, SECRET_ALIASES, SECRET_CHARS, TWENTY_QUESTIONS, categoryName,
  clueText, due, hostLine, line, lineDelay, mergeEvents, nameOf, paced, seatNote, talkFailure, thinking, turnStatus }
  from "../../../lib/games/twentyQuestions";
import Dialog from "../../Dialog";
import { Icon, Portrait } from "../../Ui";
import { GameNotices } from "../GameDice";
import GameTable from "../GameTable";
import GameSoundSettings from "../GameSoundSettings";
import useGameAudio from "../useGameAudio";
import TwentyQuestionsResult from "./TwentyQuestionsResult";

const MESSAGE_CHARS = 1000;
const NOTICES = {
  not_now: "That isn’t possible right now. Here’s where the game is.",
  turn_budget_spent: "That’s all the tries for this turn. Skip it to go on.",
  nothing_pending: "",
};
const newest = events => events.at(-1)?.seq ?? 0;
const splitNames = text => text.split(",").map(name => name.trim()).filter(Boolean);

// The server's match is the whole game: who hosts, the attempt counter, whose turn it is and what may happen
// next. The page sends the user's moves; whenever a companion owes the game something (`position.owed`) it
// asks for it (POST /speak), one request at a time. The mystery itself never reaches the page unless the user
// hosts it, or the game is over.
// Companions' words go up one at a time after a "typing" pause (`CLUE_PACE`); what they asked or answered is
// shown on the card, and the user's buttons appear, only once their line is up. The server already has it.
// A finished game is ended as soon as its last lines are in, and the page keeps what was said until the user
// leaves, since ending erases it on the server.
export default function TwentyQuestionsMatch({ accountId, initial, companions, profileName, onExit, onOpenMatch, onSetUp }) {
  const [match, setMatch] = useState(initial);
  const [events, setEvents] = useState(initial.position.events);
  const [pending, setPending] = useState(null);       // the user's move being sent
  const [speaking, setSpeaking] = useState(false);    // a companion's request on its way
  const [notice, setNotice] = useState("");
  const [failure, setFailure] = useState(null);
  const [dialog, setDialog] = useState(null);
  const [draft, setDraft] = useState("");
  const [talkTo, setTalkTo] = useState(initial.participants.length > 2 ? EVERYONE : initial.companion);
  const [clue, setClue] = useState("");
  const [clueError, setClueError] = useState("");
  const [secret, setSecret] = useState({ text: "", aliases: "", category: initial.position.setup?.category ?? ANY });
  const [secretError, setSecretError] = useState("");
  const [reveal, setReveal] = useState(false);
  const audio = useGameAudio();
  const live = useRef(true);
  const latest = useRef(initial);
  const sending = useRef(false);
  const writing = useRef(false);
  const ending = useRef(false);
  const log = useRef(null);
  const atEnd = useRef(true);
  const answer = useRef(initial.position.result?.answer ?? initial.position.secret?.answer ?? null);
  const [upTo, setUpTo] = useState(() => newest(initial.position.events));   // lines on screen, by seq
  const lineAt = useRef(Date.now());   // when the last line went up, or play resumed

  const { position } = match;
  const players = tablePlayers(match, companions, profileName);
  const cast = players.slice(1);
  const turn = position.turn;
  const active = match.status === "active";
  const paused = match.status === "paused";
  const over = match.status === "completed" || match.status === "abandoned";
  const moves = active ? position.moves : [];
  const busy = Boolean(pending) || speaking;
  const lines = events.filter(event => event.seq <= upTo).map(event => line(event, players));
  const upcoming = events.find(event => event.seq > upTo);
  const caughtUp = !upcoming;
  // The companion whose line is next, shown as typing until it goes up. Nothing plays while paused.
  const typist = upcoming && paced(upcoming) && !paused ? upcoming.speaker : null;
  const typing = typist != null ? `${nameOf(players, typist)} is typing…` : speaking ? thinking(match, players) : "";
  // What the card shows waits for the lines that announce it.
  const heldBack = events.filter(event => event.seq > upTo && (event.type === "answer" || event.type === "verdict"));
  const used = Math.max(0, position.attempts - heldBack.length);
  const firstHeld = Math.min(...heldBack.map(event => event.n), Infinity);
  const clues = position.log.filter(entry => entry.n < firstHeld);
  const result = position.result && !events.some(event => event.seq > upTo && event.type === "reveal") ? position.result : null;
  const shownAnswer = result ? result.answer ?? answer.current : null;

  useEffect(() => {
    live.current = true;
    return () => { live.current = false; };
  }, []);

  // Ask for what the companions owe whenever there is something and nothing else is on its way.
  useEffect(() => {
    if (due(match) && !failure && !writing.current && !sending.current) speakNext();
  }, [match, failure, pending]);

  // A finished game is ended once its last lines are in and on screen, so it counts as played.
  useEffect(() => {
    if (!active || !position.result || position.owed || upcoming || pending || speaking || failure || ending.current) return;
    ending.current = true;
    act({ type: "end" }).then(done => { if (!done) ending.current = false; });
  }, [match, upcoming?.seq, pending, speaking, failure]);

  // New lines scroll into view, unless the user has scrolled up to read.
  useEffect(() => {
    if (log.current && atEnd.current) log.current.scrollTop = log.current.scrollHeight;
  }, [lines.length, typing]);

  // After a pause, the next line gets its whole wait again.
  useEffect(() => { if (!paused) lineAt.current = Date.now(); }, [paused]);

  // One line at a time, in order: a companion's words wait until long enough after the line before them,
  // which covers any time the server took to write them; anything else goes up at once.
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

  useEffect(() => { if (result) audio.chime(result.outcome === "solved" ? 760 : 520); }, [Boolean(result)]);

  // What was typed belongs to the turn it was typed for.
  useEffect(() => { setClue(""); setClueError(""); }, [turn?.number]);

  function showUpTo(seq) {
    lineAt.current = Date.now();
    setUpTo(current => Math.max(current, seq));
  }

  // Everything the server has sent goes up now, and the line being waited for stops waiting.
  function catchUp() {
    const last = newest(events);
    if (last > upTo) showUpTo(last);
  }

  function adopt(next) {
    const previous = latest.current;
    if (next.id === previous.id && next.version < previous.version) return;   // overtaken by a newer answer
    latest.current = next;
    answer.current = next.position.result?.answer ?? next.position.secret?.answer ?? answer.current;
    // Ending erases the conversation on the server; what this page was shown stays until the user leaves.
    if (!next.position.erased) setEvents(current => mergeEvents(current, next.position.events));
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
        if (NOTICES[error.code] != null) setNotice(NOTICES[error.code]);
        else if (error.status === 429) setFailure({ text: talkFailure(error), retry: () => setFailure(null) });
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
        setNotice(NOTICES[error.code] || (error.status === 409 && error.code?.startsWith("invalid_") ? error.message : conflictNotice(error)));
      } else {
        setFailure({ text: talkFailure(error), retry: () => run(kind, request, done) });
      }
      return false;
    } finally {
      sending.current = false;
      if (live.current) setPending(null);
    }
  }

  // A companion's line may land while a move is on its way; the move still means the same, so a stale
  // version is tried once more. A retry resends the same action_id, so the server applies it only once.
  async function send(action) {
    const actionId = crypto.randomUUID();
    const post = version => playMove(accountId, latest.current.id, { action, version, action_id: actionId });
    try {
      return await post(latest.current.version);
    } catch (error) {
      const fresh = error.code === "version_conflict" && error.match;
      if (!fresh || !fresh.legal_moves.includes(action.type)) throw error;
      adopt(fresh);
      return post(fresh.version);
    }
  }

  function act(action) {
    atEnd.current = true;
    catchUp();
    return run(action.type, () => send(action));
  }

  // Ends a finished game first, so leaving it or playing again counts it as played, not abandoned.
  async function settled() {
    const current = latest.current;
    if (current.status !== "active" || !current.position.result) return current;
    const next = await send({ type: "end" });
    if (live.current) adopt(next);
    return next;
  }

  async function ask(event) {
    event.preventDefault();
    const text = clue.trim();
    if (!text) return setClueError("Write a yes-or-no question first.");
    if (text.length > QUESTION_CHARS) return setClueError("Keep it to one short question.");
    setClueError("");
    if (await act({ type: "question", text })) setClue("");
    return undefined;
  }

  async function guess() {
    const text = clue.trim();
    if (!text) return setClueError("Type your guess in the box first.");
    if (text.length > GUESS_CHARS) return setClueError("A guess is just the name of the thing: a few words.");
    setClueError("");
    if (await act({ type: "guess", text })) setClue("");
    return undefined;
  }

  async function lockSecret(event) {
    event.preventDefault();
    const text = secret.text.trim();
    const aliases = splitNames(secret.aliases);
    if (!text) return setSecretError("Write your secret, or let the game pick one for you.");
    if (aliases.length > SECRET_ALIASES) return setSecretError(`Add at most ${SECRET_ALIASES} other names.`);
    if ([text, ...aliases].some(name => name.length > SECRET_CHARS)) return setSecretError("Keep each name short: a few words at most.");
    setSecretError("");
    if (await act({ type: "secret", text, aliases, category: secret.category })) setSecret({ ...secret, text: "", aliases: "" });
    return undefined;
  }

  function pickForMe() {
    setSecretError("");
    act({ type: "secret", from_bank: true, category: secret.category });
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
    run("restart", async () => {
      await settled();
      return restartMatch(accountId, latest.current.id, body);
    }, next => onOpenMatch(next.id, next, { replace: true }));
  }

  function setUpAgain(focus) {
    const options = { mode: position.mode, host: position.setup?.host ?? null, category: position.setup?.category ?? ANY };
    run("leave", settled, () => onSetUp?.({ game: TWENTY_QUESTIONS, keys: cast.map(companion => companion.key), twentyQuestions: options, focus }));
  }

  function exit() {
    if (!active || !position.result) return onExit();
    return run("leave", settled, () => onExit());
  }

  function end() {
    setDialog(null);
    act({ type: "end" });
  }

  // While a line waits to go up, the headline says whose it is rather than what it says, and never the result.
  const status = paused || caughtUp ? turnStatus(match, players)
    : { title: upcoming.speaker === 0 ? "One moment…" : upcoming.speaker === position.host ? `${nameOf(players, position.host)} is answering`
      : `${nameOf(players, upcoming.speaker)}’s turn`, detail: "" };
  const unfinished = active || paused;
  const phase = turn?.phase;
  const ready = caughtUp && !result;
  const myTurn = ready && moves.includes("question");
  const answering = ready && moves.includes("host_answer") && turn?.question;
  const judging = ready && moves.includes("judge") && turn?.guess;
  const choosing = active && moves.includes("secret");
  const asker = turn?.question ? nameOf(players, turn.question.by) : "";
  const hidden = position.secret ? null : position.host === 0 ? "Your secret" : `Only ${nameOf(players, position.host)} knows it`;

  const seats = <ul className="tod-seats" aria-label="Players">
    {players.map(player => {
      const lit = typist != null ? typist === player.seat : speaking && position.owed?.seat === player.seat;
      const note = seatNote(position, player.seat);
      return <li key={player.seat} className="tod-seat" data-speaking={lit || undefined}
        aria-current={!result && turn && phase !== "secret" && turn.seat === player.seat ? "true" : undefined}>
        {player.image ? <Portrait image={player.image}/> : <span className="table-seat-avatar"><Icon name="user" size={19}/></span>}
        <span className="tod-seat-name"><strong>{player.name}{player.seat === 0 && <span className="sr-only"> (you)</span>}</strong>
          {note && <small>{note}</small>}</span>
      </li>;
    })}
  </ul>;

  const board = <>
    {seats}
    <section className="tod-stage tq-stage" data-paused={paused || undefined} aria-labelledby={result ? "tq-result-title" : "tq-status"}>
      {!result && <div className="tod-status">
        <h2 id="tq-status">{status.title}</h2>
        {status.detail && <p role="status">{status.detail}</p>}
      </div>}

      {result && <TwentyQuestionsResult result={result} answer={shownAnswer} position={position} players={players} match={match}
        busy={Boolean(pending)} onRematch={restart} onChangeCompanions={() => setUpAgain("companions")}
        onChangeMode={() => setUpAgain("mode")} onExit={exit}/>}

      {!result && turn && phase !== "secret" && <div className="tq-card">
        <p className="tq-card-meta">
          <span>{categoryName(position.category) || "Category not shared"}</span>
          <span>{hostLine(position, players)}</span>
        </p>
        <div className="tq-mystery">
          <span className="tq-mystery-icon" aria-hidden="true"><Icon name="lock" size={20}/></span>
          {position.secret
            ? <div>
              <p>Your secret: <strong className="tq-secret-text">{reveal ? position.secret.answer : "• • • • •"}</strong>
                <button type="button" className="text-button" onClick={() => setReveal(!reveal)} aria-pressed={reveal}>{reveal ? "Hide" : "Show"}</button></p>
              <small>Only you and the game know it. Your companions never see it.</small>
            </div>
            : <div><p><strong>Hidden mystery</strong></p><small>{hidden}. The game keeps it locked until the end.</small></div>}
        </div>
        <div className="tq-attempts">
          <p><span>Attempt {Math.min(used + 1, position.max_attempts)} of {position.max_attempts}</span>
            <span>{position.max_attempts - used} left</span></p>
          <div className="tq-meter" role="progressbar" aria-label="Attempts used" aria-valuemin={0} aria-valuemax={position.max_attempts}
            aria-valuenow={used} aria-valuetext={`${used} of ${position.max_attempts} attempts used`}>
            <i style={{ "--tq-used": `${(100 * used) / position.max_attempts}%` }}/>
          </div>
        </div>

        {answering && <div className="tq-current">
          <p className="tq-current-label">{asker} asks</p>
          <h3 className="tq-question" id="tq-question">{turn.question.text}</h3>
          <div className="tq-answers" role="group" aria-labelledby="tq-question">
            {ANSWERS.map(option => <button key={option.key} type="button" className="button soft tq-answer" data-answer={option.key}
              disabled={Boolean(pending)} onClick={() => act({ type: "host_answer", answer: option.key })}>{option.name}</button>)}
          </div>
        </div>}

        {judging && <div className="tq-current">
          <p className="tq-current-label">{nameOf(players, turn.guess.by)}’s final guess</p>
          <h3 className="tq-question" id="tq-guess">{turn.guess.text}</h3>
          <div className="tq-answers" role="group" aria-labelledby="tq-guess">
            <button type="button" className="button primary game-primary" disabled={Boolean(pending)} onClick={() => act({ type: "judge", correct: true })}>
              Yes, that’s it</button>
            <button type="button" className="button soft" disabled={Boolean(pending)} onClick={() => act({ type: "judge", correct: false })}>
              No, it isn’t</button>
          </div>
        </div>}

        {ready && !answering && !judging && turn?.question && position.host !== 0 && <div className="tq-current">
          <p className="tq-current-label">{asker === "You" ? "You asked" : `${asker} asked`}</p>
          <h3 className="tq-question">{turn.question.text}</h3>
        </div>}

        {myTurn && <form className="tq-ask" onSubmit={ask} noValidate>
          <label htmlFor="tq-ask">Ask a yes-or-no question, or type your final guess</label>
          <input id="tq-ask" value={clue} maxLength={QUESTION_CHARS} autoComplete="off" disabled={Boolean(pending)}
            placeholder="Is it something you’d find at home?" onChange={event => { setClue(event.target.value); setClueError(""); }}/>
          {clueError && <p className="game-picker-error" role="alert">{clueError}</p>}
          <div className="tod-actions">
            <button className="button primary game-primary" type="submit" disabled={Boolean(pending)}>
              {pending === "question" ? "Asking…" : "Ask question"}</button>
            <button className="button soft" type="button" onClick={guess} disabled={Boolean(pending)}>
              {pending === "guess" ? "Guessing…" : "Make final guess"}</button>
          </div>
          <p className="tq-hint">A question or a guess each uses one attempt. A right guess solves it at once.</p>
        </form>}
      </div>}

      {choosing && <form className="tod-composer tq-secret" onSubmit={lockSecret} noValidate>
        <fieldset disabled={Boolean(pending)}>
          <legend>Your secret</legend>
          <p className="tq-hint">Only you and the game will know it. Your companions never see it, and it isn’t kept once the game ends.</p>
          <label htmlFor="tq-secret">What are you thinking of?</label>
          <input id="tq-secret" value={secret.text} maxLength={SECRET_CHARS} autoComplete="off" spellCheck={false}
            placeholder="A thing, a person or a place" onChange={event => setSecret({ ...secret, text: event.target.value })}/>
          <label htmlFor="tq-aliases">Other names it goes by <span className="tq-optional">(optional, separated by commas)</span></label>
          <input id="tq-aliases" value={secret.aliases} autoComplete="off" spellCheck={false} placeholder="Fridge, Frij"
            onChange={event => setSecret({ ...secret, aliases: event.target.value })}/>
          <label htmlFor="tq-secret-category">Category <span className="tq-optional">(told to the guessers)</span></label>
          <select id="tq-secret-category" value={secret.category} onChange={event => setSecret({ ...secret, category: event.target.value })}>
            {MYSTERY_CATEGORIES.map(option => <option key={option.key} value={option.key}>{option.key === ANY ? "Don’t say" : option.name}</option>)}
          </select>
          {secretError && <p className="game-picker-error" role="alert">{secretError}</p>}
          <div className="tod-actions">
            <button className="button primary game-primary" type="submit">{pending === "secret" ? "Locking…" : "Lock my secret"}</button>
            <button className="button soft" type="button" onClick={pickForMe}>Pick one for me</button>
          </div>
        </fieldset>
      </form>}

      {paused && <div className="tod-actions"><button className="button primary game-primary" onClick={() => setStatus("resume")}
        disabled={Boolean(pending)}><Icon name="play" size={16}/>Resume</button></div>}

      {active && ready && (moves.includes("retry") || moves.includes("skip")) && <div className="tod-actions tod-turn-actions">
        {moves.includes("retry") && <button className="button primary game-primary" onClick={() => act({ type: "retry" })} disabled={busy}>
          {pending === "retry" ? "Trying…" : "Try again"}</button>}
        {moves.includes("skip") && <button className="button soft" onClick={() => act({ type: "skip" })} disabled={Boolean(pending)}>
          {pending === "skip" ? "Skipping…" : turn?.seat === 0 && phase === "acting" ? "Pass my turn" : "Skip this turn"}</button>}
      </div>}
      <GameNotices notice={notice} failure={failure} busy={busy}/>

      {!result && clues.length > 0 && <section className="tq-clues" aria-labelledby="tq-clues-title">
        <h3 id="tq-clues-title">Clues so far</h3>
        <ol>{clues.map(entry => {
          const item = clueText(entry, players);
          return <li key={entry.n} value={entry.n}><span className="tq-clue-who">{item.who}</span>
            <span className="tq-clue-text">{item.text}</span>
            <span className="tq-clue-answer" data-answer={entry.answer ?? (entry.correct ? "right" : "wrong")}>{item.answer}</span></li>;
        })}</ol>
      </section>}
    </section>
  </>;

  const conversation = <section className="game-conversation ttt-talk game-conversation-tall tq-talk" aria-labelledby="tq-talk-title">
    <div className="game-panel-heading"><h2 id="tq-talk-title">Table talk</h2></div>
    <div ref={log} className="game-conversation-log tq-log" role="log" aria-label="The game so far" tabIndex={0}
      onScroll={({ currentTarget: { scrollHeight, scrollTop, clientHeight } }) => { atEnd.current = scrollHeight - scrollTop - clientHeight < 40; }}>
      {position.earlier && <p className="tod-earlier">Earlier turns are shortened here, and everyone still remembers them.</p>}
      {!lines.length && <p className="ttt-talk-empty">{over ? "What was asked and said isn’t kept once a game ends."
        : "Questions, answers and everything said at the table show here."}</p>}
      {lines.map(item => <div key={item.id}
        className={`game-table-message tod-message${item.you ? " game-table-message-you" : ""}${item.crisis ? " ttt-talk-crisis" : ""}`}
        data-challenge={item.prompt ? true : undefined}>
        {item.you ? <span className="table-message-avatar"><Icon name="user" size={15}/></span> : <Portrait image={players[item.speaker]?.image}/>}
        <div>
          <strong>{item.name}{item.tag && <span className="tod-tag">{item.tag}</span>}</strong>
          {item.text && <p>{item.text}</p>}
          {item.prompt && item.prompt !== item.text && <p className="tod-prompt">{item.prompt}</p>}
        </div>
      </div>)}
      {typing && <p className="ttt-talk-typing" role="status">{typing}</p>}
    </div>
    {moves.includes("say") && cast.length > 1 && <fieldset className="table-talk-cast" disabled={busy}>
      <legend className="sr-only">Who to talk to</legend>
      {[{ key: EVERYONE, name: "Everyone" }, ...cast].map(player => <label key={player.key}>
        <input className="sr-only" type="radio" name="tq-to" value={player.key} checked={talkTo === player.key}
          onChange={() => setTalkTo(player.key)}/>
        <span className={player.image ? undefined : "table-talk-everyone"}>{player.image ? <Portrait image={player.image}/> : <Icon name="people" size={15}/>}{player.name}</span>
      </label>)}
    </fieldset>}
    {moves.includes("say") && <form className="ttt-talk-form wyr-say" onSubmit={say}>
      <label className="sr-only" htmlFor="tq-say">Chat with the table</label>
      <textarea id="tq-say" rows={1} value={draft} maxLength={MESSAGE_CHARS} disabled={busy}
        placeholder="Chat with the table (it isn’t a question in the game)" onChange={event => setDraft(event.target.value)}/>
      <button className="button primary game-primary" type="submit" disabled={busy || !draft.trim()}>{pending === "say" ? "Sending…" : "Send"}</button>
    </form>}
  </section>;

  return <div className="tq-page tod-page ludo-page" data-status={match.status}>
    <header className="ludo-preview-heading">
      <div>
        <button className="game-back text-button" onClick={exit}><Icon name="back" size={17}/>Back to games</button>
        <div className="ludo-preview-title"><h1>20 Questions</h1>
          {!result && unfinished && phase !== "secret" && <span className="game-tag">Attempt {Math.min(used + 1, position.max_attempts)} of {position.max_attempts}</span>}</div>
        <p>With {joinNames(cast.map(companion => companion.name))}. One team, twenty attempts: ask yes-or-no questions and find the mystery together.
          Companions may make a final guess only after the team has gathered enough clues; you can guess on any turn of yours.</p>
      </div>
      <div className="game-table-tools" role="group" aria-label="Game controls">
        {active && <button onClick={() => setStatus("pause")} disabled={Boolean(pending)}><Icon name="pause" size={17}/>Pause</button>}
        {paused && <button onClick={() => setStatus("resume")} disabled={Boolean(pending)}><Icon name="play" size={17}/>Resume</button>}
        {unfinished && <>
          <button onClick={() => setDialog("restart")} disabled={Boolean(pending)}><Icon name="restart" size={17}/>Restart</button>
          {!position.result && <button onClick={() => setDialog("end")} disabled={Boolean(pending) || paused}><Icon name="close" size={17}/>End game</button>}
        </>}
        <button onClick={() => setDialog("sound")} aria-label="Sound settings"><Icon name="settings" size={17}/>Sound</button>
      </div>
    </header>

    {/* Ludo's table: the mystery and everything that moves the game on beside the conversation, which scrolls on its own. */}
    <GameTable boardTitle="20 Questions table" board={board} conversation={conversation}/>

    {dialog === "sound" && <GameSoundSettings audio={audio} onClose={() => setDialog(null)}/>}
    {dialog === "restart" && <Dialog title="Start over?" onClose={() => setDialog(null)} className="game-preview-dialog">
      <p>{position.result ? "A new game starts with the same companions." : "This game ends and a new one starts with the same companions."}
        {" "}What was asked and said here won’t be kept{position.host === 0 ? ", and you’ll choose a new secret" : ""}.</p>
      <div className="game-result-actions">
        <button className="button soft" onClick={() => setDialog(null)}>Keep playing</button>
        <button className="button primary game-primary" onClick={restart}>Start over</button>
      </div>
    </Dialog>}
    {dialog === "end" && <Dialog title="End the game?" onClose={() => setDialog(null)} className="game-preview-dialog">
      <p>The answer is revealed and you’ll see a short summary. What was asked and said here won’t be kept once the game ends.</p>
      <div className="game-result-actions">
        <button className="button soft" onClick={() => setDialog(null)}>Keep playing</button>
        <button className="button primary game-primary" onClick={end}>End game</button>
      </div>
    </Dialog>}
  </div>;
}
