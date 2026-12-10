const imageBase = `${import.meta.env?.BASE_URL ?? "/"}images`;

export const games = [
  { id: "ludo", name: "Ludo", description: "Race your pieces home with a little luck and friendly rivalry.", players: [2, 3, 4], tone: "peach", image: `${imageBase}/home/ludo.jpg`, playable: true },
  { id: "chess", name: "Chess", description: "Think a few moves ahead in a quiet game of strategy.", players: [2], tone: "lilac", playable: true },
  { id: "tic-tac-toe", name: "Tic-Tac-Toe", description: "A quick round of Xs, Os, and trying for three in a row.", players: [2], tone: "rose", playable: true },
  { id: "carrom", name: "Carrom", description: "Line up the striker and send coins into the corner pockets.", players: [2, 4], tone: "sage" },
  { id: "quiz-battle", name: "Quiz Battle", description: "Trade answers and see who knows the most surprising facts.", players: [2, 3, 4], tone: "lilac" },
  { id: "truth-or-dare", name: "Truth or Dare", description: "Pick a lighthearted question or a playful little challenge.", players: [2, 3, 4], tone: "rose" },
  { id: "would-you-rather", name: "Would You Rather", description: "Choose between two unlikely options and make your case.", players: [2, 3, 4], tone: "peach" },
  { id: "20-questions", name: "20 Questions", description: "Narrow down a mystery with clever yes-or-no questions.", players: [2], tone: "lilac" },
  { id: "word-games", name: "Word Games", description: "Find patterns, follow word chains, and play with language.", players: [2, 3, 4], tone: "honey" },
].map(game => ({ ...game, image: game.image ?? `${imageBase}/games/${game.id}.jpg` }));

export const gameById = new Map(games.map(game => [game.id, game]));

export function playerCountLabel(counts) {
  if (counts.length === 1) return `${counts[0]} players`;
  if (counts.length === 2) return `${counts[0]} or ${counts[1]} players`;
  return `${counts[0]}–${counts.at(-1)} players`;
}
