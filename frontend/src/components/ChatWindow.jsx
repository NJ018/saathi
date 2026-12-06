import { useState } from "react";
import { sendText, sendVoice } from "../api/client.js";
import MessageBubble from "./MessageBubble.jsx";
import VoiceRecorder from "./VoiceRecorder.jsx";

export default function ChatWindow({ userId, persona, isAdult, onBack }) {
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);

  const base = { user_id: userId, persona: persona.key, is_adult: isAdult };

  function addBotReply(res) {
    setMessages((prev) => [
      ...prev,
      ...(res.ai_notice ? [{ from: "system", text: res.ai_notice }] : []),
      { from: "bot", text: res.reply, audio: res.audio_b64, crisis: res.crisis },
    ]);
  }

  async function run(request, userBubble) {
    setBusy(true);
    if (userBubble) setMessages((prev) => [...prev, userBubble]);
    try {
      const res = await request();
      if (res.transcript) {
        setMessages((prev) => [...prev, { from: "me", text: res.transcript, voice: true }]);
      }
      addBotReply(res);
    } catch (e) {
      setMessages((prev) => [...prev, { from: "system", text: e.message }]);
    } finally {
      setBusy(false);
    }
  }

  function submit(e) {
    e.preventDefault();
    const text = input.trim();
    if (!text || busy) return;
    setInput("");
    run(() => sendText({ ...base, message: text }), { from: "me", text });
  }

  return (
    <div className="chat">
      <header>
        <button className="link" onClick={onBack}>←</button>
        <strong>{persona.label}</strong>
        <span className="muted">AI</span>
      </header>

      <div className="messages">
        {messages.map((m, i) => <MessageBubble key={i} message={m} />)}
        {busy && <p className="muted typing">typing…</p>}
      </div>

      <form onSubmit={submit}>
        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Type a message"
        />
        <VoiceRecorder disabled={busy} onRecorded={(blob) => run(() => sendVoice(blob, base))} />
        <button disabled={busy || !input.trim()}>Send</button>
      </form>
    </div>
  );
}
