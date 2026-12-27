import { useId, useState } from "react";
import Dialog from "../Dialog";
import ScreenLink from "../ScreenLink";
import { Icon, Portrait } from "../Ui";
import { features } from "../../lib/features";
import { FAVOURITE_LIMIT } from "../../lib/state";
import { download } from "../../lib/journal/backup";
import { readBackupCopy, removeBackupCopy } from "../../lib/scrapbook/store";

export function SettingsPanel({ title, icon, description, children }) {
  const id = useId();
  return <section className="settings-panel" aria-labelledby={id}>
    <header className="settings-panel-heading"><span><Icon name={icon} size={21}/></span>
      <div><h2 id={id}>{title}</h2>{description && <p>{description}</p>}</div>
    </header>
    {children}
  </section>;
}

export function Toggle({ label, description, checked, disabled, onChange }) {
  const id = useId();
  return <label className="preference-toggle settings-toggle">
    <span><strong>{label}</strong><small id={id}>{description}</small></span>
    <input type="checkbox" role="switch" aria-label={label} aria-describedby={id} checked={checked} disabled={disabled}
      onChange={event => onChange(event.target.checked)}/><i aria-hidden="true"/>
  </label>;
}

// Favourites are chosen here only, kept in this browser's preferences for the account and shown first on Home.
// A favourite that isn't available now (another Partner chosen, or a companion that was removed) stays listed
// until the user removes it, so changing the Partner back brings it back.
function FavouriteCompanions({ rows, favourites, characters, loading, onPreferences }) {
  const shown = new Set(rows.map(row => row.character.key));
  const away = favourites.filter(key => !shown.has(key));
  const full = favourites.length >= FAVOURITE_LIMIT;
  const change = (key, on) => onPreferences({ favourites: on ? [...favourites, key] : favourites.filter(item => item !== key) });
  return <div className="settings-favourites" role="group" aria-labelledby="settings-favourites-heading">
    <div><strong id="settings-favourites-heading">Favourite companions</strong>
      <p>Star up to {FAVOURITE_LIMIT} companions to show them first on Home. This choice applies in this browser.</p></div>
    {rows.length > 0 && <ul className="settings-favourite-list">
      {rows.map(({ character }) => {
        const on = favourites.includes(character.key);
        return <li key={character.key}>
          <button className={`settings-favourite${on ? " on" : ""}`} aria-pressed={on} disabled={!on && full}
            onClick={() => change(character.key, !on)}><Icon name="star" size={15}/>{character.name}</button>
        </li>;
      })}
    </ul>}
    {loading && !rows.length && <p role="status">Loading companions…</p>}
    {full && <p className="settings-caption">You’ve chosen {FAVOURITE_LIMIT} favourites. Remove one to choose another.</p>}
    {away.length > 0 && <ul className="settings-favourite-away">
      {away.map(key => {
        const name = characters?.get(key)?.name;
        return <li key={key}><span>{name ? `${name} isn’t available to your profile right now.` : "A favourite companion is no longer available."}</span>
          <button className="text-button" aria-label={name ? `Remove ${name} from favourites` : "Remove the unavailable favourite"}
            onClick={() => change(key, false)}>Remove</button></li>;
      })}
    </ul>}
  </div>;
}

function Planned({ name, description }) {
  return <div className="settings-option settings-planned">
    <div><strong>{name}</strong><p>{description}</p></div><span>Planned</span>
  </div>;
}

