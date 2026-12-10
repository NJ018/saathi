import { useEffect, useRef, useState } from "react";
import { changeMatch, companionMove, getPgn, playMove, restartMatch } from "../../../api/client";
import { afterMove, arrange, kingInCheck, lastMove, stepText, tableStatus } from "../../../lib/games/chess";
import { chessFrameTime, manner, moveSound, playReply } from "../../../lib/games/chessPlayback";
import { lastSeq } from "../../../lib/games/ludo";
import { SPEEDS } from "../../../lib/games/ludoPace";
import { conflictNotice, gameFailure, levelLabel, markerOf } from "../../../lib/games/tictactoe";
import { Icon } from "../../Ui";
import { GameLog, GameNotices } from "../GameDice";
import GameSoundSettings from "../GameSoundSettings";
import GameTable from "../GameTable";
import TableTalk from "../TableTalk";
import useTurnPlayer from "../ludo/useTurnPlayer";
import useGameAudio from "../useGameAudio";
import useTableTalk from "../useTableTalk";
import ChessBoard from "./ChessBoard";
import ChessDialogs from "./ChessDialogs";
import ChessResult from "./ChessResult";
import { ChessMoves, ChessSeat } from "./ChessSeats";

const TONES = { move: 330, capture: 220, castle: 392, check: 520, end: 660 };
const LOG_LINES = 5;
const REACTION_DELAY = 300;
const NO_MOVES = [];

function prefersReducedMotion() {
  return Boolean(window.matchMedia?.("(prefers-reduced-motion: reduce)").matches);
}

function saveFile({ filename, pgn }) {
  const url = URL.createObjectURL(new Blob([pgn], { type: "application/x-chess-pgn" }));
  Object.assign(document.createElement("a"), { href: url, download: filename }).click();
  setTimeout(() => URL.revokeObjectURL(url));
}

