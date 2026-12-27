// Display helpers for Tic-Tac-Toe. The server decides every move and result;
// these functions only describe the match it returns.

export const CELL_NAMES = ["Top left", "Top middle", "Top right", "Middle left", "Centre", "Middle right",
  "Bottom left", "Bottom middle", "Bottom right"];
// How long the companion visibly "thinks" before its reply appears. Display only.
export const THINKING_MS = 650;
const TALK_HISTORY_ITEMS = 12;
const TALK_ITEM_CHARS = 2000;

export function cellLabel(index, mark, winning = false) {
  const state = mark ? `${mark}${winning ? ", winning line" : ""}` : "empty";
  return `${CELL_NAMES[index]}, ${state}`;
}

export function markerOf(match, kind) {
  return match.participants.find(seat => seat.kind === kind)?.marker;
}

export function levelLabel(levels, key) {
  return levels?.find(level => level.key === key)?.label ?? key.charAt(0).toUpperCase() + key.slice(1);
}

// When a response includes the companion's reply, show the board without it for a
// moment so the reply visibly follows the user's move.
export function companionReply(previous, next) {
  const fresh = next.moves.slice(previous?.moves.length ?? next.moves.length);
  const last = fresh.at(-1);
  return last?.actor === "companion" ? last.action.cell : null;
}

export function boardWithout(board, cell) {
  return board.map((mark, index) => (index === cell ? null : mark));
}

export function headline(match, name, { thinking = false, pending = false } = {}) {
  if (thinking || (pending && match.turn === "companion")) return `${name} is thinking…`;
  if (match.status === "paused") return "Paused";
  if (match.status === "abandoned") return "This match ended early";
  if (match.status === "completed") {
    return match.outcome === "win" ? "You won!" : match.outcome === "loss" ? `${name} won` : "It’s a draw";
  }
  return match.turn === "human" ? `Your turn (${markerOf(match, "human")})` : `${name}’s turn`;
}

export function resultText(outcome, name) {
  if (outcome === "win") return { title: "You won!", detail: `Nicely played. ${name} wants a rematch.` };
  if (outcome === "loss") return { title: `${name} won this round`, detail: "Every round is practice. Try again?" };
  return { title: "It’s a draw", detail: "Neither of you left an opening." };
}

export function summaryStatus(item, name) {
  if (item.status === "paused") return "Paused";
  if (item.status === "active") return "In progress";
  if (item.status === "abandoned") return "Ended early";
  return item.outcome === "win" ? "You won" : item.outcome === "loss" ? `${name} won` : "Draw";
}

export function conflictNotice(error) {
  if (error.code === "match_paused") return "This match is paused. Resume it to keep playing.";
  if (error.code === "match_finished") return "This match has already ended.";
  if (error.code === "cell_taken") return "That square was just taken. Here’s the latest board.";
  if (error.code === "not_your_turn" || error.code === "not_companion_turn") return "The turn changed. Here’s the latest board.";
  return "This match changed in another tab or window. Here’s the latest board.";
}

export function gameFailure(error) {
  if (error?.name === "AbortError") return null;
  if (error?.status == null) return "Couldn’t reach JoySide AI. Check your connection and try again.";
  if (error.status === 401) return "Your session ended. Sign in again to keep playing.";
  if (error.status === 403 || error.status === 429) return error.message;
  if (error.code?.startsWith("chess_engine_") || error.code === "not_enough_questions") return error.message;
  if (error.status === 404) return "This match isn’t available.";
  return "JoySide AI couldn’t save that just now. Try again.";
}

// Recent table talk as untrusted context for the optional companion chat.
export function talkHistory(entries) {
  return entries.filter(entry => entry.from !== "notice" && entry.status !== "failed" && entry.status !== "sending" && entry.text)
    .slice(-TALK_HISTORY_ITEMS)
    .map(entry => ({ role: entry.from === "you" ? "user" : "assistant", text: entry.text.slice(0, TALK_ITEM_CHARS) }));
}

export function percent(rate) {
  return rate == null ? "–" : `${Math.round(rate * 100)}%`;
}

export function playSearch(companion, matchId) {
  const params = new URLSearchParams();
  if (companion) params.set("companion", companion);
  if (matchId) params.set("match", matchId);
  const query = params.toString();
  return query ? `?${query}` : "";
}