export function CompanionSettings({ profile, rows, partnerOptions, partnerKey, loading, error, onRetry, onChat, onPreferences,
  favourites = [], characters }) {
  const partner = partnerOptions.find(option => option.key === partnerKey);
  return <>
    <SettingsPanel title="Companion preferences" icon="people" description="See the companions available to you and open their individual chats.">
      {loading && !rows.length && <p role="status">Loading companions…</p>}
      {error && <p role="alert">{error} <button className="text-button" onClick={onRetry}>Try again</button></p>}
      <ul className="settings-companions">
        {rows.map(row => {
          const { character } = row;
          return <li key={character.key}><button onClick={() => onChat(row)} aria-label={`Open ${character.name} chat`}>
            <Portrait image={character.image}/><span><strong>{character.name}</strong><small>{character.role}</small></span><Icon name="arrow" size={16}/>
          </button></li>;
        })}
      </ul>
      <FavouriteCompanions rows={rows} favourites={favourites} characters={characters} loading={loading} onPreferences={onPreferences}/>
    </SettingsPanel>
    <SettingsPanel title="Partner preference and eligibility" icon="heart" description="Partner companions are available from age 18, based on the age saved in your profile.">
      {profile.age >= 18 ? partnerOptions.length > 0 ? <div className="settings-partner">
        {partner && <Portrait image={partner.image}/>}
        <label className="setting-field">Partner companion<select value={partnerKey ?? ""} onChange={event => onPreferences({ partner: event.target.value })}>
          {partnerOptions.map(option => <option key={option.key} value={option.key}>{option.name}</option>)}
        </select></label>
      </div> : <p>{loading ? "Loading partner choices…" : "Partner choices are unavailable right now."}</p>
        : <p className="settings-info"><Icon name="lock" size={17}/>Your saved age is below 18. You can review it under Personal profile.</p>}
      {partner && <p className="settings-caption">This choice applies in this browser. Aditya and Kiara each have their own conversation history.</p>}
    </SettingsPanel>
  </>;
}

// `spoken` is whether any companion can reply aloud; the server turns spoken replies off as a whole.
export function VoiceSettings({ preferences, onPreferences, navigate, spoken = true }) {
  return <SettingsPanel title="Voice preferences" icon="mic" description={spoken
    ? "Choose when companions send voice replies and how quickly voice notes play." : "Choose how quickly voice notes play."}>
    {spoken ? <Toggle label="Voice Replies (Occasional)" description="Allow voice-enabled companions to send occasional spoken replies in Chats."
      checked={preferences.voiceReplies} onChange={value => onPreferences({ voiceReplies: value })}/>
      : <p className="settings-caption">Spoken replies aren’t available right now. You can still send voice notes in Chats, and companions reply in text.</p>}
    <label className="setting-field settings-short-field">Playback speed<select value={preferences.speed} onChange={event => onPreferences({ speed: event.target.value })}>
      <option value="0.85">Gentle · 0.85×</option><option value="1">Natural · 1×</option><option value="1.15">Brisk · 1.15×</option>
    </select></label>
    {features.voiceLounge && <>
      <p className="settings-caption">Voice Lounge shows the reply voices available for the selected companion.</p>
      <ScreenLink to="voice-lounge" navigate={navigate} className="button soft settings-action">Open Voice Lounge<Icon name="arrow" size={16}/></ScreenLink>
    </>}
  </SettingsPanel>;
}

const themes = [
  { id: "light", label: "Light mode", icon: "sun" },
  { id: "dark", label: "Dark mode", icon: "moon" },
  { id: "system", label: "System theme", icon: "monitor" },
];

export function AppearanceSettings({ theme, reduceMotion = "system", onPreferences }) {
  const id = useId();
  const deviceStill = Boolean(window.matchMedia?.("(prefers-reduced-motion: reduce)").matches);
  return <SettingsPanel title="Appearance" icon="monitor" description="Choose a theme and how much motion JoySide AI uses. Your choices are saved in this browser.">
    <fieldset className="settings-themes"><legend className="sr-only">Theme</legend>
      {themes.map(option => <label className="settings-theme" key={option.id}>
        <input className="sr-only" type="radio" name={id} checked={theme === option.id} onChange={() => onPreferences({ theme: option.id })}/>
        <span className="settings-theme-sample" data-mode={option.id} aria-hidden="true"><i/><i/><i/></span>
        <span className="settings-theme-label"><Icon name={option.icon} size={17}/>{option.label}{theme === option.id && <Icon className="settings-theme-check" name="check" size={16}/>}</span>
      </label>)}
    </fieldset>
    <p className="settings-caption">System theme follows your device’s light or dark appearance.</p>
    <Toggle label="Reduce motion" description="Turn off animations and smooth scrolling everywhere in JoySide AI. When off, JoySide AI follows your device’s motion setting."
      checked={reduceMotion === "reduce"} onChange={value => onPreferences({ reduceMotion: value ? "reduce" : "system" })}/>
    {deviceStill && reduceMotion !== "reduce" && <p className="settings-caption">Your device already asks for less motion, so JoySide AI reduces it.</p>}
    <p className="settings-caption">To make text and everything else larger, use your browser’s zoom: Ctrl and + on Windows or Linux, ⌘ and + on a Mac.</p>
  </SettingsPanel>;
}

