import { useEffect, useState } from "react";
import { getMatch } from "../../api/client";
import { gameFailure } from "../../lib/games/tictactoe";
import { Icon } from "../Ui";
import ChessMatch from "./chess/ChessMatch";
import LoveTalkMatch from "./loveTalk/LoveTalkMatch";
import LudoMatch from "./ludo/LudoMatch";
import QuizMatch from "./quiz/QuizMatch";
import TicTacToeMatch from "./tictactoe/TicTacToeMatch";
import TruthOrDareMatch from "./truthOrDare/TruthOrDareMatch";
import TwentyQuestionsMatch from "./twentyQuestions/TwentyQuestionsMatch";
import WouldYouRatherMatch from "./wouldYouRather/WouldYouRatherMatch";

const rooms = { chess: ChessMatch, ludo: LudoMatch, "quiz-battle": QuizMatch, "tic-tac-toe": TicTacToeMatch,
  "truth-or-dare": TruthOrDareMatch, "would-you-rather": WouldYouRatherMatch, "20-questions": TwentyQuestionsMatch,
  "love-talk": LoveTalkMatch };

// Opens a saved match. Loaded once per id (or on "Try again"); after that the match changes only
// through the requests its own screen makes.
export default function MatchRoom({ accountId, matchId, initial, catalogue, onExit, ...table }) {
  const [match, setMatch] = useState(initial);
  const [error, setError] = useState("");
  const [reload, setReload] = useState(0);

  useEffect(() => {
    if (match) return undefined;
    const controller = new AbortController();
    setError("");
    getMatch(accountId, matchId, controller.signal).then(setMatch).catch(failure => {
      if (failure.name !== "AbortError") setError(gameFailure(failure));
    });
    return () => controller.abort();
  }, [accountId, matchId, reload, match]);

  const Room = rooms[match?.game];
  if (Room) {
    return <Room {...table} accountId={accountId} initial={match} onExit={onExit}
      levels={catalogue?.find(game => game.key === match.game)?.levels}/>;
  }
  return <div>
    <button className="game-back text-button" onClick={onExit}><Icon name="back" size={17}/>Back to games</button>
    {error
      ? <div className="ttt-load" role="alert"><p>{error}</p>
        <button className="button soft" onClick={() => setReload(value => value + 1)}>Try again</button></div>
      : <p className="ttt-load" role="status">Loading your match…</p>}
  </div>;
}
