const imageBase = `${import.meta.env?.BASE_URL ?? "/"}images`;

export const games = [
  { id: "ludo", name: "Ludo", description: "Race your pieces home with a little luck and friendly rivalry.", players: [2, 3, 4], tone: "peach", image: `${imageBase}/home/ludo.jpg`, playable: true },
  { id: "chess", name: "Chess", description: "Think a few moves ahead in a quiet game of strategy.", players: [2], tone: "lilac", playable: true },
  { id: "tic-tac-toe", name: "Tic-Tac-Toe", description: "A quick round of Xs, Os, and trying for three in a row.", players: [2], tone: "rose", playable: true },
  { id: "quiz-battle", name: "Quiz Battle", description: "Trade answers and see who knows the most surprising facts.", players: [2, 3, 4], tone: "lilac", playable: true },
  { id: "truth-or-dare", name: "Truth or Dare", description: "Pick a lighthearted question or a playful little challenge.", players: [2, 3, 4], tone: "rose", playable: true },
  { id: "would-you-rather", name: "Would You Rather", description: "Choose between two unlikely options and make your case.", players: [2, 3, 4], tone: "peach", playable: true },
  { id: "20-questions", name: "20 Questions", description: "Take turns with a companion to guess each other’s secret word.", players: [2], tone: "lilac", playable: true },
  // For the user and their partner only: Play opens its own mode screen (LoveTalkStart), never companion setup.
  { id: "love-talk", name: "Love Talk", description: "Explore romantic gestures, playful disagreements and meaningful conversations with your partner.",
    players: [2], playersLabel: "You & your partner", tone: "rose", opens: "love-talk", playable: true },
].map(game => ({ ...game, image: game.image ?? `${imageBase}/games/${game.id}.jpg` }));

export const gameById = new Map(games.map(game => [game.id, game]));

export function playerCountLabel(counts) {
  if (counts.length === 1) return `${counts[0]} players`;
  if (counts.length === 2) return `${counts[0]} or ${counts[1]} players`;
  return `${counts[0]}–${counts.at(-1)} players`;
}