// `chatMoments()` lists the scrapbook moments kept from the saved chats, so clearing chats can offer to remove them.
// `serverContext` is the panel for the conversation context JoySide AI's server keeps (ServerContext.jsx).
export function HistorySettings({ accountId, preferences, count, chatBusy, navigate, onPreferences, onManage, onClearChats, chatMoments,
  serverContext }) {
  const [confirm, setConfirm] = useState(false);
  const [status, setStatus] = useState("");
  const [error, setError] = useState("");
  const [moments, setMoments] = useState(0);
  const [alsoMoments, setAlsoMoments] = useState(false);
  const [backupCopy, setBackupCopy] = useState(() => readBackupCopy(accountId));

  function clear() {
    const removing = alsoMoments ? moments : 0;
    const problem = onClearChats({ moments: alsoMoments });
    setError(problem);
    if (problem) return;
    setConfirm(false);
    setStatus(removing ? `Saved chats and ${removing} kept ${removing === 1 ? "moment" : "moments"} cleared from this browser.`
      : "Saved chats cleared from this browser.");
  }

  function open() {
    setError("");
    setStatus("");
    setMoments(chatMoments?.().length ?? 0);
    setAlsoMoments(false);
    setConfirm(true);
  }

  return <>
    <SettingsPanel title="Conversation history management" icon="chat" description="Manage chat history on this browser and whether earlier messages are used for context.">
      <Toggle label="Remember our conversations" description="Turn on to save new chats in this browser and let JoySide AI’s server keep their context for later replies. Turning off starts a temporary chat space and keeps your existing saved chats for when you turn it back on."
        checked={preferences.remember} disabled={chatBusy} onChange={value => onPreferences({ remember: value })}/>
      <p className="settings-caption">This choice and the one below apply in this browser. Each browser you sign in on has its own.</p>
      <div className="settings-option"><div><strong>Saved conversations on this browser</strong><p>{count} {count === 1 ? "conversation" : "conversations"}</p></div>
        <button className="button soft settings-action settings-danger" disabled={!count || chatBusy}
          onClick={open}>Clear saved chats</button>
      </div>
      {chatBusy && <p className="settings-caption">History controls are available after the current reply finishes.</p>}
      {status && <p className="settings-saved" role="status">{status}</p>}
    </SettingsPanel>
    {serverContext}
    <SettingsPanel title="Memory and personalization" icon="layers" description="Choose whether companions save and reuse details such as preferences, goals, and events.">
      <Toggle label="Save a few details across chats" description="Saved details start private to the companion that saved them. You decide what to share or delete."
        checked={preferences.saveDetails} disabled={!preferences.remember} onChange={value => onPreferences({ saveDetails: value })}/>
      {!preferences.remember && <p className="settings-caption">Turn on conversation history to enable saved details.</p>}
      <div className="settings-actions">
        <button className="button soft settings-action" onClick={onManage}>Manage Memory</button>
        <ScreenLink to="memory-lane" navigate={navigate} className="button soft settings-action">Open Memory Lane<Icon name="arrow" size={16}/></ScreenLink>
      </div>
      {backupCopy !== null && <div className="settings-option"><div><strong>Scrapbook data that couldn’t be read</strong>
        <p>A copy of earlier scrapbook data from this browser is kept here until you remove it. It holds readable private text.</p></div>
        <div className="settings-actions">
          <button className="button soft settings-action" onClick={() => { if (!download("joyside-ai-scrapbook-unreadable.txt", backupCopy, "text/plain")) setError("This browser can’t download files here."); }}>Download the copy</button>
          <button className="button soft settings-action settings-danger" onClick={() => { if (removeBackupCopy(accountId)) setBackupCopy(null); }}>Remove the copy</button>
        </div></div>}
      {error && !confirm && <p className="settings-error" role="alert">{error}</p>}
    </SettingsPanel>
    {confirm && <Dialog title="Clear saved chats?" className="settings-confirm" onClose={() => setConfirm(false)}>
      <p>This clears {count} {count === 1 ? "saved conversation" : "saved conversations"} from this browser only. Other browsers keep their own copies.</p>
      <p>The context JoySide AI’s server keeps for remembered chats stays: delete it under Conversation context on JoySide AI’s server. Saved details are separate: manage them in Memory Lane.</p>
      {moments > 0 && <>
        <p>{moments === 1 ? "One moment you kept from these chats stays" : `${moments} moments you kept from these chats stay`} in your scrapbook unless you remove {moments === 1 ? "it" : "them"} too.</p>
        <label className="settings-check"><input type="checkbox" checked={alsoMoments} onChange={event => setAlsoMoments(event.target.checked)}/>
          Also remove {moments} {moments === 1 ? "moment" : "moments"} kept from these chats</label>
      </>}
      {error && <p className="settings-error" role="alert">{error}</p>}
      <div className="settings-actions"><button className="button soft" onClick={() => setConfirm(false)}>Cancel</button>
        <button className="button soft settings-danger" disabled={chatBusy} onClick={clear}>Clear chats from this browser</button></div>
    </Dialog>}
  </>;
}

