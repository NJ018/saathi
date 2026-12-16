import { playerCountLabel } from "../../lib/games";
import { Icon } from "../Ui";

export default function GameCard({ game, onPlay }) {
  return <article className={`game-card game-tone-${game.tone}`}>
    <img className="game-card-art" src={game.image} alt="" width="480" height="320" loading="lazy" decoding="async"/>
    <div className="game-card-body">
      <div className="game-card-title"><h3>{game.name}</h3>{!game.playable && <span className="game-tag">Preview</span>}</div>
      <p>{game.description}</p>
      <div className="game-card-footer">
        <span className="game-players"><Icon name="people" size={16}/>{game.playersLabel ?? playerCountLabel(game.players)}</span>
        <button className="game-card-play" aria-label={`Play ${game.name}`} onClick={() => onPlay(game)}>
          Play <Icon name="arrow" size={15}/>
        </button>
      </div>
    </div>
  </article>;
}
