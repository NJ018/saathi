// Table talk with two or more companions: everyone at the table hears what's said, and the server
// decides who answers.
export const EVERYONE = "everyone";
const LINES = 48;
const LINE_CHARS = 2000;

// What's been said, for companions who weren't the ones spoken to. Untrusted context on the server,
// which checks every speaker against the saved match.
export function sharedHistory(entries) {
  return entries.filter(entry => entry.from !== "notice" && entry.status !== "failed" && entry.status !== "sending" && entry.text)
    .slice(-LINES)
    .map(({ id, from, companion, text, reaction }) => ({ id, text: text.slice(0, LINE_CHARS),
      ...(from === "you" ? { role: "user", to: companion } : { role: "assistant", speaker: companion, reaction: Boolean(reaction) }) }));
}

// Who seems to be answering, while the server decides. Naming somebody else makes that uncertain.
export function likelyToAnswer(to, text, cast) {
  const chosen = cast.find(companion => companion.key === to);
  const said = text.toLowerCase();
  const namesOther = cast.some(companion => companion !== chosen && said.includes(companion.name.split(" ")[0].toLowerCase()));
  return chosen && !namesOther ? chosen.name : "Someone";
}

// How long the next companion takes to "type", after the one before has spoken.
export function typingPause(text) {
  return Math.min(700 + text.length * 14, 2200);
}
