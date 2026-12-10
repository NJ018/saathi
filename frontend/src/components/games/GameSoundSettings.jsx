import Dialog from "../Dialog";

export default function GameSoundSettings({ audio, onClose }) {
  return <Dialog title="Sound and voice" onClose={onClose} className="game-preview-dialog">
    <label className="preference-toggle"><span><strong>Game sounds</strong><small>Soft sounds for rolls, moves and captures.</small></span>
      <input type="checkbox" role="switch" checked={audio.sound} disabled={!audio.soundAvailable} onChange={event => audio.setSound(event.target.checked)}/><i aria-hidden="true"/>
    </label>
    <label className="preference-toggle"><span><strong>Read companion reactions</strong><small>{audio.voiceAvailable ? "Read English reactions with your device’s voice." : "Available on devices with a local English voice."}</small></span>
      <input type="checkbox" role="switch" checked={audio.voice} disabled={!audio.voiceAvailable} onChange={event => {
        audio.setVoice(event.target.checked);
        if (!event.target.checked) audio.stopVoice();
      }}/><i aria-hidden="true"/>
    </label>
    <button className="button primary game-primary" onClick={onClose}>Done</button>
  </Dialog>;
}
