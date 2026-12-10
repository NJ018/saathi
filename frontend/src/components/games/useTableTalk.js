import { useEffect, useRef, useState } from "react";
import { sendTableChat } from "../../api/client";
import { gameFailure, talkHistory } from "../../lib/games/tictactoe";

// Table talk with one companion: what has been said so far, and sending a message. It lives only
// in this page, like everything said during a game.
export default function useTableTalk(accountId, matchId, onRemaining) {
  const [entries, setEntries] = useState([]);
  const [sending, setSending] = useState(false);
  const live = useRef(true);

  useEffect(() => {
    live.current = true;
    return () => { live.current = false; };
  }, []);

  async function say(text, retryOf) {
    if (sending) return;
    const entry = retryOf ?? { id: crypto.randomUUID(), from: "you", text, turnId: crypto.randomUUID() };
    const history = talkHistory(entries.filter(item => item.id !== entry.id));
    setEntries(current => retryOf
      ? current.map(item => item.id === entry.id ? { ...item, status: "sending", error: null } : item)
      : [...current, { ...entry, status: "sending" }]);
    setSending(true);
    try {
      const reply = await sendTableChat(accountId, matchId, { message: entry.text, turn_id: entry.turnId, history });
      if (!live.current) return;
      setEntries(current => [...current.map(item => item.id === entry.id ? { ...item, status: undefined } : item),
        ...(reply.ai_notice ? [{ id: crypto.randomUUID(), from: "notice", text: reply.ai_notice }] : []),
        { id: crypto.randomUUID(), from: "companion", text: reply.reply, crisis: reply.crisis }]);
      onRemaining(reply.remaining);
    } catch (error) {
      if (!live.current) return;
      setEntries(current => current.map(item => item.id === entry.id
        ? { ...item, status: "failed", error: gameFailure(error) } : item));
    } finally {
      if (live.current) setSending(false);
    }
  }

  return { entries, sending, say, add: entry => setEntries(current => [...current, entry]) };
}
