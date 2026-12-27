import { useLayoutEffect, useRef } from "react";
import { ProfileForm } from "../Profile";
import DiarySettings from "./DiarySettings";
import MoodSettings from "./MoodSettings";
import ScreenLink from "../ScreenLink";
import { Icon } from "../Ui";
import { AboutSettings, AccountSettings, AppearanceSettings, CompanionSettings, HistorySettings,
  NotificationSettings, PrivacySettings, VoiceSettings } from "./SettingsPanels";
import AccountData, { RemoveFromBrowser } from "./AccountData";
import AccountSessions from "./AccountSessions";
import DeleteAccount from "./DeleteAccount";
import ServerContext from "./ServerContext";

const settingsSections = [
  { id: "profile", label: "Profile and language", icon: "user" },
  { id: "companions", label: "Companions", icon: "people" },
  { id: "voice", label: "Voice", icon: "mic" },
  { id: "appearance", label: "Appearance", icon: "monitor" },
  { id: "history", label: "History and memory", icon: "layers" },
  { id: "diary", label: "My Diary", icon: "book" },
  { id: "mood-insights", label: "Mood Insights", icon: "chart" },
  { id: "notifications", label: "Notifications", icon: "bell" },
  { id: "privacy", label: "Privacy and data", icon: "lock" },
  { id: "account", label: "Account", icon: "settings" },
  { id: "about", label: "About and support", icon: "help" },
];

function sectionSearch(id) { return id === "profile" ? "" : `?section=${id}`; }

export default function SettingsScreen({ accountId, profile, email, preferences, rows, partnerOptions, partnerKey, savedChatCount, chatBusy,
  companionsLoading, companionsError, signOutBusy, signOutError, search, mobile, navigate, onSaveProfile, onPreferences,
  onManage, onClearChats, chatMoments, onLogout, onSignedOut, onRemovedFromBrowser, onChat, onRetryCompanions, favourites = [], characters }) {
  const requested = new URLSearchParams(search).get("section");
  const section = settingsSections.find(item => item.id === requested) ?? settingsSections[0];
  const page = useRef(null);
  const content = useRef(null);
  const previous = useRef(section.id);

  useLayoutEffect(() => {
    if (section.id === previous.current) return;
    page.current.scrollTop = 0;
    if (!mobile) content.current.focus({ preventScroll: true });
    previous.current = section.id;
  }, [section.id, mobile]);

  let panel;
  switch (section.id) {
    case "companions":
      panel = <CompanionSettings profile={profile} rows={rows} partnerOptions={partnerOptions} partnerKey={partnerKey}
        loading={companionsLoading} error={companionsError} onRetry={onRetryCompanions} onChat={onChat} onPreferences={onPreferences}
        favourites={favourites} characters={characters}/>;
      break;
    case "voice":
      panel = <VoiceSettings preferences={preferences} onPreferences={onPreferences} navigate={navigate}
        spoken={rows?.some(row => row.character.voice_enabled) ?? true}/>;
      break;
    case "appearance":
      panel = <AppearanceSettings theme={preferences.theme} reduceMotion={preferences.reduceMotion} onPreferences={onPreferences}/>;
      break;
    case "history":
      panel = <HistorySettings accountId={accountId} preferences={preferences} count={savedChatCount} chatBusy={chatBusy} navigate={navigate}
        onPreferences={onPreferences} onManage={onManage} onClearChats={onClearChats} chatMoments={chatMoments}
        serverContext={<ServerContext accountId={accountId} email={email} characters={characters}/>}/>;
      break;
    case "diary":
      panel = <DiarySettings accountId={accountId} preferences={preferences} onPreferences={onPreferences} navigate={navigate}/>;
      break;
    case "mood-insights":
      panel = <MoodSettings accountId={accountId} preferences={preferences} language={profile.preferred_language} onPreferences={onPreferences} navigate={navigate}/>;
      break;
    case "notifications":
      panel = <NotificationSettings/>;
      break;
    case "privacy":
      panel = <>
        <PrivacySettings navigate={navigate} preferences={preferences} onPreferences={onPreferences}/>
        <AccountData accountId={accountId} email={email}/>
        <RemoveFromBrowser accountId={accountId} email={email} onRemoved={onRemovedFromBrowser}/>
        <DeleteAccount accountId={accountId} email={email}/>
      </>;
      break;
    case "account":
      panel = <>
        <AccountSettings email={email} signOutBusy={signOutBusy} signOutError={signOutError} onLogout={onLogout}/>
        <AccountSessions accountId={accountId} email={email} onSignedOut={onSignedOut}/>
      </>;
      break;
    case "about":
      panel = <AboutSettings navigate={navigate}/>;
      break;
    default:
      panel = <ProfileForm initial={profile} onSave={onSaveProfile} settings/>;
  }

  return <main className="screen-page settings-page" tabIndex={-1} ref={page}>
    <div className="settings-content">
      <header className="settings-header">
        <div><h1>Settings</h1><p>Make JoySide AI feel right for you.</p></div>
        <div className="settings-signed-in">
          <span className="settings-monogram" aria-hidden="true">{Array.from(profile.preferred_name.trim())[0]?.toUpperCase()}</span>
          <div><strong>{profile.preferred_name}</strong><small>{email}</small></div>
        </div>
      </header>
      <div className="settings-layout">
        {mobile ? <label className="settings-mobile-nav">Settings section
          <select value={section.id} onChange={event => navigate("settings", { search: sectionSearch(event.target.value) })}>
            {settingsSections.map(item => <option key={item.id} value={item.id}>{item.label}</option>)}
          </select>
        </label> : <nav className="settings-nav" aria-label="Settings sections">
          {settingsSections.map(item => <ScreenLink key={item.id} to="settings" search={sectionSearch(item.id)} navigate={navigate}
            aria-current={item.id === section.id ? "page" : undefined}>
            <Icon name={item.icon} size={18}/><span>{item.label}</span>{item.id === section.id && <Icon className="settings-nav-arrow" name="chevron" size={14}/>}
          </ScreenLink>)}
        </nav>}
        <div className="settings-panels" key={section.id} ref={content} tabIndex={-1} role="region" aria-label={section.label}>{panel}</div>
      </div>
    </div>
  </main>;
}
