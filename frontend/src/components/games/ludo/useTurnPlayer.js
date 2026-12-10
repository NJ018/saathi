import { useEffect, useRef, useState } from "react";
import { frameTime } from "../../../lib/games/ludoPace";
import { createTurnPlayer } from "../../../lib/games/turnPlayer";

// The frame of playback on screen, or null when the screen shows the match itself. A change of speed
// applies from the next frame, and `held` freezes playback.
export default function useTurnPlayer(speed, held) {
  const [scene, setScene] = useState(null);
  const pace = useRef(speed);
  const [player] = useState(() => createTurnPlayer({ show: setScene, time: frame => frameTime(frame, pace.current) }));

  useEffect(() => { pace.current = speed; }, [speed]);
  useEffect(() => { player.hold(held); }, [player, held]);
  useEffect(() => () => player.stop(), [player]);

  return { scene, play: player.add, stop: player.stop };
}