export function NotificationSettings() {
  return <SettingsPanel title="Notification preferences" icon="bell" description="Notifications are a planned feature. JoySide AI sends none today.">
    <Planned name="Check-in reminders" description="Choose when JoySide AI reminds you to check in, if you want reminders at all."/>
  </SettingsPanel>;
}

export function PrivacySettings({ navigate, preferences, onPreferences }) {
  return <>
  <SettingsPanel title="What Home shows" icon="home" description="Home is built from what this browser and your account already keep. These choices apply in this browser.">
    <Toggle label="Conversation previews on Home" description="Show the last line of your recent chats. When off, Home says only who sent the last message."
      checked={preferences.homeChatPreviews !== false} onChange={value => onPreferences({ homeChatPreviews: value })}/>
    <Toggle label="Memory Lane details on Home" description="Show the titles and dates of upcoming events, active goals and your latest achievement. When off, Home shows how many there are."
      checked={preferences.homeScrapbookDetails === true} onChange={value => onPreferences({ homeScrapbookDetails: value })}/>
    <p className="settings-caption">Home never shows diary writing, mood notes, details companions keep or group conversations.</p>
  </SettingsPanel>
  <SettingsPanel title="Privacy and data management" icon="lock" description="Know what JoySide AI stores and where you can manage it.">
    <div className="settings-option"><div><strong>Chats in this browser</strong><p>Review local history and clear saved chats.</p></div>
      <ScreenLink to="settings" search="?section=history" navigate={navigate} className="settings-link">History and memory<Icon name="arrow" size={16}/></ScreenLink></div>
    <div className="settings-option"><div><strong>Conversation context on JoySide AI’s server</strong><p>When remembering is on, the server keeps each chat’s messages, with notes on its mood and topic, so companions can follow on. They have no time limit. Delete them by companion or all at once.</p></div>
      <ScreenLink to="settings" search="?section=history" navigate={navigate} className="settings-link">History and memory<Icon name="arrow" size={16}/></ScreenLink></div>
    <div className="settings-option"><div><strong>Diary entries</strong><p>Entries stay in this browser unless you use the cloud journal, which keeps them in your account. Download, restore or clear them in My Diary settings.</p></div>
      <ScreenLink to="settings" search="?section=diary" navigate={navigate} className="settings-link">My Diary settings<Icon name="arrow" size={16}/></ScreenLink></div>
    <div className="settings-option"><div><strong>Mood check-ins</strong><p>Check-ins stay in this browser unless you use cloud mood history, which keeps them in your account. Manage them in Mood Insights settings.</p></div>
      <ScreenLink to="settings" search="?section=mood-insights" navigate={navigate} className="settings-link">Mood Insights settings<Icon name="arrow" size={16}/></ScreenLink></div>
    <div className="settings-option"><div><strong>Details JoySide AI remembers</strong><p>Review the companion that saved a detail and choose who can use it.</p></div>
      <ScreenLink to="memory-lane" navigate={navigate} className="settings-link">Memory Lane<Icon name="arrow" size={16}/></ScreenLink></div>
  </SettingsPanel>
  </>;
}

