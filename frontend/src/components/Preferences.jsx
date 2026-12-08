import { Icon } from "./Ui";

function Toggle({ label, description, checked, disabled, onChange }) {
  return <label className="preference-toggle"><span><strong>{label}</strong><small>{description}</small></span>
    <input type="checkbox" role="switch" checked={checked} disabled={disabled} onChange={event => onChange(event.target.checked)}/><i aria-hidden="true"/>
  </label>;
}

const languages = { english: "English", hindi: "Hindi", hinglish: "Hinglish" };

export default function Preferences({ profile, preferences, partnerOptions, partnerKey, onPreferences, onManage, onProfile }) {
  return <div className="preference-cards">
    <section className="settings-card profile-summary">
      <h2><Icon name="user" size={18}/>Profile</h2>
      <p><strong>{profile.preferred_name}</strong> · {languages[profile.preferred_language]}</p>
      <button className="button soft small" onClick={onProfile}>Edit profile</button>
      {partnerOptions.length > 0 && <label className="setting-field">Partner companion
        <select value={partnerKey ?? ""} onChange={event => onPreferences({ partner: event.target.value })}>
          {partnerOptions.map(partner => <option key={partner.key} value={partner.key}>{partner.name}</option>)}
        </select>
        <span className="field-note">This choice controls who appears on this device. Each partner keeps their own chat history.</span>
      </label>}
    </section>
    <section className="settings-card">
      <h2><Icon name="mic" size={18}/>Voice preferences</h2>
      <Toggle label="Voice Replies (Occasional)" description="Allow companions with an enabled voice to send occasional spoken replies." checked={preferences.voiceReplies} onChange={value => onPreferences({ voiceReplies: value })}/>
      <label className="setting-field">Playback speed<select value={preferences.speed} onChange={event => onPreferences({ speed: event.target.value })}><option value="0.85">Gentle & slow</option><option value="1">Natural</option><option value="1.15">A little faster</option></select></label>
      <p className="setting-note">You can ask a voice-enabled companion for a voice note anytime.</p>
    </section>
    <section className="settings-card">
      <h2><Icon name="layers" size={19}/>Conversation memory</h2>
      <Toggle label="Remember our conversations" description="Save chats on this device and use earlier messages with the same companion for context." checked={preferences.remember} onChange={value => onPreferences({ remember: value })}/>
      <Toggle label="Save a few details across chats" description="Save and use non-sensitive preferences, goals, and events. You can choose which details to share with other companions in Manage Memory." checked={preferences.saveDetails} disabled={!preferences.remember} onChange={value => onPreferences({ saveDetails: value })}/>
      <button className="button soft small" onClick={onManage}>Manage Memory</button>
    </section>
  </div>;
}
