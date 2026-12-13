import { useEffect, useRef, useState } from "react";
import { changeMatch, companionMove, playMove, restartMatch, sendTableChat } from "../../../api/client";
import { joinNames, tablePlayers } from "../../../lib/games/ludo";
import { letter, optionText, quizStatus, revealText, secondsLeft } from "../../../lib/games/quiz";
import { EVERYONE, likelyToAnswer, sharedHistory, typingPause } from "../../../lib/games/tableTalk";
import { conflictNotice, gameFailure, talkHistory } from "../../../lib/games/tictactoe";
import Dialog from "../../Dialog";
import { Icon, Portrait } from "../../Ui";
import { GameNotices } from "../GameDice";
import GameSoundSettings from "../GameSoundSettings";
import GameTable from "../GameTable";
import TableTalk from "../TableTalk";
import useGameAudio from "../useGameAudio";
import QuizResult from "./QuizResult";

const SOON = 250;          // the shortest wait before asking the server again
const LATE = 150;          // ask just after a companion is due, so their answer is in
const TICK = 250;
const CUES = [10, 5];      // seconds left that a screen reader hears
const KEYS = { a: "a", b: "b", c: "c", d: "d", 1: "a", 2: "b", 3: "c", 4: "d" };
const NOTICES = {
  question_closed: "Time ran out for that question.",
  already_answered: "Your answer was already locked in.",
  question_open: "Answer this question first.",
};