export function AccountSettings({ email, signOutBusy, signOutError, onLogout }) {
  return <SettingsPanel title="Account management" icon="user" description="Manage the sign-in used for your JoySide AI account.">
    <div className="settings-option"><div><strong>Sign-in email</strong><p className="settings-email">{email}</p></div></div>
    <Planned name="Change sign-in email" description="Update where JoySide AI sends your email sign-in codes."/>
    <div className="settings-option"><div><strong>Sign out</strong><p>End your session in this browser.</p></div>
      <button className="button soft settings-action settings-danger" disabled={signOutBusy} onClick={onLogout}>{signOutBusy ? "Signing out…" : "Sign out"}</button></div>
    {signOutError && <p className="settings-error" role="alert">{signOutError}</p>}
  </SettingsPanel>;
}

export function AboutSettings({ navigate }) {
  return <>
    <SettingsPanel title="About JoySide AI" icon="leaf" description="JoySide AI is an AI companion platform where you can talk, play, reflect and relax with your AI companions.">
      <p className="settings-legal"><a href="/privacy.html">Privacy policy</a><a href="/terms.html">Terms of use</a></p>
    </SettingsPanel>
    <SettingsPanel title="Help and support" icon="help" description="Find answers to common questions about using JoySide AI.">
      <details className="settings-help"><summary>I didn’t get a sign-in code</summary><p>Check the address you entered and look in your spam folder. From the sign-in screen you can request a new code.</p></details>
      <details className="settings-help"><summary>My microphone won’t open</summary><p>Allow microphone access in your browser’s site settings, then try recording again. Recording works on HTTPS and on localhost.</p></details>
      <details className="settings-help"><summary>Where can I review saved details?</summary>
        <p>In Memory Lane you can review, share, or delete a detail. Use History and memory to clear the chat copies in this browser.</p>
        <ScreenLink to="memory-lane" navigate={navigate} className="settings-link">Open Memory Lane<Icon name="arrow" size={16}/></ScreenLink>
      </details>
      <details className="settings-help"><summary>Why does JoySide AI ask me for a code again?</summary>
        <p>Before downloading your account data, signing out other sessions, deleting conversation context on JoySide AI’s server or deleting your account, JoySide AI emails a one-time code to your sign-in address. It confirms that action for ten minutes in this browser; for deleting your account, only once.</p></details>
      <details className="settings-help"><summary>How do I make text larger, or turn off animations?</summary>
        <p>Use your browser’s zoom to make everything larger: Ctrl and + on Windows or Linux, ⌘ and + on a Mac. Turn on Reduce motion in Appearance, or reduce motion in your device’s settings, and JoySide AI follows it.</p>
        <ScreenLink to="settings" search="?section=appearance" navigate={navigate} className="settings-link">Appearance<Icon name="arrow" size={16}/></ScreenLink>
      </details>
      <details className="settings-help"><summary>Where am I signed in?</summary>
        <p>Account shows each browser signed in to your account, with when it signed in and was last active. You can sign out any of them.</p>
        <ScreenLink to="settings" search="?section=account" navigate={navigate} className="settings-link">Account<Icon name="arrow" size={16}/></ScreenLink>
      </details>
      <details className="settings-help"><summary>How do I get a copy of my data, or remove it from this browser?</summary>
        <p>Privacy and data has a download of what this browser keeps, and of everything for your account. There you can also remove this account’s data from this browser.</p>
        <ScreenLink to="settings" search="?section=privacy" navigate={navigate} className="settings-link">Privacy and data<Icon name="arrow" size={16}/></ScreenLink>
      </details>
      <details className="settings-help"><summary>Can I delete my account?</summary>
        <p>Yes, in Privacy and data, once the server running JoySide AI is set up for it (the page says if it isn’t). You confirm with an email code and by typing “delete my account”, and a status page then shows how it’s going, without signing in. You can also delete the conversation context JoySide AI’s server keeps, in History and memory, and saved details in Memory Lane, group chats, Relax Together history, cloud diary entries in My Diary and cloud check-ins in Mood Insights.</p>
        <ScreenLink to="settings" search="?section=privacy" navigate={navigate} className="settings-link">Privacy and data<Icon name="arrow" size={16}/></ScreenLink></details>
    </SettingsPanel>
  </>;
}
