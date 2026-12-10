// Scripted chess for the fake /games API. The games in chessGames.json were written out by the
// server's own rules (backend/tests/test_chess_engine.py checks that they still agree), with the
// legal moves cut down to the ones the tests use. Both sides can only play the script's next move.
import { readFileSync } from 'node:fs';

const GAMES = JSON.parse(readFileSync(new URL('./chessGames.json', import.meta.url)));

export const CHESS = { key: 'chess', name: 'Chess', player_counts: [2], default_level: 'medium',
  first_player: ['human', 'companion', 'random'], levels: [['easy', 'Easy'], ['medium', 'Medium'], ['hard', 'Hard'], ['expert', 'Expert']]
    .map(([key, label]) => ({ key, label, description: `${label} chess.` })) };

export function newGame(script, human, ply = 0) {
  return { plies: GAMES[script].plies, human, ply, refused: null, ended: null };
}

function position(game) {
  const { position: at } = game.plies[game.ply];
  return game.ended ? { ...at, result: game.ended.reason, claim: null, draw_offer: false }
    : { ...at, draw_offer: at.draw_offer && game.refused == null };
}

export function chessView(match, finished) {
  const { board: game } = match;
  const now = position(game);
  const turn = finished || now.result ? null : now.turn === game.human ? 'human' : 'companion';
  return { position: now, turn, legal_moves: match.status === 'active' && turn === 'human' ? game.plies[game.ply].legal_moves : [],
    winner: match.outcome === 'win' ? 'human' : match.outcome === 'loss' ? 'companion' : null, winning_cells: null };
}

// Plays the script's next move. Returns the saved action, and how it ended the game for the user.
export function playNext(game) {
  game.ply += 1;
  const { action, position: at } = game.plies[game.ply];
  return { action, outcome: at.result === 'checkmate' ? (at.turn === game.human ? 'loss' : 'win') : at.result ? 'draw' : null };
}

// The user's move or other action. `agrees` is whether the companion takes a draw.
export function humanAction(game, action, agrees) {
  const end = (reason, outcome, saved) => {
    game.ended = { reason };
    return { action: saved, outcome };
  };
  if (action.type === 'resign') return end('resignation', 'loss', action);
  if (action.type === 'offer_draw') {
    if (agrees) return end('draw_agreement', 'draw', { ...action, accepted: true });
    game.refused = game.ply;
    return { action: { ...action, accepted: false }, outcome: null };
  }
  if (action.type === 'claim_draw') {
    const { position: at, legal_moves: legal } = game.plies[game.ply];
    const reason = at.claim ?? legal.find(move => move.uci === action.uci)?.claim;
    return reason ? end(reason, 'draw', { ...action, reason }) : null;
  }
  return game.plies[game.ply + 1]?.action.uci === action.uci ? playNext(game) : null;
}
