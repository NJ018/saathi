import { useEffect, useRef, useState } from "react";
import { changeMatch, companionMove, playMove, restartMatch, sendTableChat } from "../../../api/client";
import { distinctChoices, homeCount, joinNames, landing, lastSeq, moveHint, ordinal, stepText, tablePlayers, tableStatus,
  whereabouts } from "../../../lib/games/ludo";
import { companionPace, frameTime, SPEEDS } from "../../../lib/games/ludoPace";
import { catchUp, lastRolls } from "../../../lib/games/ludoPlayback";
import { EVERYONE, likelyToAnswer, sharedHistory, typingPause } from "../../../lib/games/tableTalk";
import { conflictNotice, gameFailure, levelLabel, talkHistory } from "../../../lib/games/tictactoe";
import Dialog from "../../Dialog";
import { Icon } from "../../Ui";
import GameDie, { GameLog, GameNotices } from "../GameDice";
import GameSoundSettings from "../GameSoundSettings";
import GameTable, { TableSeats } from "../GameTable";
import TableTalk from "../TableTalk";
import useGameAudio from "../useGameAudio";
import LudoBoard from "./LudoBoard";
import LudoResult from "./LudoResult";
import useTurnPlayer from "./useTurnPlayer";

const TONES = { roll: 500, move: 330, capture: 220, home: 660 };
const LOG_LINES = 5;

function prefersReducedMotion() {
  return Boolean(window.matchMedia?.("(prefers-reduced-motion: reduce)").matches);
}

