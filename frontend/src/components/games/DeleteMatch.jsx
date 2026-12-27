import { useState } from "react";
import { deleteMatch } from "../../api/client";
import { gameFailure } from "../../lib/games/tictactoe";
import Dialog from "../Dialog";

export default function DeleteMatch({ accountId, match, onClose, onDeleted }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function confirm() {
    setBusy(true);
    setError("");
    try {
      await deleteMatch(accountId, match.id);
    } catch (failure) {
      // 404: another tab or an earlier attempt already deleted it.
      if (failure.status !== 404) {
        setError(failure.status >= 500 ? "JoySide AI couldn’t delete this match just now. Try again." : gameFailure(failure));
        setBusy(false);
        return;
      }
    }
    onDeleted();
  }

  return <Dialog title="Delete this match?" className="game-preview-dialog" onClose={busy ? () => {} : onClose}>
    <p><strong>{match.name}</strong><br/>{match.detail}</p>
    <p>{match.consequence} This can’t be undone.</p>
    {error && <p className="game-delete-error" role="alert">{error}</p>}
    <div className="game-result-actions">
      <button className="button soft" disabled={busy} onClick={onClose}>Keep it</button>
      <button className="button game-delete" disabled={busy} onClick={confirm}>{busy ? "Deleting…" : "Delete match"}</button>
    </div>
  </Dialog>;
}
