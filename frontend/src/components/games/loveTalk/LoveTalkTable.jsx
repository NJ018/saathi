import { useEffect, useRef, useState } from "react";
import { LOVE_TALK_PACE, opener, scenario } from "../../../lib/games/loveTalk";
import { Icon, Portrait } from "../../Ui";
import GameTable from "../GameTable";

const MESSAGE_CHARS = 500;
const QUESTION_CHARS = 200;

// The gameplay screen as a preview, on Ludo's table like Would You Rather: the question and
// everything that moves it on to the left, a private conversation to the right. All state is
// local and every partner line is a written sample; nothing is fetched, sent or saved.
export default function LoveTalkTable({ mode, partner, profileName, heading, onModes, onExit }) {
  const name = partner.name;
  const ids = useRef(0);
  const line = fields => ({ id: ++ids.current, ...fields });
  const [round, setRound] = useState({ number: 1, own: null });
  const [phase, setPhase] = useState("choosing");   // choosing → thinking → revealed
  const [mine, setMine] = useState(null);
  const [lines, setLines] = useState(() => [line({ kind: "partner", text: opener(partner.key) }),
    line({ kind: "question", round: 1, text: scenario(mode, 1).text })]);
  const [draft, setDraft] = useState("");
  const [asking, setAsking] = useState(false);
  const [own, setOwn] = useState("");
  const [ownError, setOwnError] = useState("");
  const log = useRef(null);
  const atEnd = useRef(true);
  const current = scenario(mode, round.number, round.own);
  const theirs = current.pick(partner.key);

  // The partner "thinks" for a moment, then both answers show together, as they would in a game.
  useEffect(() => {
    if (phase !== "thinking") return undefined;
    const timer = setTimeout(() => {
      setPhase("revealed");
      setLines(shown => [...shown, line({ kind: "you", text: mode.options[mine], tag: "Your answer" }),
        line({ kind: "partner", text: current.line(partner.key), tag: mode.options[theirs] })]);
    }, LOVE_TALK_PACE.reveal);
    return () => clearTimeout(timer);
  }, [phase]);

  useEffect(() => {
    if (atEnd.current && log.current) log.current.scrollTop = log.current.scrollHeight;
  }, [lines, phase]);

  function nextRound(own = null, note = null) {
    const number = round.number + 1;
    setRound({ number, own });
    setPhase("choosing");
    setMine(null);
    setLines(shown => [...shown, ...(note ? [line({ kind: "note", text: note })] : []),
      line({ kind: "question", round: number, text: scenario(mode, number, own).text, own: Boolean(own) })]);
  }

  function choose(index) {
    if (phase !== "choosing") return;
    setMine(index);
    setPhase("thinking");
  }

  function askOwn(event) {
    event.preventDefault();
    const text = own.trim();
    if (!text) { setOwnError("Write a question first."); return; }
    setAsking(false);
    setOwn("");
    setOwnError("");
    nextRound(text);
  }

  function say(event) {
    event.preventDefault();
    const text = draft.trim();
    if (!text) return;
    atEnd.current = true;
    setLines(shown => [...shown, line({ kind: "you", text })]);
    setDraft("");
  }

  const status = phase === "choosing" ? { title: "Your turn to choose", detail: `${name} answers once you’ve picked.` }
    : phase === "thinking" ? { title: `${name} is thinking…`, detail: "Both answers show together." }
      : { title: "Both answers are in",
        detail: mine === theirs ? `You and ${name} both said ${mode.options[mine]}. Talk it over, then move on when you’re ready.`
          : `You said ${mode.options[mine]}, and ${name} said ${mode.options[theirs]}. Talk it over, then move on when you’re ready.` };
  const partnerNote = { choosing: "Waiting for you", thinking: "Thinking…", revealed: "Answered" }[phase];

  return <div className="love-talk love-talk-page tod-page ludo-page">
    <header className="ludo-preview-heading">
      <div>
        <button className="game-back text-button" onClick={onExit}><Icon name="back" size={17}/>Back to games</button>
        <div className="ludo-preview-title"><h1 ref={heading} tabIndex={-1}>Love Talk</h1><span className="game-tag">Preview</span></div>
        <p>{mode.name}, with {name}. No scores and no winners, just the two of you comparing notes.</p>
      </div>
      <div className="game-table-tools" role="group" aria-label="Game controls">
        <button onClick={onModes}><Icon name="layers" size={17}/>Change mode</button>
      </div>
    </header>

    <GameTable boardTitle="Love Talk table" board={<>
      <ul className="tod-seats" aria-label="Players">
        <li className="tod-seat">
          <span className="table-seat-avatar"><Icon name="user" size={19}/></span>
          <span className="tod-seat-name"><strong>{profileName || "You"}<span className="sr-only"> (you)</span></strong><small>You</small></span>
        </li>
        <li className="tod-seat" data-speaking={phase === "thinking" || undefined}>
          <Portrait image={partner.image}/>
          <span className="tod-seat-name"><strong>{name}</strong><small>{partnerNote}</small></span>
        </li>
      </ul>

      <section className="tod-stage love-talk-stage" aria-labelledby="love-talk-status">
        <div className="tod-status">
          <h2 id="love-talk-status">{status.title}</h2>
          <p role="status">{status.detail}</p>
        </div>

        <div className="wyr-card love-talk-card" data-mode={mode.key}>
          <p className="wyr-card-meta">
            <span>{mode.name}</span>
            <span>Round {round.number}</span>
            <span>{current.own ? "Your question" : "Sample question"}</span>
          </p>
          <h3 className="wyr-question" id="love-talk-question">{current.text}</h3>
          <ul className="love-talk-options" data-count={mode.options.length} aria-labelledby="love-talk-question">
            {mode.options.map((option, index) => {
              const yours = mine === index;
              const partners = phase === "revealed" && theirs === index;
              return <li key={option}>
                <button type="button" className="love-talk-option" aria-pressed={yours} data-partner={partners || undefined}
                  disabled={phase !== "choosing"} onClick={() => choose(index)}>
                  <span>{option}</span>
                  {(yours || partners) && <span className="love-talk-picks">
                    {yours && <span className="love-talk-pick"><span className="table-seat-avatar"><Icon name="user" size={11}/></span>You</span>}
                    {partners && <span className="love-talk-pick"><Portrait image={partner.image}/>{name}</span>}
                  </span>}
                </button>
              </li>;
            })}
          </ul>
          {phase === "thinking" && <p className="love-talk-thinking"><Portrait image={partner.image}/>{name} is choosing
            <span className="love-talk-dots" aria-hidden="true"><i/><i/><i/></span></p>}
          {phase === "revealed" && <p className="love-talk-reveal-note"><Icon name="info" size={14}/>
            {name}’s answer is a written sample for this preview.</p>}
        </div>

        <div className="tod-actions love-talk-actions">
          <button className="button primary game-primary" onClick={() => nextRound()} disabled={phase !== "revealed"}>
            Next question <Icon name="arrow" size={16}/></button>
          <button className="button soft" onClick={() => nextRound(null, "You skipped that one.")} disabled={phase === "revealed"}>Skip</button>
          {!asking && <button className="button soft" onClick={() => setAsking(true)}>Ask your own question</button>}
        </div>

        {asking && <form className="tod-composer wyr-ask" onSubmit={askOwn} noValidate>
          <fieldset>
            <legend>Ask your own question</legend>
            <label htmlFor="love-talk-own">Your question for {name}</label>
            <textarea id="love-talk-own" rows={2} value={own} maxLength={QUESTION_CHARS} aria-describedby="love-talk-own-hint"
              onChange={event => { setOwn(event.target.value); setOwnError(""); }}/>
            <p id="love-talk-own-hint" className="love-talk-hint">You’ll both answer with this mode’s choices: {mode.options.join(", ")}.</p>
            {ownError && <p className="game-picker-error" role="alert">{ownError}</p>}
            <div className="tod-actions">
              <button className="button primary game-primary" type="submit">Ask</button>
              <button className="button soft" type="button" onClick={() => { setAsking(false); setOwnError(""); }}>Cancel</button>
            </div>
          </fieldset>
        </form>}
      </section>
    </>} conversation={<section className="game-conversation ttt-talk game-conversation-tall love-talk-talk" aria-labelledby="love-talk-talk-title">
      <div className="game-panel-heading love-talk-talk-heading">
        <Portrait image={partner.image}/>
        <div><h2 id="love-talk-talk-title">{name}</h2><small>Just the two of you</small></div>
        <span className="game-tag">Sample lines</span>
      </div>
      <div ref={log} className="game-conversation-log love-talk-log" role="log" aria-label={`Conversation with ${name}`} tabIndex={0}
        onScroll={({ currentTarget: { scrollHeight, scrollTop, clientHeight } }) => { atEnd.current = scrollHeight - scrollTop - clientHeight < 40; }}>
        <p className="ttt-talk-notice love-talk-sample-note">{name}’s lines here are written samples for this preview, not replies from {name}.</p>
        {lines.map(item => item.kind === "question" ? <div key={item.id}>
          <p className="tod-divider"><span>Round {item.round}</span></p>
          <p className="love-talk-log-question">{item.own && <small>Your question</small>}{item.text}</p>
        </div>
          : item.kind === "note" ? <p key={item.id} className="tod-earlier">{item.text}</p>
            : <div key={item.id} className={`game-table-message tod-message${item.kind === "you" ? " game-table-message-you" : ""}`}>
              {item.kind === "you" ? <span className="table-message-avatar"><Icon name="user" size={15}/></span> : <Portrait image={partner.image}/>}
              <div>
                <strong>{item.kind === "you" ? "You" : name}{item.tag && <span className="tod-tag">{item.tag}</span>}
                  {item.kind === "partner" && <span className="love-talk-sample">Sample</span>}</strong>
                <p>{item.text}</p>
              </div>
            </div>)}
        {phase === "thinking" && <p className="ttt-talk-typing love-talk-typing">
          <span className="love-talk-dots" aria-hidden="true"><i/><i/><i/></span>{name} is typing…</p>}
      </div>
      <form className="ttt-talk-form wyr-say" onSubmit={say}>
        <label className="sr-only" htmlFor="love-talk-say">Message {name}</label>
        <textarea id="love-talk-say" rows={1} value={draft} maxLength={MESSAGE_CHARS} placeholder={`Say something to ${name}…`}
          onChange={event => setDraft(event.target.value)}/>
        <button className="button primary game-primary" type="submit" disabled={!draft.trim()}>Send</button>
      </form>
      <p className="ttt-talk-note">Preview: your messages stay on this screen, and {name} won’t reply yet.</p>
    </section>}/>
  </div>;
}
