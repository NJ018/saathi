import { useEffect, useRef } from "react";
import { Icon, Portrait } from "../Ui";

export default function GameConversation({ players, messages, reactions, onReaction }) {
  const log = useRef(null);
  useEffect(() => {
    if (log.current) log.current.scrollTop = log.current.scrollHeight;
  }, [messages]);

  return <section className="game-conversation" aria-labelledby="table-chat-title">
    <div className="game-panel-heading"><h2 id="table-chat-title">Table chat</h2><span className="game-tag">Scripted preview</span></div>
    <div ref={log} className="game-conversation-log" role="log" aria-label="Companion commentary" tabIndex={0}>
      {messages.map(message => {
        const speaker = players.find(player => player.key === message.speaker);
        return <div className={`game-table-message${speaker?.key === "you" ? " game-table-message-you" : ""}`} key={message.id}>
          {speaker?.image ? <Portrait image={speaker.image}/> : <span className="table-message-avatar"><Icon name="user" size={15}/></span>}
          <div><strong>{speaker?.key === "you" ? "You" : speaker?.name ?? "Table host"}</strong><p>{message.text}</p></div>
        </div>;
      })}
    </div>
    <div className="game-reactions" aria-label="Quick reactions" role="group">
      {reactions.map(reaction => <button key={reaction.id} onClick={() => onReaction(reaction)} title={reaction.label}>
        <span aria-hidden="true">{reaction.emoji}</span><span>{reaction.label}</span>
      </button>)}
    </div>
  </section>;
}
