import { StrictMode } from "react";
import {createRoot} from "react-dom/client";
import App from "./App.jsx";
import "./styles.css";
import "./app-layout.css";
import "./home.css";
import "./chat.css";
import "./games.css";
import "./ludo.css";
import "./tictactoe.css";
import "./chess.css";
import "./quiz.css";
import "./truth-or-dare.css";
import "./would-you-rather.css";
import "./twenty-questions.css";
import "./love-talk.css";
import "./voice-lounge.css";
import "./group-chats.css";
import "./diary.css";
import "./mood-insights.css";
import "./memory-lane.css";
import "./relax.css";
import "./settings.css";
import "./appearance.css";

createRoot(document.getElementById("root")).render(
  <StrictMode>
    <App />
  </StrictMode>
)
