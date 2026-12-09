import { useEffect, useRef, useState } from "react";
import { changeMatch, companionMove, getMatch, playMove, restartMatch, sendTableChat } from "../../../api/client";
import { boardWithout, companionReply, conflictNotice, gameFailure, headline, levelLabel, markerOf, resultText,
  talkHistory, THINKING_MS } from "../../../lib/games/tictactoe";
import Dialog from "../../Dialog";
import { Icon, Portrait } from "../../Ui";
import GameTable from "../GameTable";
import TableTalk from "./TableTalk";
import TicTacToeBoard from "./TicTacToeBoard";

function prefersReducedMotion() {
  return Boolean(window.matchMedia?.("(prefers-reduced-motion: reduce)").matches);
}

// The server's match is the only game state. `staged` only delays showing the
// companion's reply for a moment; it never changes what the server returned.
export default function TicTacToeMatch({ accountId, matchId, initial, companions, levels, profileName, onExit, onOpenMatch }) {
  const [match, setMatch] = useState(initial?.id === matchId ? initial : null);
  const [loadError, setLoadError] = useState("");
  const [reload, setReload] = useState(0);
  const [pending, setPending] = useState(null);
  const [staged, setStaged] = useState(null);
  const [notice, setNotice] = useState("");
  const [failure, setFailure] = useState(null);
  const [confirm, setConfirm] = useState(null);
  const [talk, setTalk] = useState([]);
  const [chatting, setChatting] = useState(false);
  const live = useRef(true);
  const controllers = useRef(new Set());
  const revealTimer = useRef(null);
  const shownReaction = useRef(0);
  const companionTurnAsked = useRef(0);
  const companion = companions.find(item => item.key === match?.companion);
  const name = companion?.name ?? "Your companion";

  useEffect(() => {
    live.current = true;
    const active = controllers.current;
    return () => {
      live.current = false;
      for (const controller of active) controller.abort();
      clearTimeout(revealTimer.current);
    };
  }, []);

  useEffect(() => {
    if (match?.id === matchId) return undefined;
    const controller = new AbortController();
    setLoadError("");
    getMatch(accountId, matchId, controller.signal).then(next => {
      if (live.current) setMatch(next);
    }).catch(error => {
      if (live.current && error.name !== "AbortError") setLoadError(gameFailure(error));
    });
    return () => controller.abort();
    // Loaded once per id (or on "Try again"); after that the match changes only through requests on this page.
  }, [accountId, matchId, reload]);

  // Show each new reaction once, after any staged reply has appeared.
  const reaction = match?.reaction;
  useEffect(() => {
    if (!reaction || staged || reaction.version <= shownReaction.current) return;
    shownReaction.current = reaction.version;
    setTalk(entries => [...entries, { id: `reaction-${match.id}-${reaction.version}`, from: "companion", text: reaction.text }]);
  }, [reaction, staged, match?.id]);

  // When it is the companion's turn (it opens, or the page reopened mid-turn), ask the server to move.
  useEffect(() => {
    if (!match || pending || failure || match.status !== "active" || match.turn !== "companion") return;
    if (companionTurnAsked.current === match.version) return;
    companionTurnAsked.current = match.version;
    const version = match.version;
    run("companion", signal => companionMove(accountId, match.id, version, signal));
  }, [match?.version, match?.status, match?.turn, pending, failure]);

  async function call(request) {
    const controller = new AbortController();
    controllers.current.add(controller);
    try {
      return await request(controller.signal);
    } finally {
      controllers.current.delete(controller);
    }
  }

  function adopt(next, before, animate) {
    if (!live.current) return;
    clearTimeout(revealTimer.current);
    const reply = animate && before ? companionReply(before, next) : null;
    if (reply != null && !prefersReducedMotion()) {
      setStaged(boardWithout(next.position.board, reply));
      revealTimer.current = setTimeout(() => { if (live.current) setStaged(null); }, THINKING_MS);
    } else {
      setStaged(null);
    }
    setMatch(next);
  }

  function fail(error, retry, before) {
    if (!live.current || error?.name === "AbortError") return;
    if (error.match) {
      adopt(error.match, before, false);
      setNotice(conflictNotice(error));
    } else {
      setFailure({ text: gameFailure(error), retry });
    }
  }

  async function run(kind, request, { cell, animate = true } = {}) {
    const before = match;
    const attempt = async () => {
      setPending({ kind, cell });
      setFailure(null);
      setNotice("");
      try {
        adopt(await call(request), before, animate);
      } catch (error) {
        fail(error, attempt, before);
      } finally {
        if (live.current) setPending(null);
      }
    };
    return attempt();
  }

  function play(cell) {
    if (!match || pending || staged || match.status !== "active" || match.turn !== "human"
      || !match.legal_moves.includes(cell)) return;
    // A retry resends the same action_id, so the server applies the move only once.
    const body = { action: { cell }, version: match.version, action_id: crypto.randomUUID() };
    run("move", signal => playMove(accountId, match.id, body, signal), { cell });
  }

  function setStatus(action) {
    setConfirm(null);
    run(action, signal => changeMatch(accountId, match.id, action, signal), { animate: false });
  }

  function restart() {
    setConfirm(null);
    const body = { request_id: crypto.randomUUID() };
    const before = match;
    const attempt = async () => {
      setPending({ kind: "restart" });
      setFailure(null);
      setNotice("");
      try {
        const next = await call(signal => restartMatch(accountId, before.id, body, signal));
        if (live.current) onOpenMatch(next.id, next, { replace: true });
      } catch (error) {
        fail(error, attempt, before);
      } finally {
        if (live.current) setPending(null);
      }
    };
    attempt();
  }

  async function say(text, retryOf) {
    if (!match || chatting) return;
    const entry = retryOf ?? { id: crypto.randomUUID(), from: "you", text, turnId: crypto.randomUUID() };
    const history = talkHistory(talk.filter(item => item.id !== entry.id));
    setTalk(entries => retryOf
      ? entries.map(item => item.id === entry.id ? { ...item, status: "sending", error: null } : item)
      : [...entries, { ...entry, status: "sending" }]);
    setChatting(true);
    try {
      const reply = await call(signal => sendTableChat(accountId, match.id,
        { message: entry.text, turn_id: entry.turnId, history }, signal));
      if (!live.current) return;
      setTalk(entries => [...entries.map(item => item.id === entry.id ? { ...item, status: undefined } : item),
        ...(reply.ai_notice ? [{ id: crypto.randomUUID(), from: "notice", text: reply.ai_notice }] : []),
        { id: crypto.randomUUID(), from: "companion", text: reply.reply, crisis: reply.crisis }]);
      setMatch(current => current && { ...current, chat: { ...current.chat, remaining: reply.remaining } });
    } catch (error) {
      if (!live.current || error?.name === "AbortError") return;
      setTalk(entries => entries.map(item => item.id === entry.id
        ? { ...item, status: "failed", error: gameFailure(error) } : item));
    } finally {
      if (live.current) setChatting(false);
    }
  }

  if (!match) {
    return <div className="ttt-page">
      <button className="game-back text-button" onClick={onExit}><Icon name="back" size={17}/>Back to games</button>
      {loadError
        ? <div className="ttt-load" role="alert"><p>{loadError}</p>
          <button className="button soft" onClick={() => setReload(value => value + 1)}>Try again</button></div>
        : <p className="ttt-load" role="status">Loading your match…</p>}
    </div>;
  }

  const busy = Boolean(pending || staged);
  const unfinished = match.status === "active" || match.status === "paused";
  const finished = match.status === "completed" && !staged;
  const human = markerOf(match, "human");
  const theirs = markerOf(match, "companion");
  const thinking = Boolean(staged) || pending?.kind === "move" || pending?.kind === "companion";
  const result = finished ? resultText(match.outcome, name) : null;
  const turn = thinking ? "companion" : match.status === "active" ? match.turn : null;

  return <div className="ttt-page" data-status={match.status}>
    <header className="ludo-preview-heading ttt-heading">
      <div>
        <button className="game-back text-button" onClick={onExit}><Icon name="back" size={17}/>Back to games</button>
        <div className="ludo-preview-title"><h1>Tic-Tac-Toe</h1><span className="game-tag">{levelLabel(levels, match.difficulty)}</span></div>
        <p>With {name}. Every move is saved, so you can leave and come back.</p>
      </div>
      {unfinished && <div className="game-table-tools" role="group" aria-label="Match controls">
        {match.status === "active"
          ? <button onClick={() => setStatus("pause")} disabled={busy}><Icon name="pause" size={17}/>Pause</button>
          : <button onClick={() => setStatus("resume")} disabled={busy}><Icon name="play" size={17}/>Resume</button>}
        <button onClick={() => setConfirm("restart")} disabled={busy}><Icon name="restart" size={17}/>Restart</button>
        <button onClick={() => setConfirm("abandon")} disabled={busy}><Icon name="close" size={17}/>End match</button>
      </div>}
    </header>
    <GameTable boardTitle="Tic-Tac-Toe board" board={<>
      <ul className="table-seats ttt-seats" aria-label="Players">
        <li className={`table-seat ttt-seat-${human?.toLowerCase()}`} aria-current={turn === "human" ? "true" : undefined}>
          <span className="table-seat-avatar"><Icon name="user" size={19}/></span>
          <div className="table-seat-name"><strong>{profileName}</strong><span><i/>You · {human}</span></div>
          {turn === "human" && <span className="table-turn-tag">Your turn</span>}
        </li>
        <li className={`table-seat ttt-seat-${theirs?.toLowerCase()}`} aria-current={turn === "companion" ? "true" : undefined}>
          {companion?.image ? <Portrait image={companion.image}/> : <span className="table-seat-avatar"><Icon name="user" size={19}/></span>}
          <div className="table-seat-name"><strong>{name}</strong><span><i/>{theirs}</span></div>
          {turn === "companion" && <span className="table-turn-tag">{thinking ? "Thinking" : "On turn"}</span>}
        </li>
      </ul>
      <div className="ttt-board-frame" data-paused={match.status === "paused" || undefined}>
        <TicTacToeBoard board={staged ?? match.position.board} winning={finished ? match.winning_cells : null}
          playable={match.status === "active" && match.turn === "human" && !busy}
          pendingCell={pending?.kind === "move" ? pending.cell : null} pendingMark={human} onPlay={play}/>
        {match.status === "paused" && <div className="ttt-paused">
          <p>Paused</p>
          <button className="button primary game-primary" onClick={() => setStatus("resume")} disabled={busy}><Icon name="play" size={16}/>Resume</button>
        </div>}
      </div>
    </>} controls={<section className="game-dice-panel ttt-status" aria-labelledby="ttt-status-title">
      <div className="game-panel-heading"><h2 id="ttt-status-title">{finished ? "Result" : "This round"}</h2></div>
      <p className="ttt-headline" role="status">{headline(match, name, { thinking })}</p>
      {notice && <p className="ttt-notice">{notice}</p>}
      {failure && <div className="ttt-failure" role="alert"><p>{failure.text}</p>
        <button className="text-button" onClick={failure.retry} disabled={Boolean(pending)}>Try again</button></div>}
      {result && <div className="ttt-result">
        <span className="game-result-trophy"><Icon name={match.outcome === "draw" ? "people" : "trophy"} size={24}/></span>
        <strong>{result.title}</strong><p>{result.detail}</p>
        <div className="game-result-actions">
          <button className="button primary game-primary" onClick={restart} disabled={busy}>Rematch</button>
          <button className="button soft" onClick={onExit}>Back to games</button>
        </div>
      </div>}
      {match.status === "abandoned" && <div className="ttt-result">
        <strong>Match ended early</strong><p>Matches that end early don’t count as a win or a loss.</p>
        <div className="game-result-actions">
          <button className="button primary game-primary" onClick={restart} disabled={busy}>Play again</button>
          <button className="button soft" onClick={onExit}>Back to games</button>
        </div>
      </div>}
      {unfinished && !failure && <p className="ttt-hint">{match.status === "paused"
        ? "Resume when you’re ready. The board is saved."
        : `Three ${human}s in a row wins. Use the arrow keys to move between squares.`}</p>}
    </section>} conversation={<TableTalk name={name} image={companion?.image} entries={talk} chat={match.chat}
      sending={chatting} onSend={text => say(text)} onRetry={entry => say(entry.text, entry)}/>}/>
    {confirm === "restart" && <Dialog title="Start over?" onClose={() => setConfirm(null)} className="game-preview-dialog">
      <p>This match will end without a result, and a new one starts with {name}.</p>
      <div className="game-result-actions">
        <button className="button soft" onClick={() => setConfirm(null)}>Keep playing</button>
        <button className="button primary game-primary" onClick={restart}>Start over</button>
      </div>
    </Dialog>}
    {confirm === "abandon" && <Dialog title="End this match?" onClose={() => setConfirm(null)} className="game-preview-dialog">
      <p>It won’t count as a win or a loss.</p>
      <div className="game-result-actions">
        <button className="button soft" onClick={() => setConfirm(null)}>Keep playing</button>
        <button className="button primary game-primary" onClick={() => setStatus("abandon")}>End match</button>
      </div>
    </Dialog>}
  </div>;
}
