import { colours, rotateCell } from "./ludoBoard.js";

// Staged positions for the UI preview. An engine can provide board snapshots later.
const demoTrack = [
  { row: 6, col: 1 },
  { row: 6, col: 4, face: 3 },
  { row: 2, col: 6, face: 5 },
  { row: 0, col: 7, face: 3 },
];

const companionLines = {
  aarav: ["I’m giving that token a dramatic entrance.", "My strategy is mostly excellent snacks."],
  meera: ["Okay, I did not expect that little detour.", "I’m already rooting for the underdog token."],
  arjun: ["An impressively calm move. I’d have overthought it.", "I may have used up all my luck on the chai."],
  ananya: ["Take your time. I’m watching the corners, too.", "That was a good move. I’ll give you that one."],
  papa: ["Slow and steady. There’s plenty of board left.", "I used to play this after dinner. Some things never get old."],
  maa: ["Look at that. A little patience goes a long way.", "Another round of chai while we play?"],
  kabir: ["There’s something satisfying about moving one piece at a time.", "I like the quiet moment before the die lands."],
  aditya: ["Well played. I’m enjoying this round already.", "I had a whole plan, and then the die happened."],
  kiara: ["I’m giving that move a very generous slow clap.", "I’m saving my victory speech for later."],
};

export const quickReactions = [
  { id: "nice", emoji: "👏", label: "Nice move", reply: "I’ll take the applause. That piece needed a little encouragement." },
  { id: "laugh", emoji: "😄", label: "That was funny", reply: "Between the dice and my strategy, only one of us has a plan." },
  { id: "tense", emoji: "😮", label: "Close one", reply: "That was close enough to make me sit up straight." },
  { id: "lucky", emoji: "✨", label: "Lucky roll", reply: "I’m taking the luck while it’s here." },
];

export function makeLudoPlayers(profileName, companions) {
  const roster = [{ key: "you", name: profileName, role: "You" }, ...companions.slice(0, 3)];
  const assigned = roster.length === 2 ? ["red", "blue"] : colours;
  return roster.map((player, index) => ({ ...player, colour: assigned[index] }));
}

export function previewPositions(colour, step) {
  const index = colours.indexOf(colour);
  const current = demoTrack[step];
  const next = demoTrack[step + 1];
  return {
    current: rotateCell(current.row, current.col, index),
    next: next ? rotateCell(next.row, next.col, index) : null,
    face: next?.face ?? null,
  };
}

export function createLudoPreview(players) {
  return {
    turn: 0,
    steps: players.map(() => 0),
    phase: "ready",
    face: null,
    lastMove: null,
    conversation: [{ id: 0, speaker: players[1]?.key, text: "Glad we got a table together. Go on, you can roll first." }],
  };
}

function append(conversation, speaker, text) {
  return [...conversation, { id: conversation.length, speaker, text }];
}

export function ludoPreviewReducer(state, action) {
  switch (action.type) {
    case "restart":
      return createLudoPreview(action.players);
    case "roll":
      return state.phase === "ready" ? { ...state, phase: "rolling", lastMove: null } : state;
    case "reveal":
      return state.phase === "rolling" ? { ...state, phase: "move", face: demoTrack[state.steps[state.turn] + 1].face } : state;
    case "move": {
      if (state.phase !== "move") return state;
      const player = action.players[state.turn];
      const step = state.steps[state.turn] + 1;
      const steps = state.steps.map((value, index) => index === state.turn ? step : value);
      const turn = (state.turn + 1) % steps.length;
      const speaker = player.key === "you" ? action.players[1] : player;
      const lines = companionLines[speaker?.key] ?? ["That piece is getting somewhere.", "A little suspense makes it more fun."];
      return { ...state, steps, turn, phase: steps[turn] === demoTrack.length - 1 ? "complete" : "ready",
        lastMove: { colour: player.colour, step }, conversation: append(state.conversation, speaker?.key, lines[(step - 1) % lines.length]) };
    }
    case "react": {
      const player = action.players[state.turn];
      const speaker = player?.key === "you" ? action.players[1] : player;
      const conversation = append(state.conversation, "you", `${action.reaction.emoji} ${action.reaction.label}`);
      return { ...state, conversation: append(conversation, speaker?.key, action.reaction.reply) };
    }
    default:
      return state;
  }
}
