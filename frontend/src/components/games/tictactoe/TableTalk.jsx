import { useEffect, useRef, useState } from "react";
import { Icon, Portrait } from "../../Ui";

// Reactions come from the server's local templates (free). Messages the user sends
// go to the companion model only when sent, and stay on this page.
export default function TableTalk({ name, image, entries, chat, sending, onSend, onRetry }) {
  const [draft, setDraft] = useState("");
  const log = useRef(null);
  const remaining = chat?.remaining ?? 0;

  useEffect(() => {
    if (log.current) log.current.scrollTop = log.current.scrollHeight;
  }, [entries, sending]);

  function submit(event) {
    event.preventDefault();
    const text = draft.trim();
    if (!text || sending || !remaining) return;
    onSend(text);
    setDraft("");
  }

  return <section className="game-conversation ttt-talk" aria-labelledby="ttt-talk-title">
    <div className="game-panel-heading">
      <h2 id="ttt-talk-title">Table talk</h2>
      {chat?.enabled && <span className="game-tag">{remaining} {remaining === 1 ? "message" : "messages"} left</span>}
    </div>
    <div ref={log} className="game-conversation-log" role="log" aria-label={`Table talk with ${name}`} tabIndex={0}>
      {!entries.length && <p className="ttt-talk-empty">{name} reacts here when something happens in the game.</p>}
      {entries.map(entry => entry.from === "notice"
        ? <p className="ttt-talk-notice" key={entry.id}>{entry.text}</p>
        : <div key={entry.id} className={`game-table-message${entry.from === "you" ? " game-table-message-you" : ""}${entry.crisis ? " ttt-talk-crisis" : ""}`}>
          {entry.from === "you" ? <span className="table-message-avatar"><Icon name="user" size={15}/></span> : <Portrait image={image}/>}
          <div>
            <strong>{entry.from === "you" ? "You" : name}</strong>
            <p>{entry.text}</p>
            {entry.status === "failed" && <p className="ttt-talk-failed" role="alert">{entry.error}{" "}
              <button type="button" className="text-button" disabled={sending} onClick={() => onRetry(entry)}>Retry</button></p>}
          </div>
        </div>)}
      {sending && <p className="ttt-talk-typing" role="status">{name} is typing…</p>}
    </div>
    {chat?.enabled
      ? <form className="ttt-talk-form" onSubmit={submit}>
        <input aria-label={`Message ${name}`} value={draft} maxLength={1000} disabled={!remaining}
          placeholder={remaining ? `Say something to ${name}` : "No messages left in this match"}
          onChange={event => setDraft(event.target.value)}/>
        <button className="button primary game-primary" type="submit" disabled={sending || !draft.trim() || !remaining}>Send</button>
      </form>
      : <p className="ttt-talk-note">Chat during games is turned off.</p>}
    {chat?.enabled && <p className="ttt-talk-note">Reactions are free. Messages you send count toward today’s chat limit and aren’t saved.</p>}
  </section>;
}
