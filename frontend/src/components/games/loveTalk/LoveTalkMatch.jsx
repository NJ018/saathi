import { useEffect, useRef, useState } from "react";
import { changeMatch, playMove, restartMatch, speakMatch } from "../../../api/client";
import { tablePlayers } from "../../../lib/games/ludo";
import { LETTERS, LOVE_TALK, due, line, lineDelay, modeOf, paced, partnerVote, roundStatus, talkFailure }
  from "../../../lib/games/loveTalk";
import { conflictNotice } from "../../../lib/games/tictactoe";
import Dialog from "../../Dialog";
import { Icon, Portrait } from "../../Ui";
import { GameNotices } from "../GameDice";
import GameSoundSettings from "../GameSoundSettings";
import GameTable from "../GameTable";
import useGameAudio from "../useGameAudio";
import LoveTalkResult from "./LoveTalkResult";

const MESSAGE_CHARS = 1000;
const NOTICES = {
  not_now: "That isn’t possible right now. Here’s where the game is.",
  turn_budget_spent: "That’s all the replies this scenario can have. Move on when you’re ready.",
  scenarios_exhausted: "You’ve seen every scenario in this mode. Try another mode, or end here.",
};
const newest = events => events.at(-1)?.seq ?? 0;

// A Love Talk match for the user and their partner, on Ludo's table like Would You Rather: the scenario and
// everything that moves the game on to the left, the conversation to the right. The server's match is the whole
// game. The page sends the user's moves and, while the partner owes a choice or a line, asks for it (POST
// /speak). The partner's choice stays hidden until both have chosen; its explanation then waits a few seconds
// after the line before it (`CHOICE_PACE`), and the card shows the partner's answer only once it's up. The
// server already has it, so moving the game on shows it at once. Nothing moves on by itself: Next is the user's.
export default function LoveTalkMatch({ accountId, initial, companions, profileName, onExit, onOpenMatch, onSetUp }) {
  const [match, setMatch] = useState(initial);
  const [pending, setPending] = useState(null);       // the user's move being sent
  const [speaking, setSpeaking] = useState(false);    // the partner choosing, or writing a line
  const [notice, setNotice] = useState("");
  const [failure, setFailure] = useState(null);
  const [dialog, setDialog] = useState(null);
  const [draft, setDraft] = useState("");
  const audio = useGameAudio();
  const live = useRef(true);
  const latest = useRef(initial);
  const sending = useRef(false);
  const writing = useRef(false);
  const log = useRef(null);
  const atEnd = useRef(true);
  const heard = useRef(initial.position.round?.number ?? 0);
  const answered = useRef(initial.position.round?.revealed ? initial.position.round.number : 0);
  const [upTo, setUpTo] = useState(() => newest(initial.position.events));   // lines on screen, by seq
  const lineAt = useRef(Date.now());   // when the last line went up, or play resumed

  const { position } = match;
  const players = tablePlayers(match, companions, profileName);
  const partner = players[1];
  const name = partner?.name ?? "Your partner";
  const mode = modeOf(position.mode);
  const round = position.round;
  const active = match.status === "active";
  const paused = match.status === "paused";
  const over = match.status === "completed" || match.status === "abandoned";
  const moves = active ? position.moves : [];
  const busy = Boolean(pending) || speaking;
  const voting = round?.phase === "voting";
  const voter = round?.voters.find(item => item.seat !== 0);
  const vote = partnerVote(match);
  // The partner's answer is on the card once its line is in the conversation.
  const shown = Boolean(vote && vote.seq <= upTo);
  const theirs = shown ? round.choices.find(choice => choice.seat !== 0)?.option : null;
  const lines = position.events.filter(event => event.seq <= upTo).map(event => line(event, players));
  const upcoming = position.events.find(event => event.seq > upTo);
  // The partner's line that is next, shown as typing until it goes up. Nothing plays while paused.
  const typing = upcoming && paced(upcoming) && !paused ? `${name} is typing…`
    : speaking ? (voting ? `${name} is choosing…` : `${name} is typing…`) : "";
  const thinking = Boolean(round) && round.my_choice != null && round.result !== "skipped" && !shown
    && voter?.status !== "failed" && !(round.revealed && !vote);

  useEffect(() => {
    live.current = true;
    return () => { live.current = false; };
  }, []);

  // Ask for what the partner owes whenever there is something and nothing else is on its way.
  useEffect(() => {
    if (due(match) && !failure && !writing.current && !sending.current) speakNext();
  }, [match, failure, pending]);

  // New lines scroll into view, unless the user has scrolled up to read.
  useEffect(() => {
    if (log.current && atEnd.current) log.current.scrollTop = log.current.scrollHeight;
  }, [lines.length, typing]);

  // After a pause, the next line gets its whole wait again.
  useEffect(() => { if (!paused) lineAt.current = Date.now(); }, [paused]);

  // One line at a time, in order: the partner's words wait until long enough after the line before them, which
  // covers any time the server took to write them; anything else goes up at once.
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

  // A new scenario shows whatever is still waiting from the last one.
  useEffect(() => catchUp(), [round?.number]);

  // What was typed belongs to the scenario it was typed for.
  useEffect(() => setDraft(""), [round?.number]);

  useEffect(() => {
    if (!round || round.number <= heard.current) return;
    heard.current = round.number;
    audio.chime(560);
  }, [round?.number]);

  useEffect(() => {
    if (!shown || round.number <= answered.current) return;
    answered.current = round.number;
    audio.chime(700);
  }, [shown, round?.number]);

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
        // The partner's choice or line landed meanwhile; the move still means the same.
        const fresh = error.code === "version_conflict" && error.match;
        if (!fresh || !fresh.legal_moves.includes(action.type)) throw error;
        adopt(fresh);
        return send(fresh.version);
      }
    });
  }

  async function say(event) {
    event.preventDefault();
    const text = draft.trim();
    if (!text || busy) return;
    if (await act({ type: "say", text })) setDraft("");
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

  // Another mode means a new game: this one ends early, and its words and choices go with it.
  function changeMode() {
    setDialog(null);
    const back = () => onSetUp?.({ game: LOVE_TALK, loveTalk: { mode: position.mode } });
    if (over) return back();
    return run("abandon", () => changeMatch(accountId, match.id, "abandon"), back);
  }

  function partnerNote() {
    if (!round || over || round.result === "skipped") return "";
    if (shown) return "Answered";
    if (voter?.status === "failed") return "Couldn’t answer";
    if (round.revealed || round.my_choice != null) return "Thinking…";
    return voter?.status === "ready" ? "Ready" : "Choosing…";
  }

  const status = roundStatus(match, name, shown || !round?.revealed);
  const unfinished = active || paused;
  const yourNote = !round || over || round.result === "skipped" ? "" : round.my_choice ? "Answered" : "Choosing";
  const toChoose = moves.includes("vote") && !pending;

  return <div className="love-talk love-talk-page tod-page ludo-page" data-status={match.status}>
    <header className="ludo-preview-heading">
      <div>
        <button className="game-back text-button" onClick={onExit}><Icon name="back" size={17}/>Back to games</button>
        <div className="ludo-preview-title"><h1>Love Talk</h1>
          {round && !over && <span className="game-tag">Scenario {round.number}</span>}</div>
        <p>{mode ? `${mode.name}, with ${name}.` : `With ${name}.`} No scores and no winners, just the two of you comparing notes.</p>
      </div>
      <div className="game-table-tools" role="group" aria-label="Game controls">
        {active && <button onClick={() => setStatus("pause")} disabled={Boolean(pending)}><Icon name="pause" size={17}/>Pause</button>}
        {paused && <button onClick={() => setStatus("resume")} disabled={Boolean(pending)}><Icon name="play" size={17}/>Resume</button>}
        {unfinished && <>
          <button onClick={() => setDialog("mode")} disabled={Boolean(pending)}><Icon name="layers" size={17}/>Change mode</button>
          <button onClick={() => setDialog("restart")} disabled={Boolean(pending)}><Icon name="restart" size={17}/>Restart</button>
          <button onClick={() => setDialog("end")} disabled={Boolean(pending) || paused}><Icon name="close" size={17}/>End game</button>
        </>}
        <button onClick={() => setDialog("sound")} aria-label="Sound settings"><Icon name="settings" size={17}/>Sound</button>
      </div>
    </header>

    {over && <LoveTalkResult match={match} partner={name} busy={Boolean(pending)} onRematch={restart}
      onChangeMode={changeMode} onExit={onExit}/>}

    {!over && <GameTable boardTitle="Love Talk table" board={<>
      <ul className="tod-seats" aria-label="Players">
        <li className="tod-seat">
          <span className="table-seat-avatar"><Icon name="user" size={19}/></span>
          <span className="tod-seat-name"><strong>{players[0].name}<span className="sr-only"> (you)</span></strong>
            {yourNote && <small>{yourNote}</small>}</span>
        </li>
        <li className="tod-seat" data-speaking={thinking || Boolean(typing) || undefined}>
          <Portrait image={partner?.image}/>
          <span className="tod-seat-name"><strong>{name}</strong>{partnerNote() && <small>{partnerNote()}</small>}</span>
        </li>
      </ul>

      <section className="tod-stage love-talk-stage" data-paused={paused || undefined} aria-labelledby="love-talk-status">
        <div className="tod-status">
          <h2 id="love-talk-status">{status.title}</h2>
          {status.detail && <p role="status">{status.detail}</p>}
        </div>

        {round && round.result !== "skipped" && <div className="wyr-card love-talk-card" data-mode={mode?.key}>
          <p className="wyr-card-meta">
            <span>{mode?.name}</span>
            <span>Scenario {round.number}</span>
          </p>
          <h3 className="wyr-question" id="love-talk-question">{round.question.text}</h3>
          <ul className="love-talk-options" aria-labelledby="love-talk-question">
            {round.question.options.map((option, index) => {
              const letter = LETTERS[index];
              const yours = round.my_choice === letter;
              const partners = theirs === letter;
              return <li key={letter}>
                <button type="button" className="love-talk-option" aria-pressed={yours} data-partner={partners || undefined}
                  disabled={!toChoose} onClick={() => act({ type: "vote", option: letter })}>
                  <span>{option}</span>
                  {(yours || partners) && <span className="love-talk-picks">
                    {yours && <span className="love-talk-pick"><span className="table-seat-avatar"><Icon name="user" size={11}/></span>You</span>}
                    {partners && <span className="love-talk-pick"><Portrait image={partner?.image}/>{name}</span>}
                  </span>}
                </button>
              </li>;
            })}
          </ul>
          {thinking && !paused && <p className="love-talk-thinking"><Portrait image={partner?.image}/>{name} is choosing
            <span className="love-talk-dots" aria-hidden="true"><i/><i/><i/></span></p>}
          {moves.includes("retry") && <div className="tod-actions">
            <button className="button soft" onClick={() => act({ type: "retry" })} disabled={busy}>
              {pending === "retry" ? "Trying…" : "Try again"}</button>
          </div>}
        </div>}

        {paused && <div className="tod-actions"><button className="button primary game-primary" onClick={() => setStatus("resume")}
          disabled={Boolean(pending)}><Icon name="play" size={16}/>Resume</button></div>}

        {active && <div className="tod-actions love-talk-actions">
          {(moves.includes("next") || voting) && <button className="button primary game-primary" onClick={() => act({ type: "next" })}
            disabled={Boolean(pending) || !moves.includes("next")}>
            {pending === "next" ? "Finding one…" : round ? "Next question" : "Show the first scenario"} <Icon name="arrow" size={16}/></button>}
          {moves.includes("skip") && <button className="button soft" onClick={() => act({ type: "skip" })} disabled={Boolean(pending)}>
            {pending === "skip" ? "Skipping…" : "Skip"}</button>}
        </div>}
        <GameNotices notice={notice} failure={failure} busy={busy}/>
      </section>
    </>} conversation={<section className="game-conversation ttt-talk game-conversation-tall love-talk-talk" aria-labelledby="love-talk-talk-title">
      <div className="game-panel-heading love-talk-talk-heading">
        <Portrait image={partner?.image}/>
        <div><h2 id="love-talk-talk-title">{name}</h2><small>Just the two of you</small></div>
      </div>
      <div ref={log} className="game-conversation-log love-talk-log" role="log" aria-label={`Conversation with ${name}`} tabIndex={0}
        onScroll={({ currentTarget: { scrollHeight, scrollTop, clientHeight } }) => { atEnd.current = scrollHeight - scrollTop - clientHeight < 40; }}>
        {position.earlier && <p className="tod-earlier">Earlier scenarios are shortened here, and {name} still remembers them.</p>}
        {!lines.length && <p className="ttt-talk-empty">Each scenario, both answers and what you say about them show here.</p>}
        {lines.map(item => item.question ? <div key={item.id}>
          <p className="tod-divider"><span>Scenario {item.round}</span></p>
          <p className="love-talk-log-question">{item.text}
            {item.options.length === 2 && <small className="love-talk-log-options">A: {item.options[0]} · B: {item.options[1]}</small>}</p>
        </div>
          : <div key={item.id} className={`game-table-message tod-message${item.you ? " game-table-message-you" : ""}${item.crisis ? " ttt-talk-crisis" : ""}`}>
            {item.you ? <span className="table-message-avatar"><Icon name="user" size={15}/></span> : <Portrait image={partner?.image}/>}
            <div>
              <strong>{item.name}{item.tag && <span className="tod-tag">{item.tag}</span>}</strong>
              <p>{item.text}</p>
              {item.choice && item.option && !item.you && item.text !== `${item.option}: ${item.picked}` && <p className="wyr-line-picked">{item.option}: {item.picked}</p>}
            </div>
          </div>)}
        {typing && <p className="ttt-talk-typing love-talk-typing" role="status">
          <span className="love-talk-dots" aria-hidden="true"><i/><i/><i/></span>{typing}</p>}
      </div>
      {moves.includes("say") && <form className="ttt-talk-form wyr-say" onSubmit={say}>
        <label className="sr-only" htmlFor="love-talk-say">Message {name}</label>
        <textarea id="love-talk-say" rows={1} value={draft} maxLength={MESSAGE_CHARS} disabled={busy}
          placeholder={`Say something to ${name}…`} onChange={event => setDraft(event.target.value)}/>
        <button className="button primary game-primary" type="submit" disabled={busy || !draft.trim()}>{pending === "say" ? "Sending…" : "Send"}</button>
      </form>}
      {active && voting && <p className="ttt-talk-note">You can talk about it once both answers are in.</p>}
    </section>}/>}

    {dialog === "sound" && <GameSoundSettings audio={audio} onClose={() => setDialog(null)}/>}
    {dialog === "mode" && <Dialog title="Change mode?" onClose={() => setDialog(null)} className="game-preview-dialog">
      <p>This game ends and you can choose another mode. What was chosen and said here won’t be kept.</p>
      <div className="game-result-actions">
        <button className="button soft" onClick={() => setDialog(null)}>Keep playing</button>
        <button className="button primary game-primary" onClick={changeMode}>Change mode</button>
      </div>
    </Dialog>}
    {dialog === "restart" && <Dialog title="Start over?" onClose={() => setDialog(null)} className="game-preview-dialog">
      <p>This game ends and a new one starts in the same mode. What was chosen and said here won’t be kept.</p>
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