// The server's match is the only game state. Two things are shown on top of it: `trying`, the user's
// move while it's being saved, and `scene`, one frame of the companion's reply playing out.
export default function ChessMatch({ accountId, initial, companions, levels, profileName, speed = "normal", onSpeed, onExit, onOpenMatch }) {
  const [table, setTable] = useState(() => ({ match: initial, men: arrange([], initial.position.fen), trying: null }));
  const { match, trying } = table;
  const paused = match.status === "paused";
  const { scene, play, stop } = useTurnPlayer(speed, paused, chessFrameTime);
  const [pending, setPending] = useState(null);
  const [notice, setNotice] = useState("");
  const [failure, setFailure] = useState(null);
  const [dialog, setDialog] = useState(null);
  const audio = useGameAudio();
  const live = useRef(true);
  const latest = useRef(table);
  const sending = useRef(false);
  const asked = useRef(0);
  const shownReaction = useRef(0);
  const page = useRef(null);
  const talk = useTableTalk(accountId, initial.id, remaining => {
    const { match: current } = latest.current;
    show({ match: { ...current, chat: { ...current.chat, remaining } } });
  });

  const companion = companions.find(item => item.key === match.companion);
  const name = companion?.name ?? "Your companion";
  const colour = markerOf(match, "human");
  const level = levelLabel(levels, match.difficulty);
  const yourTurn = match.status === "active" && match.turn === "human" && !pending && !scene;
  const unfinished = match.status === "active" || match.status === "paused";
  const over = !scene && !unfinished;
  const locked = Boolean(pending) || !unfinished;

  function show(change) {
    latest.current = { ...latest.current, ...change };
    setTable(latest.current);
  }

  // Requests already sent are left to finish: the server saves them either way, and cancelling
  // here would lose the companion's move when StrictMode remounts the screen.
  useEffect(() => {
    live.current = true;
    return () => { live.current = false; };
  }, []);

  useEffect(() => {
    if (TONES[scene?.sound]) audio.chime(TONES[scene.sound]);
  }, [scene]);

  // Ask for the companion's move: after the user's, when the companion opens, and when the page
  // reopens partway through. Each version is asked for once; failures wait for "Try again".
  useEffect(() => {
    if (pending || failure || match.status !== "active" || match.turn !== "companion" || asked.current === match.version) return;
    asked.current = match.version;
    askCompanion();
  }, [match.version, match.status, match.turn, pending, failure]);

  // Show each new reaction once, after the move it's about.
  const { reaction } = match;
  const reactionDue = Boolean(reaction) && (!scene || scene.seq >= (reaction.seq ?? Infinity));
  useEffect(() => {
    if (!reactionDue || reaction.version <= shownReaction.current) return undefined;
    const timer = setTimeout(() => {
      shownReaction.current = reaction.version;
      talk.add({ id: `reaction-${match.id}-${reaction.version}`, from: "companion", text: reaction.text, reaction: true });
      if (reaction.language === "english") audio.speak(reaction.text);
    }, scene ? REACTION_DELAY : 0);
    return () => clearTimeout(timer);
  }, [reaction?.version, reactionDue, match.id]);

  // The result goes above the board, which may be off the top of the screen by then.
  const wasOver = useRef(over);
  useEffect(() => {
    if (over && !wasOver.current) {
      audio.chime(TONES.end);
      page.current.querySelector(".chess-result").scrollIntoView?.({ block: "nearest" });
    }
    wasOver.current = over;
  }, [over]);

  // Take in the server's answer. With `animate`, a companion's move plays out first.
  function adopt(next, { animate = true, spent = 0 } = {}) {
    const { match: previous, men, trying: tried } = latest.current;
    if (next.id === previous.id && next.version < previous.version) return;   // overtaken by a newer answer
    const before = tried ? afterMove(men, tried) : men;
    show({ match: next, men: arrange(before, next.position.fen), trying: null });
    // Pausing or resuming makes no move, so whatever is playing carries on.
    if (animate && lastSeq(next) === lastSeq(previous)) return;
    const frames = animate ? playReply(previous, next, { before, spent, still: prefersReducedMotion() }) : [];
    if (frames.length) play(frames);
    else stop();
  }

  // One request from the user at a time, however fast the clicks come.
  function run(kind, request, done = adopt) {
    const attempt = async () => {
      if (sending.current) return;
      sending.current = true;
      setPending(kind);
      setFailure(null);
      setNotice("");
      try {
        const answer = await request();
        if (live.current) done(answer);
      } catch (error) {
        if (!live.current) return;
        show({ trying: null });
        if (error.match) {
          adopt(error.match, { animate: false });
          setNotice(conflictNotice(error));
        } else {
          setFailure({ text: gameFailure(error), retry: attempt });
        }
      } finally {
        sending.current = false;
        if (live.current) setPending(null);
      }
    };
    return attempt();
  }

  // Separate from `run`, so the user can still pause, resign or leave while the companion thinks.
  async function askCompanion() {
    const { id, version } = latest.current.match;
    const started = Date.now();
    setFailure(null);
    try {
      const next = await companionMove(accountId, id, version);
      if (live.current) adopt(next, { spent: Date.now() - started });
    } catch (error) {
      if (!live.current) return;
      if (error.match) adopt(error.match, { animate: false });
      else if (latest.current.match.version === version) setFailure({ text: gameFailure(error), retry: askCompanion });
    }
  }

  // A retry resends the same action_id, so the server plays it only once.
  function act(kind, action) {
    const body = { action, version: match.version, action_id: crypto.randomUUID() };
    run(kind, () => playMove(accountId, match.id, body));
  }

  function movePiece(options) {
    if (!yourTurn || sending.current) return;
    if (options.length > 1) {      // a pawn reaching the far side, with a choice of pieces
      setDialog({ kind: "promote", options });
      return;
    }
    const [move] = options;
    setDialog(null);
    show({ trying: move });
    audio.chime(TONES[moveSound(move)]);
    act("move", { uci: move.uci });
  }

  function offerDraw() {
    setDialog(null);
    act("draw", { type: "offer_draw" });
  }

  function claimDraw(uci) {
    setDialog(null);
    act("draw", { type: "claim_draw", ...(uci && { uci }) });
  }

  // Resigning counts whoever's turn it is, even if the companion moved just before the request arrived.
  function resign() {
    setDialog(null);
    const { id, version } = match;
    const body = { action: { type: "resign" }, version, action_id: crypto.randomUUID() };
    run("resign", () => playMove(accountId, id, body).catch(error => {
      if (error.code !== "version_conflict" || error.match?.status !== "active") throw error;
      return playMove(accountId, id, { ...body, version: error.match.version });
    }));
  }

  function setStatus(action) {
    setDialog(null);
    run(action, () => changeMatch(accountId, match.id, action), next => adopt(next, { animate: next.status !== "abandoned" }));
  }

  function restart() {
    setDialog(null);
    stop();
    const body = { request_id: crypto.randomUUID() };
    run("restart", () => restartMatch(accountId, match.id, body), next => onOpenMatch(next.id, next, { replace: true }));
  }

  // While the companion seems to be thinking, everything on screen is as it was before its move.
  const shown = scene?.match ?? match;
  const men = trying ? afterMove(table.men, trying) : scene?.men ?? table.men;
  const taken = trying?.captured?.square;
  const leaving = taken ? table.men.filter(man => man.square === taken) : scene?.leaving;
  const companionsTurn = match.status === "active" && match.turn === "companion";
  const thinking = Boolean(trying || scene?.match || (companionsTurn && !scene && !failure));
  const turn = paused || over ? null : thinking || scene ? "companion" : match.turn;
  const lastStep = shown.moves.at(-1);
  const lastText = lastStep ? stepText(lastStep, name) : "";
  const status = paused || !(thinking || scene) ? tableStatus(match, name)
    : { title: thinking ? `${name} ${manner(match.companion).thinking}` : lastText, detail: "" };
  // What a screen reader announces: what each player did, without the in-between.
  const announcement = [lastText, (yourTurn || paused) && `${status.title}. ${status.detail}`].filter(Boolean).join(" ");
  const claims = yourTurn ? match.legal_moves.filter(move => move.claim) : NO_MOVES;
  const canClaim = yourTurn && Boolean(match.position.claim || claims.length);
  const seat = side => <ChessSeat colour={side} position={shown.position} active={turn === (side === colour ? "human" : "companion")}
    {...(side === colour ? { name: profileName, you: true } : { name, image: companion?.image })}/>;

  return <div ref={page} className="ludo-page chess-page" data-status={match.status}>
    <header className="ludo-preview-heading">
      <div>
        <button className="game-back text-button" onClick={onExit}><Icon name="back" size={17}/>Back to games</button>
        <div className="ludo-preview-title"><h1>Chess</h1><span className="game-tag">{level}</span></div>
        <p>With {name}. Every move is saved.</p>
      </div>
      <div className="game-table-tools" role="group" aria-label="Match controls">
        {!over && !paused && <button onClick={() => setStatus("pause")} disabled={locked}><Icon name="pause" size={17}/>Pause</button>}
        {paused && <button onClick={() => setStatus("resume")} disabled={locked}><Icon name="play" size={17}/>Resume</button>}
        {!over && <button onClick={() => setDialog({ kind: "restart" })} disabled={locked}><Icon name="restart" size={17}/>Restart</button>}
        {!over && !paused && <button onClick={() => setDialog({ kind: "resign" })} disabled={locked}><Icon name="flag" size={17}/>Resign</button>}
        {!over && <>
          <button onClick={() => setDialog({ kind: "abandon" })} disabled={locked}><Icon name="close" size={17}/>End match</button>
          <label className="game-speed">Speed<select value={speed} onChange={event => onSpeed(event.target.value)}>
            {Object.entries(SPEEDS).map(([key, { label }]) => <option key={key} value={key}>{label}</option>)}
          </select></label>
        </>}
        <button onClick={() => setDialog({ kind: "sound" })} aria-label="Sound and voice settings"><Icon name="settings" size={17}/>Sound</button>
      </div>
    </header>
    <GameTable boardTitle="Chess board" board={<>
      {seat(colour === "white" ? "black" : "white")}
      {over
        ? <ChessResult match={match} name={name} busy={Boolean(pending)} onRematch={restart} onExit={onExit}
          onSave={() => run("pgn", () => getPgn(accountId, match.id), saveFile)}/>
        : <div className={`ludo-turn chess-seat-${turn === "human" ? colour : markerOf(match, "companion")}`}>
          <div className="ludo-turn-status" aria-hidden="true">
            <p className="game-dice-status"><i/>{status.title}</p>
            {status.detail && <p>{status.detail}</p>}
          </div>
          <p className="sr-only" role="status">{announcement}</p>
          {scene && <button className="text-button" onClick={stop}>Skip animation</button>}
          {canClaim && <button className="button soft" onClick={() => setDialog({ kind: "claim" })}>Claim draw</button>}
          {yourTurn && !canClaim && match.position.draw_offer
            && <button className="text-button" onClick={() => setDialog({ kind: "offer" })}>Offer draw</button>}
        </div>}
      <GameNotices notice={notice} failure={failure} busy={Boolean(pending)}/>
      <div className="ludo-stage" data-paused={paused || undefined}>
        <ChessBoard colour={colour} men={men} legal={yourTurn ? match.legal_moves : NO_MOVES} last={trying ?? lastMove(shown)}
          picked={scene?.picked} checked={trying ? null : kingInCheck(shown.position)} leaving={leaving}
          slide={scene?.stage === "slide" && chessFrameTime(scene, speed)} onMove={movePiece}/>
        {paused && <div className="ttt-paused">
          <p>Paused</p>
          <button className="button primary game-primary" onClick={() => setStatus("resume")} disabled={Boolean(pending)}><Icon name="play" size={16}/>Resume</button>
        </div>}
        <GameLog lines={shown.moves.slice(-LOG_LINES).map(step => ({ seq: step.seq, text: stepText(step, name) }))}/>
      </div>
      {seat(colour)}
      <ChessMoves san={shown.position.san}/>
    </>} conversation={<TableTalk tall name={name} image={companion?.image} entries={talk.entries} chat={match.chat}
      sending={talk.sending} onSend={text => talk.say(text)} onRetry={entry => talk.say(entry.text, entry)}/>}/>
    {dialog?.kind === "sound" && <GameSoundSettings audio={audio} onClose={() => setDialog(null)}/>}
    {dialog && <ChessDialogs dialog={dialog} name={name} colour={colour} claim={match.position.claim} claims={claims} onClose={() => setDialog(null)}
      onPromote={movePiece} onResign={resign} onOffer={offerDraw} onClaim={claimDraw} onRestart={restart} onAbandon={() => setStatus("abandon")}/>}
  </div>;
}
