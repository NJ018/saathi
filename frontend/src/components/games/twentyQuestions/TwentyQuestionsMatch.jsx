import { useEffect, useRef, useState } from "react";
import { changeMatch, playMove, restartMatch, speakMatch } from "../../../api/client";
import { tablePlayers } from "../../../lib/games/ludo";
import { conflictNotice } from "../../../lib/games/tictactoe";
import { ANSWERS, COMPANION, GUESS_CHARS, QUESTION_CHARS, SECRET_ALIASES, SECRET_CHARS, SURPRISE, TWENTY_QUESTIONS, YOU, categoryName,
  cluesAbout, due, isLegacy, keepWritten, line, lineDelay, mergeEvents, nameOf, paced, seatNote, secretPlaceholder, shownSoFar, talkFailure, thinking,
  turnStatus } from "../../../lib/games/twentyQuestions";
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
const PLAYING = new Set(["acting", "answering", "judging"]);
const newest = events => events.at(-1)?.seq ?? 0;
const splitNames = text => text.split(",").map(name => name.trim()).filter(Boolean);

// The server's match is the whole game: both secrets, both counters, whose turn it is and what may happen
// next. The page sends the user's moves; whenever the companion owes the game something (`position.owed`)
// it asks for it (POST /speak), one request at a time. The companion's secret never reaches the page until
// the game is over.
// The companion's words go up one at a time after a "typing" pause (`CLUE_PACE`); what it asked or answered
// is shown, and the user's buttons appear, only once its line is up. The server already has it.
// A finished game is ended as soon as its last lines are in, and the page keeps what was said until the user
// leaves, since ending erases it on the server.
export default function TwentyQuestionsMatch({ accountId, initial, companions, profileName, onExit, onOpenMatch, onSetUp }) {
  const [match, setMatch] = useState(initial);
  const [events, setEvents] = useState(initial.position.events);
  const [pending, setPending] = useState(null);       // the user's move being sent
  const [speaking, setSpeaking] = useState(false);    // the companion's request on its way
  const [notice, setNotice] = useState("");
  const [failure, setFailure] = useState(null);
  const [dialog, setDialog] = useState(null);
  const [draft, setDraft] = useState("");
  const [clue, setClue] = useState("");
  const [clueError, setClueError] = useState("");
  const [secret, setSecret] = useState({ text: "", aliases: "" });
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
  // The user's own secret, kept on this page after the server erases it at the end.
  const mine = useRef(initial.position.secret?.answer ?? initial.position.result?.answers?.[YOU] ?? null);
  const [upTo, setUpTo] = useState(() => newest(initial.position.events));   // lines on screen, by seq
  const lineAt = useRef(Date.now());   // when the last line went up, or play resumed

  const { position } = match;
  const legacy = isLegacy(position);
  const players = tablePlayers(match, companions, profileName);
  const companion = players[COMPANION];
  const name = companion?.name ?? "Your companion";
  const turn = position.turn;
  const phase = turn?.phase;
  const active = match.status === "active";
  const paused = match.status === "paused";
  const moves = active ? position.moves : [];
  const busy = Boolean(pending) || speaking;
  const lines = events.filter(event => event.seq <= upTo).map(event => line(event, players));
  const waiting = events.filter(event => event.seq > upTo);
  const upcoming = waiting[0];
  const caughtUp = !upcoming;
  // The companion, shown as typing until its line goes up. Nothing plays while paused.
  const typist = upcoming && paced(upcoming) && !paused ? upcoming.speaker : null;
  const typing = typist != null ? `${nameOf(players, typist)} is typing…` : speaking ? thinking(match, players) : "";
  // The counters and clues wait for the lines that announce them.
  const { used, log: shown } = legacy ? { used: [0, 0], log: [] } : shownSoFar(position, waiting);
  const result = !legacy && position.result && !waiting.some(event => event.type === "reveal") ? position.result : null;
  const answers = result ? [result.answers[YOU] ?? mine.current, result.answers[COMPANION]] : null;

  useEffect(() => {
    live.current = true;
    return () => { live.current = false; };
  }, []);

  // Ask for what the companion owes whenever there is something and nothing else is on its way.
  useEffect(() => {
    if (due(match) && !failure && !writing.current && !sending.current) speakNext();
  }, [match, failure, pending]);

  // A finished game is ended once its last lines are in and on screen, so it counts as played.
  useEffect(() => {
    if (legacy || !active || !position.result || position.owed || upcoming || pending || speaking || failure || ending.current) return;
    ending.current = true;
    act({ type: "end" }).then(done => { if (!done) ending.current = false; });
  }, [match, upcoming?.seq, pending, speaking, failure]);

  // New lines scroll into view, unless the user has scrolled up to read.
  useEffect(() => {
    if (log.current && atEnd.current) log.current.scrollTop = log.current.scrollHeight;
  }, [lines.length, typing]);

  // After a pause, the next line gets its whole wait again.
  useEffect(() => { if (!paused) lineAt.current = Date.now(); }, [paused]);

  // One line at a time, in order: the companion's words wait until long enough after the line before them,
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

  useEffect(() => { if (result) audio.chime(result.outcome === "win" ? 760 : 520); }, [Boolean(result)]);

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
    if (next.id === previous.id) next = { ...next, position: keepWritten(next.position, previous.position) };
    latest.current = next;
    mine.current = next.position.secret?.answer ?? next.position.result?.answers?.[YOU] ?? mine.current;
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
        setNotice(NOTICES[error.code] || (error.status === 409 && error.code?.startsWith("invalid_") ? error.message
          : error.code === "old_rules" ? error.message : conflictNotice(error)));
      } else {
        setFailure({ text: talkFailure(error), retry: () => run(kind, request, done) });
      }
      return false;
    } finally {
      sending.current = false;
      if (live.current) setPending(null);
    }
  }

  // The companion's line may land while a move is on its way; the move still means the same, so a stale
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
    if (current.status !== "active" || !current.position.result || isLegacy(current.position)) return current;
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
    if (!text) return setSecretError("Write your secret word, or let the game pick one for you.");
    if (aliases.length > SECRET_ALIASES) return setSecretError(`Add at most ${SECRET_ALIASES} other names.`);
    if ([text, ...aliases].some(item => item.length > SECRET_CHARS)) return setSecretError("Keep each name short: a few words at most.");
    setSecretError("");
    if (await act({ type: "secret", text, aliases })) setSecret({ text: "", aliases: "" });
    return undefined;
  }

  function pickForMe() {
    setSecretError("");
    act({ type: "secret", from_bank: true });
  }

  async function say(event) {
    event.preventDefault();
    const text = draft.trim();
    if (!text || busy) return;
    if (await act({ type: "say", text, to: companion.key })) setDraft("");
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
    const options = { category: position.setup?.category ?? SURPRISE };
    run("leave", settled, () => onSetUp?.({ game: TWENTY_QUESTIONS, keys: [companion.key], twentyQuestions: options, focus }));
  }

  function exit() {
    if (!active || !position.result || legacy) return onExit();
    return run("leave", settled, () => onExit());
  }

  // While a line waits to go up, the headline says whose it is rather than what it says, and never the result.
  const status = paused || caughtUp ? turnStatus(match, players)
    : { title: upcoming.speaker === YOU ? "One moment…" : upcoming.type === "answer" ? `${name} is answering`
      : upcoming.type === "question" || upcoming.type === "guess" ? `${name}’s turn` : "One moment…", detail: "" };
  const unfinished = active || paused;
  const ready = caughtUp && !result;
  const myTurn = ready && moves.includes("question");
  const answering = ready && moves.includes("host_answer") && turn?.question;
  const judging = ready && moves.includes("judge") && turn?.guess;
  const choosing = active && moves.includes("secret");
  const asked = ready && !answering && turn?.question?.by === YOU;
  const theme = categoryName(position.category);
  const surprise = position.setup?.category === SURPRISE;
  const max = position.max_attempts;

  const cards = <ul className="tq-players" aria-label="Players">
    {players.slice(0, 2).map(player => {
      const seat = player.seat;
      const lit = typist != null ? typist === seat : speaking && position.owed?.seat === seat;
      const note = seatNote(position, seat, players);
      const current = !result && unfinished && PLAYING.has(phase) && turn.seat === seat;
      return <li key={seat} className="tq-player" data-speaking={lit || undefined} aria-current={current ? "true" : undefined}>
        {player.image ? <Portrait image={player.image}/> : <span className="table-seat-avatar"><Icon name="user" size={19}/></span>}
        <div className="tq-player-body">
          <p className="tq-player-name"><strong>{player.name}{seat === YOU && <span className="sr-only"> (you)</span>}</strong>
            {note && <small>{note}</small>}</p>
          <p className="tq-player-count"><span>{used[seat]} / {max} used</span><span>{max - used[seat]} left</span></p>
          <div className="tq-meter" role="progressbar" aria-label={`${seat === YOU ? "Your" : `${player.name}’s`} attempts`}
            aria-valuemin={0} aria-valuemax={max} aria-valuenow={used[seat]} aria-valuetext={`${used[seat]} of ${max} attempts used`}>
            <i style={{ "--tq-used": `${(100 * used[seat]) / max}%` }}/>
          </div>
        </div>
      </li>;
    })}
  </ul>;

  const secretCard = (holder, title, body) => {
    const clues = cluesAbout(shown, holder, players);
    const id = `tq-clues-${holder}`;
    return <section className="tq-secret-card" data-holder={holder === YOU ? "you" : "companion"} aria-labelledby={`${id}-title`}>
      <div className="tq-mystery">
        <span className="tq-mystery-icon" aria-hidden="true"><Icon name="lock" size={18}/></span>
        <div><h3 id={`${id}-title`}>{title}</h3>{body}</div>
      </div>
      {clues.length > 0 && <ol className="tq-clues" aria-label={`Clues about ${holder === YOU ? "your secret" : `${name}’s secret`}`}>
        {clues.map(item => <li key={item.n} value={item.n}><span className="tq-clue-text">{item.text}</span>
          <span className="tq-clue-answer" data-answer={item.mark}>{item.answer}</span></li>)}
      </ol>}
    </section>;
  };

  const yours = answers?.[YOU] ?? position.secret?.answer ?? mine.current;
  // Both secrets are locked once play starts; a game ended before then has none to show.
  const secrets = !legacy && (PLAYING.has(phase) || Boolean(yours || answers?.[COMPANION])) && <div className="tq-secrets">
    {secretCard(YOU, "Your secret", yours
      ? <p>{reveal || result ? <strong className="tq-secret-text">{yours}</strong> : <strong className="tq-secret-text" aria-label="Hidden">• • • • •</strong>}
        {!result && <button type="button" className="text-button" onClick={() => setReveal(!reveal)} aria-pressed={reveal}>{reveal ? "Hide" : "Show"}</button>}</p>
      : <p><small>Not kept once the game ends.</small></p>)}
    {secretCard(COMPANION, `${name}’s secret`, answers?.[COMPANION]
      ? <p><strong className="tq-secret-text">{answers[COMPANION]}</strong></p>
      : <p><small>{result ? "No secret was drawn." : "Hidden until the game ends."}</small></p>)}
  </div>;

  const board = <>
    {!legacy && cards}
    {!legacy && theme && <p className="tq-category"><span>Category</span><strong>{theme}</strong>
      {surprise && <small>Picked by Surprise Me</small>}</p>}
    <section className="tod-stage tq-stage" data-paused={paused || undefined} aria-labelledby={result ? "tq-result-title" : "tq-status"}>
      {!result && <div className="tod-status">
        <h2 id="tq-status">{status.title}</h2>
        {status.detail && <p role="status">{status.detail}</p>}
      </div>}

      {result && <TwentyQuestionsResult result={result} answers={answers} position={position} players={players} match={match}
        busy={Boolean(pending)} onRematch={restart} onChangeCompanion={() => setUpAgain("companions")} onExit={exit}/>}

      {legacy && <div className="tq-legacy">
        <p>This game was saved under the old 20 Questions rules, where one player kept a secret and everyone else guessed
          it together. It can’t be continued under today’s rules{moves.includes("end") ? ", so end it and start a new one" : ""}.</p>
        <p className="tq-hint">{position.attempts} of {position.max_attempts} attempts were used.
          {position.result ? ` ${position.result.outcome === "solved" ? "It was solved." : position.result.outcome === "unsolved" ? "It wasn’t solved." : "It was ended early."}` : ""}</p>
        <div className="tod-actions">
          {moves.includes("end") && <button className="button primary game-primary" onClick={() => act({ type: "end" })} disabled={Boolean(pending)}>
            {pending === "end" ? "Ending…" : "End this game"}</button>}
          {companion && <button className="button soft" onClick={() => setUpAgain("companions")} disabled={Boolean(pending)}>Start a new game</button>}
        </div>
      </div>}

      {!legacy && !result && <>
        {answering && <div className="tq-current">
          <p className="tq-current-label">{name} asks about your secret</p>
          <h3 className="tq-question" id="tq-question">{turn.question.text}</h3>
          <div className="tq-answers" role="group" aria-labelledby="tq-question">
            {ANSWERS.map(option => <button key={option.key} type="button" className="button soft tq-answer" data-answer={option.key}
              disabled={Boolean(pending)} onClick={() => act({ type: "host_answer", answer: option.key })}>{option.name}</button>)}
          </div>
        </div>}

        {judging && <div className="tq-current">
          <p className="tq-current-label">{name}’s guess at your secret</p>
          <h3 className="tq-question" id="tq-guess">{turn.guess.text}</h3>
          <div className="tq-answers" role="group" aria-labelledby="tq-guess">
            <button type="button" className="button primary game-primary" disabled={Boolean(pending)} onClick={() => act({ type: "judge", correct: true })}>
              Yes, that’s it</button>
            <button type="button" className="button soft" disabled={Boolean(pending)} onClick={() => act({ type: "judge", correct: false })}>
              No, it isn’t</button>
          </div>
        </div>}

        {asked && <div className="tq-current">
          <p className="tq-current-label">You asked about {name}’s secret</p>
          <h3 className="tq-question">{turn.question.text}</h3>
        </div>}

        {myTurn && <form className="tq-ask" onSubmit={ask} noValidate>
          <label htmlFor="tq-ask">Ask about {name}’s secret, or type your guess</label>
          <input id="tq-ask" value={clue} maxLength={QUESTION_CHARS} autoComplete="off" disabled={Boolean(pending)}
            placeholder="Is it something you’d find at home?" onChange={event => { setClue(event.target.value); setClueError(""); }}/>
          {clueError && <p className="game-picker-error" role="alert">{clueError}</p>}
          <div className="tod-actions">
            <button className="button primary game-primary" type="submit" disabled={Boolean(pending)}>
              {pending === "question" ? "Asking…" : "Ask question"}</button>
            <button className="button soft" type="button" onClick={guess} disabled={Boolean(pending)}>
              {pending === "guess" ? "Guessing…" : "Make a guess"}</button>
          </div>
          <p className="tq-hint">A question or a wrong guess uses one of your attempts, and then it’s {name}’s turn. A right guess wins at once.
            Answering {name} never costs you anything.</p>
        </form>}
      </>}

      {choosing && <form className="tod-composer tq-secret" onSubmit={lockSecret} noValidate>
        <fieldset disabled={Boolean(pending)}>
          <legend>Your secret word</legend>
          <p className="tq-hint">Category: <strong>{theme}</strong>. Only you and the game will know it. {name} never sees it, and it
            isn’t kept once the game ends.</p>
          <label htmlFor="tq-secret">Write your secret word</label>
          <input id="tq-secret" value={secret.text} maxLength={SECRET_CHARS} autoComplete="off" spellCheck={false}
            placeholder={secretPlaceholder(position.category)} onChange={event => setSecret({ ...secret, text: event.target.value })}/>
          <label htmlFor="tq-aliases">Other names it goes by <span className="tq-optional">(optional, separated by commas)</span></label>
          <input id="tq-aliases" value={secret.aliases} autoComplete="off" spellCheck={false} placeholder="Nicknames or short forms"
            onChange={event => setSecret({ ...secret, aliases: event.target.value })}/>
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
          {pending === "skip" ? "Skipping…" : phase === "answering" ? "Ask something else" : "Skip their turn"}</button>}
      </div>}
      <GameNotices notice={notice} failure={failure} busy={busy}/>
    </section>
    {secrets}
  </>;

  const conversation = <section className="game-conversation ttt-talk game-conversation-tall tq-talk" aria-labelledby="tq-talk-title">
    <div className="game-panel-heading"><h2 id="tq-talk-title">Table talk</h2></div>
    <div ref={log} className="game-conversation-log tq-log" role="log" aria-label="The game so far" tabIndex={0}
      onScroll={({ currentTarget: { scrollHeight, scrollTop, clientHeight } }) => { atEnd.current = scrollHeight - scrollTop - clientHeight < 40; }}>
      {position.earlier && <p className="tod-earlier">Earlier turns are shortened here, and you both still remember them.</p>}
      {!lines.length && <p className="ttt-talk-empty">{!unfinished || legacy ? "What was asked and said isn’t kept once a game ends."
        : "Questions, answers and everything said at the table show here."}</p>}
      {lines.map(item => <div key={item.id}
        className={`game-table-message tod-message${item.you ? " game-table-message-you" : ""}${item.crisis ? " ttt-talk-crisis" : ""}`}
        data-challenge={item.prompt ? true : undefined}>
        {item.you ? <span className="table-message-avatar"><Icon name="user" size={15}/></span> : <Portrait image={players[item.speaker]?.image}/>}
        <div>
          <strong>{item.name}{item.tag && <span className="tod-tag">{item.tag}</span>}{item.about && <span className="tq-about">{item.about}</span>}</strong>
          {item.text && <p>{item.text}</p>}
          {item.prompt && item.prompt !== item.text && <p className="tod-prompt">{item.prompt}</p>}
        </div>
      </div>)}
      {typing && <p className="ttt-talk-typing" role="status">{typing}</p>}
    </div>
    {moves.includes("say") && <form className="ttt-talk-form wyr-say" onSubmit={say}>
      <label className="sr-only" htmlFor="tq-say">Chat with {name}</label>
      <textarea id="tq-say" rows={1} value={draft} maxLength={MESSAGE_CHARS} disabled={busy}
        placeholder={`Chat with ${name} (it isn’t a question in the game)`} onChange={event => setDraft(event.target.value)}/>
      <button className="button primary game-primary" type="submit" disabled={busy || !draft.trim()}>{pending === "say" ? "Sending…" : "Send"}</button>
    </form>}
  </section>;

  return <div className="tq-page tod-page ludo-page" data-status={match.status}>
    <header className="ludo-preview-heading">
      <div>
        <button className="game-back text-button" onClick={exit}><Icon name="back" size={17}/>Back to games</button>
        <div className="ludo-preview-title"><h1>20 Questions</h1>
          {theme && <span className="game-tag">{theme}</span>}</div>
        <p>You and {name} each lock a secret word from the same category, then take turns asking yes-or-no questions about the
          other’s. Each of you has twenty attempts, and the first to guess the other’s secret wins.</p>
      </div>
      <div className="game-table-tools" role="group" aria-label="Game controls">
        {active && !legacy && <button onClick={() => setStatus("pause")} disabled={Boolean(pending)}><Icon name="pause" size={17}/>Pause</button>}
        {paused && <button onClick={() => setStatus("resume")} disabled={Boolean(pending)}><Icon name="play" size={17}/>Resume</button>}
        {unfinished && !legacy && <>
          <button onClick={() => setDialog("restart")} disabled={Boolean(pending)}><Icon name="restart" size={17}/>Restart</button>
          {!position.result && <button onClick={() => setDialog("end")} disabled={Boolean(pending)}><Icon name="close" size={17}/>End game</button>}
        </>}
        <button onClick={() => setDialog("sound")} aria-label="Sound settings"><Icon name="settings" size={17}/>Sound</button>
      </div>
    </header>

    {/* Ludo's table: the players, the category, the turn and both secrets beside the conversation, which scrolls on its own. */}
    <GameTable boardTitle="20 Questions table" board={board} conversation={conversation}/>

    {dialog === "sound" && <GameSoundSettings audio={audio} onClose={() => setDialog(null)}/>}
    {dialog === "restart" && <Dialog title="Start over?" onClose={() => setDialog(null)} className="game-preview-dialog">
      <p>{position.result ? `A new game starts with ${name}.` : `This game ends without a result and a new one starts with ${name}.`}
        {" "}You’ll both get new secrets, and what was asked and said here won’t be kept.</p>
      <div className="game-result-actions">
        <button className="button soft" onClick={() => setDialog(null)}>Keep playing</button>
        <button className="button primary game-primary" onClick={restart}>Start over</button>
      </div>
    </Dialog>}
    {dialog === "end" && <Dialog title="End the game?" onClose={() => setDialog(null)} className="game-preview-dialog">
      <p>The game stops here without a winner, and {name}’s secret is revealed. It counts as ended early, and what was asked and
        said here won’t be kept.</p>
      <div className="game-result-actions">
        <button className="button soft" onClick={() => setDialog(null)}>Keep playing</button>
        <button className="button primary game-primary" onClick={() => setStatus("abandon")}>End game</button>
      </div>
    </Dialog>}
  </div>;
}