// The server's match is the only game state. The countdown runs from the time left the server
// last reported; when it says someone is due to lock in, or the time is up, the page asks it
// for news (companion-move) and shows whatever it says.
export default function QuizMatch({ accountId, initial, companions, profileName, onExit, onOpenMatch, onSetUp }) {
  const [match, setMatch] = useState(initial);
  const [received, setReceived] = useState(() => Date.now());   // when `match` arrived, for its countdown
  const [now, setNow] = useState(() => Date.now());
  const [pending, setPending] = useState(null);                  // { kind, option }
  const [notice, setNotice] = useState("");
  const [failure, setFailure] = useState(null);
  const [dialog, setDialog] = useState(null);
  const [cue, setCue] = useState("");
  const [talk, setTalk] = useState([]);
  const shared = initial.participants.length > 2;   // two or more companions, who all hear the table talk
  const [talkTo, setTalkTo] = useState(shared ? EVERYONE : initial.companion);
  const [chatting, setChatting] = useState(false);
  const [typing, setTyping] = useState(null);
  const audio = useGameAudio();
  const live = useRef(true);
  const latest = useRef(initial);
  const sending = useRef(false);
  const refreshing = useRef(false);
  const shownReaction = useRef(0);
  const heldAt = useRef(0);   // the match version when the server last said a question was open
  const revealed = useRef(initial.position.reveal ? initial.position.number : 0);
  const acted = useRef(false);
  const page = useRef(null);
  const heading = useRef(null);

  const { position } = match;
  const players = tablePlayers(match, companions, profileName);
  const cast = players.slice(1);
  const active = match.status === "active";
  const paused = match.status === "paused";
  const open = active && position.phase === "question";
  const over = match.status === "completed" || match.status === "abandoned";
  const deadlineAt = position.deadline_in_ms == null ? null : received + position.deadline_in_ms;
  const left = deadlineAt == null ? null : secondsLeft(deadlineAt, now);
  const canAnswer = open && !position.my_answer && !pending && left > 0;
  const canGoOn = active && (position.phase === "ready" || position.phase === "reveal") && !pending;
  const question = position.question;

  useEffect(() => {
    live.current = true;
    return () => { live.current = false; };
  }, []);

  // The countdown.
  useEffect(() => {
    if (!open) return undefined;
    const timer = setInterval(() => setNow(Date.now()), TICK);
    return () => clearInterval(timer);
  }, [open]);

  // Ask for news when the server said to: a companion locking in, or the question closing.
  useEffect(() => {
    if (!open || failure || position.refresh_in_ms == null) return undefined;
    const wait = Math.max(SOON, received + position.refresh_in_ms + LATE - Date.now());
    const timer = setTimeout(refresh, wait);
    return () => clearTimeout(timer);
  }, [match, received, open, failure]);

  // A screen reader hears the question opening, the last seconds and the reveal.
  useEffect(() => {
    if (open && CUES.includes(left) && !position.my_answer) setCue(`${left} seconds left`);
  }, [left, open]);

  useEffect(() => {
    if (open) {
      setCue(`Question ${position.number} of ${position.length}, ${question.category_name}.`);
      if (acted.current) heading.current?.focus({ preventScroll: true });
    }
    if (position.reveal && position.number > revealed.current) {
      revealed.current = position.number;
      setCue(revealText(position, players));
      audio.chime(position.reveal.answers[0].correct ? 660 : 220);
    }
  }, [position.phase, position.number]);

  // Answering disables the buttons that were used. Give the keyboard the next one.
  useEffect(() => {
    if (!acted.current || !canGoOn) return;
    if (document.activeElement === document.body || document.activeElement?.disabled) {
      page.current?.querySelector(".quiz-next")?.focus({ preventScroll: true });
    }
  }, [canGoOn]);

  // Letters or numbers answer from the keyboard, unless the user is typing somewhere.
  useEffect(() => {
    if (!canAnswer) return undefined;
    function pressed(event) {
      if (event.altKey || event.ctrlKey || event.metaKey || event.target.closest?.("input, textarea, select")) return;
      const id = KEYS[event.key?.toLowerCase()];
      if (id && question.options.some(option => option.id === id)) {
        event.preventDefault();
        answer(id);
      }
    }
    window.addEventListener("keydown", pressed);
    return () => window.removeEventListener("keydown", pressed);
  }, [canAnswer, match]);

  // Show each new reaction once.
  const { reaction } = match;
  useEffect(() => {
    if (!reaction || reaction.version <= shownReaction.current) return;
    shownReaction.current = reaction.version;
    // Nobody at a full table jokes about the game once the user has been given crisis support.
    if (shared && talk.some(entry => entry.crisis)) return;
    setTalk(entries => [...entries, { id: `reaction-${match.id}-${reaction.version}`, from: "companion",
      companion: reaction.companion ?? match.companion, text: reaction.text, reaction: true }]);
    if (reaction.language === "english") audio.speak(reaction.text);
  }, [reaction?.version, match.id]);

  // Messages written during a question wait for it to close, so nobody can hint at the answer.
  // One the server held back waits for a newer match than the one it was sent from.
  useEffect(() => {
    if (open || chatting || match.version <= heldAt.current) return;
    const waiting = talk.find(entry => entry.status === "waiting");
    if (waiting) say(waiting.text, waiting);
  }, [open, chatting, talk, match.version]);

  // The result goes above the table, which may be off the top of the screen by then.
  const wasOver = useRef(over);
  useEffect(() => {
    if (over && !wasOver.current) page.current.querySelector(".quiz-result")?.scrollIntoView({ block: "nearest" });
    wasOver.current = over;
  }, [over]);

  function adopt(next) {
    const previous = latest.current;
    if (next.id === previous.id && next.version < previous.version) return;   // overtaken by a newer answer
    latest.current = next;
    setMatch(next);
    setReceived(Date.now());
    setNow(Date.now());
  }

  function fail(error, retry) {
    if (error.match) {
      adopt(error.match);
      setNotice(NOTICES[error.code] ?? conflictNotice(error));
    } else {
      setFailure({ text: gameFailure(error), retry });
    }
  }

  // One action at a time, however fast the clicks come.
  async function run(kind, request, done = adopt, option = null) {
    if (sending.current) return;
    sending.current = true;
    setPending({ kind, option });
    setFailure(null);
    setNotice("");
    try {
      const next = await request();
      if (live.current) done(next);
    } catch (error) {
      if (live.current) fail(error, () => run(kind, request, done, option));
    } finally {
      sending.current = false;
      if (live.current) setPending(null);
    }
  }

  // News from the server runs beside the user's own actions, so it never holds up an answer.
  async function refresh() {
    if (refreshing.current) return;
    refreshing.current = true;
    const { id, version } = latest.current;
    try {
      const next = await companionMove(accountId, id, version);
      if (live.current) adopt(next);
    } catch (error) {
      if (live.current) fail(error, refresh);
    } finally {
      refreshing.current = false;
    }
  }

  function act(kind, action, option) {
    acted.current = true;
    // A retry resends the same action_id, so the server applies it only once.
    const body = { action, version: match.version, action_id: crypto.randomUUID() };
    run(kind, () => playMove(accountId, match.id, body), adopt, option);
  }

  function answer(option) {
    if (canAnswer) act("answer", { type: "answer", option }, option);
  }

  function goOn() {
    if (canGoOn) act("next", { type: "next" });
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

  function setUp(focus) {
    onSetUp?.({ keys: cast.map(companion => companion.key), quiz: { category: position.category, length: position.length }, focus });
  }

  async function say(text, retryOf) {
    if (chatting) return;
    const entry = retryOf ?? { id: crypto.randomUUID(), from: "you", companion: talkTo, text, turnId: crypto.randomUUID() };
    const current = latest.current;
    if (current.status === "active" && current.position.phase === "question") {
      setTalk(entries => retryOf
        ? entries.map(item => item.id === entry.id ? { ...item, status: "waiting", error: null } : item)
        : [...entries, { ...entry, status: "waiting" }]);
      return;
    }
    const earlier = talk.filter(item => item.id !== entry.id && item.status !== "waiting");
    const everyone = entry.companion === EVERYONE;
    setTalk(entries => retryOf
      ? entries.map(item => item.id === entry.id ? { ...item, status: "sending", error: null } : item)
      : [...entries, { ...entry, status: "sending" }]);
    setChatting(true);
    setTyping(likelyToAnswer(entry.companion, entry.text, cast));
    try {
      const reply = await sendTableChat(accountId, match.id, { message: entry.text, turn_id: entry.turnId,
        ...(everyone ? { everyone } : { companion: entry.companion }),
        history: shared ? sharedHistory(earlier) : talkHistory(earlier) });
      if (!live.current) return;
      const [first, ...others] = shared ? reply.replies : [{ companion: entry.companion, text: reply.reply, crisis: reply.crisis }];
      const says = said => ({ id: crypto.randomUUID(), from: "companion", ...said });
      setTalk(entries => [...entries.map(item => item.id === entry.id
        ? { ...item, status: undefined, companion: shared ? reply.to : item.companion } : item),
      ...(reply.ai_notice ? [{ id: crypto.randomUUID(), from: "notice", text: reply.ai_notice }] : []), says(first)]);
      setMatch(current => ({ ...current, chat: { ...current.chat, remaining: reply.remaining } }));
      for (const said of others) {
        setTyping(cast.find(companion => companion.key === said.companion).name);
        await new Promise(resolve => setTimeout(resolve, typingPause(said.text)));
        if (!live.current) return;
        setTalk(entries => [...entries, says(said)]);
      }
    } catch (error) {
      if (!live.current) return;
      // Another tab opened a question meanwhile: wait for that one too, and fetch it.
      const waits = error.code === "question_open";
      setTalk(entries => entries.map(item => item.id === entry.id
        ? { ...item, status: waits ? "waiting" : "failed", error: waits ? null : gameFailure(error) } : item));
      if (waits) {
        heldAt.current = latest.current.version;
        refresh();
      }
    } finally {
      if (live.current) setChatting(false);
    }
  }

  const status = quizStatus(match, players);
  const confidant = cast.find(companion => companion.key === talkTo) ?? { name: EVERYONE };
  const unfinished = active || paused;
  const fraction = deadlineAt == null || !question ? 0 : Math.min(1, Math.max(0, (deadlineAt - now) / (question.seconds * 1000)));

  return <div ref={page} className="quiz-page ludo-page" data-status={match.status}>
    <header className="ludo-preview-heading">
      <div>
        <button className="game-back text-button" onClick={onExit}><Icon name="back" size={17}/>Back to games</button>
        <div className="ludo-preview-title"><h1>Quiz Battle</h1><span className="game-tag">{position.category_name}</span></div>
        <p>With {joinNames(cast.map(companion => companion.name))}. Everyone answers the same question at once, and every answer is saved.</p>
      </div>
      <div className="game-table-tools" role="group" aria-label="Match controls">
        {active && <button onClick={() => setStatus("pause")} disabled={Boolean(pending) || open}
          title={open ? "You can pause between questions" : undefined}><Icon name="pause" size={17}/>Pause</button>}
        {paused && <button onClick={() => setStatus("resume")} disabled={Boolean(pending)}><Icon name="play" size={17}/>Resume</button>}
        {unfinished && <>
          <button onClick={() => setDialog("restart")} disabled={Boolean(pending)}><Icon name="restart" size={17}/>Restart</button>
          <button onClick={() => setDialog("abandon")} disabled={Boolean(pending)}><Icon name="close" size={17}/>End match</button>
        </>}
        <button onClick={() => setDialog("sound")} aria-label="Sound and voice settings"><Icon name="settings" size={17}/>Sound</button>
      </div>
    </header>
    <GameTable boardTitle="Quiz table" board={<>
      <Scoreboard players={players} position={position} open={open} over={over}/>
      <p className="sr-only" role="status">{cue}</p>
      {over
        ? <QuizResult match={match} players={players} busy={Boolean(pending)} onRematch={restart} onExit={onExit}
          onChangeCategory={() => setUp("category")} onChangeCompanions={() => setUp("companions")}/>
        : <section className="quiz-stage" data-paused={paused || undefined} aria-labelledby="quiz-question">
          {position.phase === "ready"
            ? <div className="quiz-intro">
              <h2 id="quiz-question" ref={heading} tabIndex={-1}>{position.length} questions from {position.category_name}</h2>
              <p>Everyone answers at the same time, with 30 seconds for each question and a little longer for long ones. A right answer scores 100 points.</p>
            </div>
            : <>
              <div className="quiz-card-meta">
                <span className="game-tag">{question.category_name}</span>
                <span>Question {position.number} of {position.length}</span>
              </div>
              <h2 id="quiz-question" ref={heading} tabIndex={-1} className="quiz-question">{question.text}</h2>
              {open && <Countdown left={left} fraction={fraction}/>}
              <Options question={question} position={position} players={players} canAnswer={canAnswer}
                choosing={pending?.kind === "answer" ? pending.option : null} onAnswer={answer}/>
            </>}
          <div className="quiz-status">
            <p className="game-dice-status"><i/>{status.title}</p>
            {status.detail && <p>{status.detail}</p>}
          </div>
          {active && position.phase !== "question" && <button className="button primary game-primary quiz-next" onClick={goOn} disabled={!canGoOn}>
            {pending?.kind === "next" ? "Opening…" : position.phase === "ready" ? "Start the quiz" : "Next question"} <Icon name="arrow" size={16}/>
          </button>}
          {paused && <div className="ttt-paused">
            <p>Paused</p>
            <button className="button primary game-primary" onClick={() => setStatus("resume")} disabled={Boolean(pending)}><Icon name="play" size={16}/>Resume</button>
          </div>}
        </section>}
      <GameNotices notice={notice} failure={failure} busy={Boolean(pending)}/>
    </>} conversation={<TableTalk tall name={confidant.name} image={confidant.image} cast={cast} onSpeakTo={setTalkTo} entries={talk}
      chat={match.chat} sending={chatting} typing={typing} onSend={text => say(text)} onRetry={entry => say(entry.text, entry)}
      hint={open ? "While a question is open, messages wait until it closes." : null}/>}/>
    {dialog === "sound" && <GameSoundSettings audio={audio} onClose={() => setDialog(null)}/>}
    {dialog === "restart" && <Dialog title="Start over?" onClose={() => setDialog(null)} className="game-preview-dialog">
      <p>This quiz will end without a result, and a new one starts with the same companions, category and length.</p>
      <div className="game-result-actions">
        <button className="button soft" onClick={() => setDialog(null)}>Keep playing</button>
        <button className="button primary game-primary" onClick={restart}>Start over</button>
      </div>
    </Dialog>}
    {dialog === "abandon" && <Dialog title="End this quiz?" onClose={() => setDialog(null)} className="game-preview-dialog">
      <p>It won’t count as a win or a loss.</p>
      <div className="game-result-actions">
        <button className="button soft" onClick={() => setDialog(null)}>Keep playing</button>
        <button className="button primary game-primary" onClick={() => setStatus("abandon")}>End match</button>
      </div>
    </Dialog>}
  </div>;
}

function Scoreboard({ players, position, open, over }) {
  return <ol className="quiz-scores" aria-label="Scores">
    {players.map(player => {
      const seat = position.seats[player.seat];
      const given = position.reveal?.answers[player.seat];
      const locked = position.locked?.[player.seat];
      const state = open ? (locked ? "Locked in" : player.seat ? "Thinking…" : "")
        : given && !over ? (given.correct ? "+100" : given.option ? "Wrong" : "No answer") : "";
      return <li key={player.seat} className={`quiz-seat quiz-${player.colour}`} data-locked={(open && locked) || undefined}
        data-correct={given && !open && !over ? String(given.correct) : undefined}>
        {player.image ? <Portrait image={player.image}/> : <span className="table-seat-avatar"><Icon name="user" size={19}/></span>}
        <div className="quiz-seat-name">
          <strong>{player.name}{player.seat === 0 && <span className="sr-only"> (you)</span>}</strong>
          {state && <small>{state}</small>}
        </div>
        <span className="quiz-points" aria-label={`${seat.points} points`}>{seat.points}</span>
      </li>;
    })}
  </ol>;
}

function Countdown({ left, fraction }) {
  return <div className="quiz-timer" data-low={left <= 5 || undefined}>
    <span className="quiz-timer-track" aria-hidden="true"><i style={{ "--quiz-left": fraction }}/></span>
    <span className="quiz-timer-text" role="timer" aria-label={`${left} seconds left`}>{left} s</span>
  </div>;
}

function Options({ question, position, players, canAnswer, choosing, onAnswer }) {
  const { reveal, my_answer: mine } = position;
  return <><ul className="quiz-options" aria-label="Answers" data-count={question.options.length}>
    {question.options.map(option => {
      const picked = (mine ?? choosing) === option.id;
      const label = `${letter(option.id)}: ${option.text}`;
      if (!reveal) {
        return <li key={option.id}><button type="button" className="quiz-option" aria-pressed={picked} disabled={!canAnswer}
          onClick={() => onAnswer(option.id)} aria-label={label}>
          <span className="quiz-letter" aria-hidden="true">{letter(option.id)}</span><span>{option.text}</span>
          {picked && <small>{choosing && !mine ? "Locking in…" : "Your answer"}</small>}
        </button></li>;
      }
      const right = reveal.answer === option.id;
      const chose = reveal.answers.filter(item => item.option === option.id).map(item => players[item.seat]);
      return <li key={option.id} className="quiz-option" data-right={right || undefined} data-mine={mine === option.id || undefined}>
        <span className="quiz-letter" aria-hidden="true">{right ? <Icon name="check" size={14}/> : letter(option.id)}</span>
        <span>{option.text}<span className="sr-only">{right ? ", the right answer" : ""}{chose.length ? `, chosen by ${joinNames(chose.map(player => player.seat ? player.name : "you"))}` : ""}</span></span>
        {chose.length > 0 && <span className="quiz-chose" aria-hidden="true">{chose.map(player => player.image
          ? <Portrait key={player.seat} image={player.image}/> : <span key={player.seat} className="table-seat-avatar"><Icon name="user" size={12}/></span>)}</span>}
      </li>;
    })}
  </ul>
  {reveal && !reveal.answers[0].option && <p className="quiz-missed">Time ran out before you answered. The answer was {letter(reveal.answer)}: {optionText(question, reveal.answer)}.</p>}
  </>;
}
