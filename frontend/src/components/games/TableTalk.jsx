import { useEffect, useRef, useState } from "react";
import { EVERYONE } from "../../lib/games/tableTalk";
import { Icon, Portrait } from "../Ui";

// Reactions come from the server's local templates (free). Messages the user sends
// go to the companion model only when sent, and stay on this page.
// With several companions, `cast` lists them and `name` is the one being written to, or EVERYONE.
// They all read every message, and `typing` is the name of whoever is about to answer.
// A `tall` panel fills its column, and a new line doesn't pull it away from an older one being read.
export default function TableTalk({ tall = false, name, image, cast = [], onSpeakTo, entries, chat, sending, typing = name, onSend, onRetry, hint = null }) {
  const [draft, setDraft] = useState("");
  const log = useRef(null);
  const atEnd = useRef(true);
  const remaining = chat?.remaining ?? 0;
  const table = cast.length > 1;

  function speaker(entry) {
    return cast.find(companion => companion.key === entry.companion) ?? { name, image };
  }

  useEffect(() => {
    if (log.current && (atEnd.current || !tall)) log.current.scrollTop = log.current.scrollHeight;
  }, [entries, sending, tall]);

  function followed({ currentTarget: { scrollHeight, scrollTop, clientHeight } }) {
    atEnd.current = scrollHeight - scrollTop - clientHeight < 40;
  }

  function submit(event) {
    event.preventDefault();
    const text = draft.trim();
    if (!text || sending || !remaining) return;
    atEnd.current = true;
    onSend(text);
    setDraft("");
  }

  return <section className={`game-conversation ttt-talk${tall ? " game-conversation-tall" : ""}`} aria-labelledby="ttt-talk-title">
    <div className="game-panel-heading">
      <h2 id="ttt-talk-title">Table talk</h2>
    </div>
    <div ref={log} className="game-conversation-log" role="log" aria-label={table ? "Table talk" : `Table talk with ${name}`} tabIndex={0} onScroll={followed}>
      {!entries.length && <p className="ttt-talk-empty">{table ? "Your companions react" : `${name} reacts`} here when something happens in the game.</p>}
      {entries.map(entry => entry.from === "notice"
        ? <p className="ttt-talk-notice" key={entry.id}>{entry.text}</p>
        : <div key={entry.id} className={`game-table-message${entry.from === "you" ? " game-table-message-you" : ""}${entry.crisis ? " ttt-talk-crisis" : ""}`}>
          {entry.from === "you" ? <span className="table-message-avatar"><Icon name="user" size={15}/></span> : <Portrait image={speaker(entry).image}/>}
          <div>
            <strong>{entry.from !== "you" ? speaker(entry).name : table ? `You to ${entry.companion === EVERYONE ? EVERYONE : speaker(entry).name}` : "You"}</strong>
            <p>{entry.text}</p>
            {entry.status === "waiting" && <p className="ttt-talk-waiting">Sends when this question closes</p>}
            {entry.status === "failed" && <p className="ttt-talk-failed" role="alert">{entry.error}{" "}
              <button type="button" className="text-button" disabled={sending} onClick={() => onRetry(entry)}>Retry</button></p>}
          </div>
        </div>)}
      {sending && <p className="ttt-talk-typing" role="status">{typing} is typing…</p>}
    </div>
    {chat?.enabled && table && <fieldset className="table-talk-cast" disabled={sending}>
      <legend className="sr-only">Who to write to</legend>
      <label>
        <input className="sr-only" type="radio" name="table-talk-to" value={EVERYONE} checked={name === EVERYONE}
          onChange={() => onSpeakTo(EVERYONE)}/>
        <span className="table-talk-everyone"><Icon name="people" size={15}/>Everyone</span>
      </label>
      {cast.map(companion => <label key={companion.key}>
        <input className="sr-only" type="radio" name="table-talk-to" value={companion.key} checked={companion.name === name}
          onChange={() => onSpeakTo(companion.key)}/>
        <span><Portrait image={companion.image}/>{companion.name}</span>
      </label>)}
    </fieldset>}
    {chat?.enabled
      ? <form className="ttt-talk-form" onSubmit={submit}>
        <input aria-label={`Message ${name}`} value={draft} maxLength={1000} disabled={!remaining}
          placeholder={remaining ? `Say something to ${name}` : "Start a new match to keep chatting"}
          onChange={event => setDraft(event.target.value)}/>
        <button className="button primary game-primary" type="submit" disabled={sending || !draft.trim() || !remaining}>Send</button>
      </form>
      : <p className="ttt-talk-note">Chat during games is turned off.</p>}
    {chat?.enabled && hint && <p className="ttt-talk-note" role="status">{hint}</p>}
    {chat?.enabled && <p className="ttt-talk-note">{table && "Whoever you write to, everyone at the table can read it. "}Messages you send here aren’t saved.</p>}
  </section>;
}
