import { useEffect, useReducer, useRef, useState } from "react";
import { createLudoPreview, ludoPreviewReducer, makeLudoPlayers, quickReactions } from "../../../lib/games/ludoPreview";
import Dialog from "../../Dialog";
import { Icon } from "../../Ui";
import GameConversation from "../GameConversation";
import GameDice from "../GameDice";
import { GameResultPreview, GameSoundSettings } from "../GamePreviewDialogs";
import GameTable, { TableSeats } from "../GameTable";
import usePreviewAudio from "../usePreviewAudio";
import LudoBoard from "./LudoBoard";

export default function LudoPreview({ match, companions, profileName, setupOpen, onEdit, onBack }) {
  const lineup = match.keys.map(key => companions.find(companion => companion.key === key)).filter(Boolean);
  const players = makeLudoPlayers(profileName, lineup);
  const [state, dispatch] = useReducer(ludoPreviewReducer, players, createLudoPreview);
  const [dialog, setDialog] = useState(null);
  const lastSpoken = useRef(state.conversation[0]);
  const audio = usePreviewAudio();
  const active = players[state.turn] ?? players[0];
  const latestMessage = state.conversation.at(-1);
  const interrupted = Boolean(dialog || setupOpen);

  useEffect(() => {
    if (state.phase !== "rolling" || interrupted) return;
    const reduceMotion = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    const timer = window.setTimeout(() => dispatch({ type: "reveal" }), reduceMotion ? 90 : 450);
    return () => window.clearTimeout(timer);
  }, [state.phase, interrupted]);

  useEffect(() => {
    if (latestMessage === lastSpoken.current) return;
    lastSpoken.current = latestMessage;
    if (latestMessage.id > 0) audio.speak(latestMessage.text);
  }, [latestMessage, audio.speak]);

  function restart() {
    audio.stopVoice();
    dispatch({ type: "restart", players });
    setDialog(null);
  }

  function showDialog(next) {
    audio.stopVoice();
    setDialog(next);
  }

  function roll() {
    if (interrupted || state.phase !== "ready") return;
    audio.chime(500);
    dispatch({ type: "roll" });
  }

  function move() {
    if (interrupted || state.phase !== "move") return;
    audio.chime(330);
    dispatch({ type: "move", players });
  }

  return <div className="ludo-preview" data-paused={interrupted || undefined}>
    <header className="ludo-preview-heading">
      <div>
        <button className="game-back text-button" onClick={onBack}><Icon name="back" size={17}/>Back to games</button>
        <div className="ludo-preview-title"><h1>Ludo</h1><span className="game-tag">Match preview</span></div>
        <p>Scripted rolls, moves, and table chat with your companions.</p>
      </div>
      <div className="game-table-tools" role="group" aria-label="Match controls">
        <button onClick={() => { audio.stopVoice(); onEdit(); }}><Icon name="people" size={17}/>Change setup</button>
        <button onClick={() => showDialog("settings")} aria-label="Sound and voice settings"><Icon name="settings" size={17}/>Sound</button>
        <button onClick={() => showDialog("pause")}><Icon name="pause" size={17}/>Pause</button>
        <button onClick={restart}><Icon name="restart" size={17}/>Restart</button>
      </div>
    </header>
    <GameTable board={<>
      <TableSeats colours={["red", "green"]} players={players} active={active.key}/>
      <LudoBoard players={players} steps={state.steps} movingColour={!interrupted && state.phase === "move" ? active.colour : undefined}
        lastMove={state.lastMove} onMove={move}/>
      <div className="table-seats-bottom"><TableSeats colours={["blue", "yellow"]} players={players} active={active.key}/></div>
    </>} controls={<GameDice face={state.face} phase={state.phase} player={active} onRoll={roll} onMove={move} onResult={() => showDialog("result")}/>}
      conversation={<GameConversation players={players} messages={state.conversation} reactions={quickReactions}
        onReaction={reaction => dispatch({ type: "react", reaction, players })}/>}/>
    {dialog === "settings" && <GameSoundSettings audio={audio} onClose={() => setDialog(null)}/>}
    {dialog === "pause" && <Dialog title="Preview paused" onClose={() => setDialog(null)} className="game-preview-dialog">
      <p>Your table will be here when you’re ready.</p>
      <button className="button primary game-primary" onClick={() => setDialog(null)}><Icon name="play" size={16}/>Resume preview</button>
    </Dialog>}
    {dialog === "result" && <GameResultPreview winner={players[1] ?? players[0]} onClose={() => setDialog(null)} onRestart={restart} onExit={onBack}/>}
  </div>;
}
