import Dialog from "./Dialog";
import ScreenLink from "./ScreenLink";
import { Icon, Portrait } from "./Ui";

export default function CompanionPanel({ persona, onClose, navigate, gameSearch }) {
  return <Dialog title="Companion info" onClose={onClose} className="companion-info">
    <div className="companion-info-profile">
      <Portrait image={persona.image}/>
      <h3>{persona.name}</h3>
      <p>{persona.role} · AI companion</p>
    </div>
    <p className="companion-info-description">{persona.description}</p>
    <div className="companion-info-details">
      <Icon name="mic" size={19}/>
      <div><h3>Voice messages</h3><p>{persona.voice_enabled
        ? `Send a voice note or ask ${persona.name} for a spoken reply.`
        : `You can send a voice note to ${persona.name} and get a text reply.`}</p></div>
    </div>
    <ScreenLink className="button soft companion-info-play" to="play-together" search={gameSearch} navigate={navigate}>
      <Icon name="gamepad" size={19}/>Game previews with {persona.name}<Icon name="arrow" size={17}/>
    </ScreenLink>
  </Dialog>;
}
