import { useEffect, useRef, useState } from "react";
import { changeMatch, companionMove, playMove, restartMatch, sendTableChat } from "../../../api/client";
import { distinctChoices, freshSteps, homeCount, joinNames, landing, lastSeq, moveHint, ordinal, playback, stepText, tablePlayers, tableStatus,
  whereabouts } from "../../../lib/games/ludo";
import { conflictNotice, gameFailure, levelLabel, talkHistory } from "../../../lib/games/tictactoe";
import Dialog from "../../Dialog";
import { Icon } from "../../Ui";
import GameDice, { GameLog, GameNotices } from "../GameDice";
import GameSoundSettings from "../GameSoundSettings";
import GameTable, { TableSeats } from "../GameTable";
import TableTalk from "../TableTalk";
import useGameAudio from "../useGameAudio";
import LudoBoard from "./LudoBoard";
import LudoResult from "./LudoResult";

const TONES = { roll: 500, move: 330, capture: 220, home: 660 };
const LOG_LINES = 5;

function prefersReducedMotion() {
  return Boolean(window.matchMedia?.("(prefers-reduced-motion: reduce)").matches);
}

// The server's match is the only game state. `scene` is one frame of catching up with steps the
// server has already committed; when it is null the screen shows the match itself.
export default function LudoMatch({ accountId, initial, companions, levels, profileName, onExit, onOpenMatch }) {
  const [match, setMatch] = useState(initial);
  const [scene, setScene] = useState(null);
  const [pending, setPending] = useState(null);
  const [notice, setNotice] = useState("");
  const [failure, setFailure] = useState(null);
  const [dialog, setDialog] = useState(null);
  const [aimed, setAimed] = useState(null);
  const [hurry, setHurry] = useState(false);   // the user finished and wants the result
  const [talk, setTalk] = useState([]);
  const [talkTo, setTalkTo] = useState(initial.companion);
  const [chatting, setChatting] = useState(false);
  const audio = useGameAudio();
  const live = useRef(true);
  const shown = useRef(initial);       // the match the last frame settles on
  const frames = useRef([]);
  const timer = useRef(null);
  const chime = useRef(audio.chime);
  const shownReaction = useRef(0);
  const companionTurnAsked = useRef(0);
  const hurried = useRef(false);
  const acted = useRef(false);
  const panel = useRef(null);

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
    return () => {
      live.current = false;
      clearTimeout(timer.current);
    };
  }, []);

  useEffect(() => { chime.current = audio.chime; });

  // Ask the server to play companions' turns: after the user's, when a companion opens, and when
  // the page reopens partway through. Each version is asked for once; failures wait for "Try again".
  useEffect(() => {
    if (busy || failure || match.status !== "active" || match.turn !== "companion") return;
    if (companionTurnAsked.current === match.version) return;
    companionTurnAsked.current = match.version;
    const { id, version } = match;
    run("companions", () => companionMove(accountId, id, version));
  }, [match.version, match.status, match.turn, busy, failure]);

  // Show each new reaction once, after the moment it's about has been shown.
  const { reaction } = match;
  useEffect(() => {
    if (!reaction || scene || reaction.version <= shownReaction.current) return;
    shownReaction.current = reaction.version;
    setTalk(entries => [...entries, { id: `reaction-${match.id}-${reaction.version}`, from: "companion",
      companion: reaction.companion ?? match.companion, text: reaction.text }]);
    if (reaction.language === "english") audio.speak(reaction.text);
  }, [reaction, scene, match.id]);

  // Rolling and moving disable the control that was used. Give the keyboard its next one.
  useEffect(() => {
    if (!acted.current || !(canRoll || choices.length) || document.activeElement !== document.body) return;
    panel.current?.querySelector(".ludo-actions button")?.focus({ preventScroll: true });
  }, [canRoll, choices.length]);

  function nextFrame() {
    const frame = frames.current.shift();
    setScene(frame ?? null);
    if (!frame) return;
    if (frame.sound) chime.current(TONES[frame.sound]);
    timer.current = setTimeout(nextFrame, frame.ms);
  }

  function settle() {
    clearTimeout(timer.current);
    frames.current = [];
    setScene(null);
  }

  function adopt(next, animate) {
    settle();
    const steps = animate && !prefersReducedMotion() ? freshSteps(shown.current, next) : [];
    frames.current = playback(shown.current.position, steps);
    shown.current = next;
    setMatch(next);
    setAimed(null);
    if (frames.current.length) nextFrame();
  }

  function fail(error, retry) {
    if (error.match) {
      adopt(error.match, false);
      setNotice(conflictNotice(error));
    } else {
      setFailure({ text: gameFailure(error), retry });
    }
  }

  function run(kind, request, done = next => adopt(next, !hurried.current)) {
    const attempt = async () => {
      setPending(kind);
      setFailure(null);
      setNotice("");
      try {
        const next = await request();
        if (live.current) done(next);
      } catch (error) {
        if (live.current) fail(error, attempt);
      } finally {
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
    run(action, () => changeMatch(accountId, match.id, action), next => adopt(next, false));
  }

  function restart() {
    setDialog(null);
    settle();
    const body = { request_id: crypto.randomUUID() };
    run("restart", () => restartMatch(accountId, match.id, body), next => onOpenMatch(next.id, next, { replace: true }));
  }

  function skipToResult() {
    hurried.current = true;
    setHurry(true);
    settle();
  }

  async function say(text, retryOf) {
    if (chatting) return;
    const entry = retryOf ?? { id: crypto.randomUUID(), from: "you", companion: talkTo, text, turnId: crypto.randomUUID() };
    // Each companion only ever sees its own side of the table talk.
    const history = talkHistory(talk.filter(item => item.id !== entry.id && item.companion === entry.companion));
    setTalk(entries => retryOf
      ? entries.map(item => item.id === entry.id ? { ...item, status: "sending", error: null } : item)
      : [...entries, { ...entry, status: "sending" }]);
    setChatting(true);
    try {
      const reply = await sendTableChat(accountId, match.id,
        { message: entry.text, companion: entry.companion, turn_id: entry.turnId, history });
      if (!live.current) return;
      setTalk(entries => [...entries.map(item => item.id === entry.id ? { ...item, status: undefined } : item),
        ...(reply.ai_notice ? [{ id: crypto.randomUUID(), from: "notice", text: reply.ai_notice }] : []),
        { id: crypto.randomUUID(), from: "companion", companion: entry.companion, text: reply.reply, crisis: reply.crisis }]);
      setMatch(current => ({ ...current, chat: { ...current.chat, remaining: reply.remaining } }));
    } catch (error) {
      if (!live.current) return;
      setTalk(entries => entries.map(item => item.id === entry.id
        ? { ...item, status: "failed", error: gameFailure(error) } : item));
    } finally {
      if (live.current) setChatting(false);
    }
  }

  const unfinished = match.status === "active" || match.status === "paused";
  const finished = match.status === "completed" && !scene;
  const seen = scene ? scene.seq : lastSeq(match);
  const steps = match.moves.filter(step => step.seq <= seen);
  const tokens = scene?.tokens ?? position.tokens;
  const turnSeat = scene ? scene.seat : match.status === "active" ? position.turn : null;
  const onTurn = players[turnSeat ?? 0];
  const rolling = pending === "roll" || Boolean(scene?.rolling);
  const face = scene ? scene.face : position.dice ?? match.moves.findLast(step => step.action.type === "roll")?.action.value;
  const yours = turnSeat === 0;
  const turnText = yours ? "Your turn" : `${onTurn.name}’s turn`;
  const status = rolling ? { title: yours ? "Rolling the dice…" : `${onTurn.name} is rolling…` }
    : scene ? { title: steps.length ? stepText(steps.at(-1), players) : turnText }
    : tableStatus(match, players);
  const watching = match.status === "active" && position.ranking.includes(0);
  const aim = distinct.length === 1 ? distinct[0] : aimed;
  const speaker = cast.find(companion => companion.key === talkTo) ?? cast[0];
  const level = levelLabel(levels, match.difficulty);

  const seats = players.map(player => {
    const place = position.ranking.indexOf(player.seat) + 1;
    const own = match.difficulty === "mixed" && player.seat ? ` · ${levelLabel(levels, position.levels[player.seat])}` : "";
    return { ...player, note: place && !scene ? `Finished ${ordinal(place)}` : `${homeCount(tokens[player.seat])} of 4 home${own}`,
      whereabouts: whereabouts(tokens[player.seat]) };
  });
  const activeKey = turnSeat == null ? null : onTurn.key;

  return <div className="ludo-page" data-status={match.status}>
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
        </>}
        <button onClick={() => setDialog("sound")} aria-label="Sound and voice settings"><Icon name="settings" size={17}/>Sound</button>
      </div>
    </header>
    <GameTable boardTitle="Ludo table" board={<>
      <TableSeats colours={["red", "green"]} players={seats} active={activeKey}/>
      <div className="ludo-stage" data-paused={match.status === "paused" || undefined}>
        <LudoBoard colours={position.colours} tokens={tokens} choices={choices} hintFor={token => moveHint(position, token)}
          aim={aim != null && choices.includes(aim) ? landing(position, aim) : null} landed={scene?.landed} moving={scene?.moving}
          onAim={setAimed} onMove={move}/>
        {match.status === "paused" && <div className="ttt-paused">
          <p>Paused</p>
          <button className="button primary game-primary" onClick={() => setStatus("resume")} disabled={Boolean(pending)}><Icon name="play" size={16}/>Resume</button>
        </div>}
      </div>
      <div className="table-seats-bottom"><TableSeats colours={["blue", "yellow"]} players={seats} active={activeKey}/></div>
    </>} controls={<div ref={panel}>
      {finished
        ? <LudoResult match={match} players={players} busy={Boolean(pending)} onRematch={restart} onExit={onExit}/>
        : match.status === "abandoned"
          ? <section className="game-dice-panel ludo-result" aria-label="Result"><div className="ttt-result">
            <strong>Match ended early</strong><p>Matches that end early don’t count as a win or a loss.</p>
            <div className="game-result-actions">
              <button className="button primary game-primary" onClick={restart} disabled={Boolean(pending)}>Play again</button>
              <button className="button soft" onClick={onExit}>Back to games</button>
            </div>
          </div></section>
          : <GameDice face={face} rolling={rolling} colour={onTurn.colour} title={status.title} detail={status.detail}
            turn={match.status === "paused" ? "Paused" : turnText}>
            {match.status === "active" && <div className="game-dice-actions ludo-actions">
              {choices.length > 0
                ? <div className="ludo-choices" role="group" aria-label="Tokens you can move">
                  {distinct.map(token => <button key={token} className="button soft" onClick={() => move(token)} aria-label={`Token ${token + 1}, ${moveHint(position, token)}`}
                    onMouseEnter={() => setAimed(token)} onMouseLeave={() => setAimed(null)} onFocus={() => setAimed(token)} onBlur={() => setAimed(null)}>
                    <strong>Token {token + 1}</strong><small>{moveHint(position, token)}</small>
                  </button>)}
                </div>
                : !watching && <button className="button primary game-primary ludo-roll" onClick={roll} disabled={!canRoll}>Roll dice</button>}
              {scene && !hurry && <button className="text-button" onClick={settle}>Skip animation</button>}
              {watching && <button className="button soft" onClick={skipToResult} disabled={hurry}>{hurry ? "Finishing the match…" : "Skip to the result"}</button>}
            </div>}
          </GameDice>}
      <GameNotices notice={notice} failure={failure} busy={Boolean(pending)}/>
    </div>} conversation={<>
      <GameLog lines={steps.slice(-LOG_LINES).map(step => ({ seq: step.seq, text: stepText(step, players) }))}/>
      <TableTalk name={speaker.name} image={speaker.image} cast={cast} onSpeakTo={setTalkTo} entries={talk} chat={match.chat}
        sending={chatting} onSend={text => say(text)} onRetry={entry => say(entry.text, entry)}/>
    </>}/>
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