// The server's match is the only game state. `scene` is one frame of catching up with steps the
// server has already committed; when it is null the screen shows the match itself.
export default function LudoMatch({ accountId, initial, companions, levels, profileName, speed = "normal", onSpeed, onExit, onOpenMatch }) {
  const [match, setMatch] = useState(initial);
  const paused = match.status === "paused";
  const { scene, play, stop } = useTurnPlayer(speed, paused);
  const [pending, setPending] = useState(null);
  const [notice, setNotice] = useState("");
  const [failure, setFailure] = useState(null);
  const [dialog, setDialog] = useState(null);
  const [aimed, setAimed] = useState(null);
  const [hurry, setHurry] = useState(false);   // the user finished and wants the result
  const [talk, setTalk] = useState([]);
  const shared = initial.participants.length > 2;   // two or more companions, who all hear the table talk
  const [talkTo, setTalkTo] = useState(shared ? EVERYONE : initial.companion);
  const [chatting, setChatting] = useState(false);
  const [typing, setTyping] = useState(null);
  const audio = useGameAudio();
  const live = useRef(true);
  const latest = useRef(initial);      // the newest match the server has sent
  const sending = useRef(false);
  const shownReaction = useRef(0);
  const companionTurnAsked = useRef(0);
  const hurried = useRef(false);
  const acted = useRef(false);
  const page = useRef(null);

  const { position } = match;
  const players = tablePlayers(match, companions, profileName);
  const cast = players.slice(1);
  const busy = Boolean(pending || scene);
  const yourTurn = match.status === "active" && match.turn === "human" && !busy;
  const choices = yourTurn ? position.legal_tokens : [];
  const distinct = yourTurn ? distinctChoices(position) : [];
  const canRoll = yourTurn && position.phase === "roll";

  // Requests already sent are left to finish: the server saves them either way, and cancelling
  // here would lose companions' turns when StrictMode remounts the screen.
  useEffect(() => {
    live.current = true;
    return () => { live.current = false; };
  }, []);

  useEffect(() => {
    if (TONES[scene?.sound]) audio.chime(TONES[scene.sound]);
  }, [scene]);

  // Ask the server to play companions' turns: after the user's, when a companion opens, and when
  // the page reopens partway through. Each version is asked for once; failures wait for "Try again".
  useEffect(() => {
    if (busy || failure || match.status !== "active" || match.turn !== "companion") return;
    if (companionTurnAsked.current === match.version) return;
    companionTurnAsked.current = match.version;
    const { id, version } = match;
    run("companions", () => companionMove(accountId, id, version));
  }, [match.version, match.status, match.turn, busy, failure]);

  // Show each new reaction once, after the moment it's about has been shown. Without a `seq` that
  // is when the table has caught up.
  const { reaction } = match;
  const speaker = reaction?.companion ?? match.companion;
  const reactionDue = Boolean(reaction) && (!scene || scene.seq >= (reaction.seq ?? Infinity));
  useEffect(() => {
    if (!reactionDue || reaction.version <= shownReaction.current) return undefined;
    const timer = setTimeout(() => {
      shownReaction.current = reaction.version;
      // Nobody at a full table jokes about the game once the user has been given crisis support.
      if (shared && talk.some(entry => entry.crisis)) return;
      setTalk(entries => [...entries, { id: `reaction-${match.id}-${reaction.version}`, from: "companion", companion: speaker, text: reaction.text, reaction: true }]);
      if (reaction.language === "english") audio.speak(reaction.text);
    }, scene ? companionPace(speaker).react : 0);
    return () => clearTimeout(timer);
  }, [reaction?.version, reactionDue, match.id]);

  // Rolling and moving disable the control that was used. Give the keyboard its next one.
  useEffect(() => {
    if (!acted.current || !(canRoll || choices.length) || document.activeElement !== document.body) return;
    page.current?.querySelector(".seat-die:enabled, .ludo-token-ready")?.focus({ preventScroll: true });
  }, [canRoll, choices.length]);

  // The result goes above the board, which may be off the top of the screen by then.
  const over = !scene && (match.status === "completed" || match.status === "abandoned");
  const wasOver = useRef(over);
  useEffect(() => {
    if (over && !wasOver.current) page.current.querySelector(".ludo-result")?.scrollIntoView({ block: "nearest" });
    wasOver.current = over;
  }, [over]);

  // Take in the server's answer. With `animate`, new steps play out first; otherwise the table
  // shows them at once.
  function adopt(next, animate = true) {
    const previous = latest.current;
    if (next.id === previous.id && next.version < previous.version) return;   // overtaken by a newer answer
    latest.current = next;
    setMatch(next);
    setAimed(null);
    // Pausing or resuming changes no steps, so whatever is playing carries on.
    if (animate && next.id === previous.id && lastSeq(next) === lastSeq(previous)) return;
    const frames = animate ? catchUp(previous, next, tablePlayers(next, companions, profileName), prefersReducedMotion()) : [];
    if (frames.length) play(frames);
    else stop();
  }

  function fail(error, retry) {
    if (error.match) {
      adopt(error.match, false);
      setNotice(conflictNotice(error));
    } else {
      setFailure({ text: gameFailure(error), retry });
    }
  }

  // One request at a time, however fast the clicks come.
  function run(kind, request, done = next => adopt(next, !hurried.current)) {
    const attempt = async () => {
      if (sending.current) return;
      sending.current = true;
      setPending(kind);
      setFailure(null);
      setNotice("");
      try {
        const next = await request();
        if (live.current) done(next);
      } catch (error) {
        if (live.current) fail(error, attempt);
      } finally {
        sending.current = false;
        if (live.current) setPending(null);
      }
    };
    return attempt();
  }

  function act(kind, action) {
    acted.current = true;
    // A retry resends the same action_id, so the server rolls or moves only once.
    const body = { action, version: match.version, action_id: crypto.randomUUID() };
    run(kind, () => playMove(accountId, match.id, body));
  }

  function roll() {
    if (canRoll) act("roll", { type: "roll" });
  }

  function move(token) {
    if (choices.includes(token)) act("move", { type: "move", token });
  }

  function setStatus(action) {
    setDialog(null);
    run(action, () => changeMatch(accountId, match.id, action), next => adopt(next, next.status !== "abandoned"));
  }

  function restart() {
    setDialog(null);
    stop();
    const body = { request_id: crypto.randomUUID() };
    run("restart", () => restartMatch(accountId, match.id, body), next => onOpenMatch(next.id, next, { replace: true }));
  }

  function skipToResult() {
    hurried.current = true;
    setHurry(true);
    stop();
  }

  async function say(text, retryOf) {
    if (chatting) return;
    const entry = retryOf ?? { id: crypto.randomUUID(), from: "you", companion: talkTo, text, turnId: crypto.randomUUID() };
    const earlier = talk.filter(item => item.id !== entry.id);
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
      setTalk(entries => entries.map(item => item.id === entry.id
        ? { ...item, status: "failed", error: gameFailure(error) } : item));
    } finally {
      if (live.current) setChatting(false);
    }
  }

  const unfinished = match.status === "active" || match.status === "paused";
  const seen = scene ? scene.seq : lastSeq(match);
  const steps = match.moves.filter(step => step.seq <= seen);
  const tokens = scene?.tokens ?? position.tokens;
  const turnSeat = scene ? scene.seat : match.status === "active" ? position.turn : null;
  const onTurn = players[turnSeat ?? 0];
  const rolling = !paused && (pending === "roll" || scene?.stage === "roll");
  const yours = turnSeat === 0;
  const turnText = yours ? "Your turn" : `${onTurn.name}’s turn`;
  const outcome = steps.length ? stepText(steps.at(-1), players) : turnText;
  const status = !paused && (rolling || scene) ? { title: sceneText() } : tableStatus(match, players);
  // What a screen reader announces: what each player did, without the in-between.
  const announcement = scene && !paused ? outcome : `${status.title}. ${status.detail ?? ""}`;
  const watching = match.status === "active" && position.ranking.includes(0);
  const aim = distinct.length === 1 ? distinct[0] : choices.includes(aimed) ? aimed : null;
  const hint = aim == null ? "" : ` This one ${moveHint(position, aim)}.`;
  const confidant = cast.find(companion => companion.key === talkTo) ?? { name: EVERYONE };
  const level = levelLabel(levels, match.difficulty);

  const seats = players.map(player => {
    const place = position.ranking.indexOf(player.seat) + 1;
    const own = match.difficulty === "mixed" && player.seat ? ` · ${levelLabel(levels, position.levels[player.seat])}` : "";
    return { ...player, note: place && !scene ? `Finished ${ordinal(place)}` : `${homeCount(tokens[player.seat])} of 4 home${own}`,
      whereabouts: whereabouts(tokens[player.seat]) };
  });
  const activeKey = turnSeat == null ? null : onTurn.key;

  // A player's die keeps their latest roll until they roll again.
  const rolls = lastRolls(steps);
  const waiting = scene ? scene.face : position.dice;
  if (waiting && turnSeat != null) rolls[turnSeat] = waiting;
  const renderDie = ({ key, seat, name }) => {
    const onThisTurn = seat === turnSeat;
    return <GameDie name={name} face={rolls[seat] ?? null} rolling={onThisTurn && rolling}
      landed={onThisTurn && (scene?.stage === "read" || scene?.stage === "pass")} ready={canRoll} onRoll={key === "you" && !watching ? roll : undefined}/>;
  };

  function sceneText() {
    if (rolling) return yours ? "Rolling the dice…" : `${onTurn.name} is rolling…`;
    if (scene.stage === "ready") return scene.again ? `${onTurn.name} rolls again` : turnText;
    if (scene.stage === "think") return `${onTurn.name} ${companionPace(onTurn.key).thinking}`;
    return outcome;
  }

  return <div ref={page} className="ludo-page" data-status={match.status}>
    <header className="ludo-preview-heading">
      <div>
        <button className="game-back text-button" onClick={onExit}><Icon name="back" size={17}/>Back to games</button>
        <div className="ludo-preview-title"><h1>Ludo</h1><span className="game-tag">{level}</span></div>
        <p>With {joinNames(cast.map(companion => companion.name))}. Every roll is saved, so you can leave and come back.</p>
      </div>
      <div className="game-table-tools" role="group" aria-label="Match controls">
        {match.status === "active" && <button onClick={() => setStatus("pause")} disabled={Boolean(pending)}><Icon name="pause" size={17}/>Pause</button>}
        {match.status === "paused" && <button onClick={() => setStatus("resume")} disabled={Boolean(pending)}><Icon name="play" size={17}/>Resume</button>}
        {unfinished && <>
          <button onClick={() => setDialog("restart")} disabled={Boolean(pending)}><Icon name="restart" size={17}/>Restart</button>
          <button onClick={() => setDialog("abandon")} disabled={Boolean(pending)}><Icon name="close" size={17}/>End match</button>
          <label className="game-speed">Speed<select value={speed} onChange={event => onSpeed(event.target.value)}>
            {Object.entries(SPEEDS).map(([key, { label }]) => <option key={key} value={key}>{label}</option>)}
          </select></label>
        </>}
        <button onClick={() => setDialog("sound")} aria-label="Sound and voice settings"><Icon name="settings" size={17}/>Sound</button>
      </div>
    </header>
    <GameTable boardTitle="Ludo table" board={<>
      <TableSeats colours={["red", "green"]} players={seats} active={activeKey} renderDie={renderDie}/>
      {!over
        ? <div className={`ludo-turn ludo-${onTurn.colour}`}>
          <div className="ludo-turn-status" aria-hidden="true">
            <p className="game-dice-status"><i/>{status.title}</p>
            {status.detail && <p>{status.detail}{hint}</p>}
          </div>
          <p className="sr-only" role="status">{announcement}</p>
          {watching
            ? <button className="button soft" onClick={skipToResult} disabled={hurry}>{hurry ? "Finishing the match…" : "Skip to the result"}</button>
            : scene && <button className="text-button" onClick={stop}>Skip animation</button>}
        </div>
        : match.status === "completed"
          ? <LudoResult match={match} players={players} busy={Boolean(pending)} onRematch={restart} onExit={onExit}/>
          : <section className="game-dice-panel ludo-result" aria-label="Result"><div className="ttt-result">
            <strong>Match ended early</strong><p>Matches that end early don’t count as a win or a loss.</p>
            <div className="game-result-actions">
              <button className="button primary game-primary" onClick={restart} disabled={Boolean(pending)}>Play again</button>
              <button className="button soft" onClick={onExit}>Back to games</button>
            </div>
          </div></section>}
      <GameNotices notice={notice} failure={failure} busy={Boolean(pending)}/>
      <div className="ludo-stage" data-paused={paused || undefined}>
        <LudoBoard colours={position.colours} tokens={tokens} choices={choices} hintFor={token => moveHint(position, token)}
          targets={(aim == null ? distinct : [aim]).map(token => landing(position, token))} scene={scene} time={scene && frameTime(scene, speed)}
          onAim={setAimed} onMove={move}/>
        {paused && <div className="ttt-paused">
          <p>Paused</p>
          <button className="button primary game-primary" onClick={() => setStatus("resume")} disabled={Boolean(pending)}><Icon name="play" size={16}/>Resume</button>
        </div>}
        <GameLog lines={steps.slice(-LOG_LINES).map(step => ({ seq: step.seq, text: stepText(step, players) }))}/>
      </div>
      <div className="table-seats-bottom"><TableSeats colours={["blue", "yellow"]} players={seats} active={activeKey} renderDie={renderDie}/></div>
    </>} conversation={<TableTalk tall name={confidant.name} image={confidant.image} cast={cast} onSpeakTo={setTalkTo} entries={talk}
      chat={match.chat} sending={chatting} typing={typing} onSend={text => say(text)} onRetry={entry => say(entry.text, entry)}/>}/>
    {dialog === "sound" && <GameSoundSettings audio={audio} onClose={() => setDialog(null)}/>}
    {dialog === "restart" && <Dialog title="Start over?" onClose={() => setDialog(null)} className="game-preview-dialog">
      <p>This match will end without a result, and a new one starts with the same table.</p>
      <div className="game-result-actions">
        <button className="button soft" onClick={() => setDialog(null)}>Keep playing</button>
        <button className="button primary game-primary" onClick={restart}>Start over</button>
      </div>
    </Dialog>}
    {dialog === "abandon" && <Dialog title="End this match?" onClose={() => setDialog(null)} className="game-preview-dialog">
      <p>It won’t count as a win or a loss.</p>
      <div className="game-result-actions">
        <button className="button soft" onClick={() => setDialog(null)}>Keep playing</button>
        <button className="button primary game-primary" onClick={() => setStatus("abandon")}>End match</button>
      </div>
    </Dialog>}
  </div>;
}
