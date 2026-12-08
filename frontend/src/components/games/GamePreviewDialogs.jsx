import Dialog from "../Dialog";
import { Icon, Portrait } from "../Ui";

export function GameSoundSettings({ audio, onClose }) {
  return <Dialog title="Sound and voice" onClose={onClose} className="game-preview-dialog">
    <label className="preference-toggle"><span><strong>Game sounds</strong><small>Soft sounds for preview rolls and moves.</small></span>
      <input type="checkbox" role="switch" checked={audio.sound} disabled={!audio.soundAvailable} onChange={event => audio.setSound(event.target.checked)}/><i aria-hidden="true"/>
    </label>
    <label className="preference-toggle"><span><strong>Read companion commentary</strong><small>{audio.voiceAvailable ? "Read scripted lines with your device’s English voice." : "Available on devices with a local English voice."}</small></span>
      <input type="checkbox" role="switch" checked={audio.voice} disabled={!audio.voiceAvailable} onChange={event => {
        audio.setVoice(event.target.checked);
        if (!event.target.checked) audio.stopVoice();
      }}/><i aria-hidden="true"/>
    </label>
    <button className="button primary game-primary" onClick={onClose}>Done</button>
  </Dialog>;
}

export function GameResultPreview({ winner, onClose, onRestart, onExit }) {
  return <Dialog title="Game result preview" onClose={onClose} className="game-preview-dialog game-result-dialog">
    <div className="game-result-winner">
      <span className="game-result-trophy"><Icon name="trophy" size={27}/></span>
      {winner.image && <Portrait image={winner.image}/>}
      <span>Sample winner</span><strong>{winner.name}</strong>
    </div>
    <p>This is an example result for your lineup.</p>
    <div className="game-result-actions"><button className="button soft" onClick={onExit}>Back to games</button>
      <button className="button primary game-primary" onClick={onRestart}>Restart preview</button></div>
  </Dialog>;
}
