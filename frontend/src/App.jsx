import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import Landing from "./components/Landing";
import AppLayout from "./components/AppLayout";
import ChatDashboard from "./components/ChatDashboard";
import ChatWindow from "./components/ChatWindow";
import CompanionPanel from "./components/CompanionPanel";
import HomeScreen from "./components/HomeScreen";
import VoiceLounge from "./components/VoiceLounge";
import GroupChats from "./components/groups/GroupChats";
import DiaryScreen from "./components/diary/DiaryScreen";
import MoodInsights from "./components/mood/MoodInsights";
import MemoryLane from "./components/memory/MemoryLane";
import RelaxTogether from "./components/relax/RelaxTogether";
import PlayTogether from "./components/games/PlayTogether";
import SettingsScreen from "./components/settings/SettingsScreen";
import Dialog from "./components/Dialog";
import MemoryManager from "./components/MemoryManager";
import SignIn from "./components/SignIn";
import Onboarding, { ProfileForm } from "./components/Profile";
import { Icon } from "./components/Ui";
import { getAccount, getPersonas, getProfile, saveProfile, sendText, sendVoice, signOut, SESSION_CHANGED } from "./api/client";
import { buildCompanionList, loadChats, loadPreferences, readStored, writeStored } from "./lib/state";
import useAppearance from "./lib/useAppearance";
import { screens, useScreenRoute } from "./lib/routes";

const MOBILE_LAYOUT = "(max-width: 760px)";

function message(from, text, extra = {}) {
  return { id: crypto.randomUUID(), from, text, createdAt: Date.now(), ...extra };
}

function useMobileLayout() {
  const [mobile, setMobile] = useState(() => window.matchMedia?.(MOBILE_LAYOUT).matches ?? false);
  useEffect(() => {
    const query = window.matchMedia?.(MOBILE_LAYOUT);
    if (!query) return;
    const update = () => setMobile(query.matches);
    query.addEventListener("change", update);
    update();
    return () => query.removeEventListener("change", update);
  }, []);
  return mobile;
}

export default function App() {
  const [account, setAccount] = useState();
  const [signingIn, setSigningIn] = useState(false);
  const [route, navigate, search] = useScreenRoute();
  const sessionRevision = useRef(0);

  useEffect(() => {
    async function refreshAccount(event) {
      const revision = ++sessionRevision.current;
      try {
        const restored = await getAccount();
        if (revision === sessionRevision.current) setAccount(restored);
      } catch {
        if (revision === sessionRevision.current && !event) setAccount(current => current ?? null);
      }
    }
    refreshAccount();
    window.addEventListener("focus", refreshAccount);
    window.addEventListener(SESSION_CHANGED, refreshAccount);
    return () => {
      sessionRevision.current++;
      window.removeEventListener("focus", refreshAccount);
      window.removeEventListener(SESSION_CHANGED, refreshAccount);
    };
  }, []);

  function changeAccount(next) {
    sessionRevision.current++;
    setSigningIn(false);
    navigate(next ? "chats" : null, { replace: true });
    setAccount(next);
  }

  if (account === undefined) return <main className="empty-workspace" role="status">Opening Saathi…</main>;
  if (account) return <Saathi key={account.id} account={account} route={route} search={search} navigate={navigate} onAccountChange={changeAccount}/>;
  return <>
    <Landing onSignIn={() => setSigningIn(true)}/>
    {signingIn && <SignIn onClose={() => setSigningIn(false)} onSignedIn={changeAccount}/>}
  </>;
}

function Saathi({ account, route, search, navigate, onAccountChange }) {
  const accountId = account.id;
  const preferencesKey = `saathi_preferences:${accountId}`;
  const chatsKey = `saathi_chats:${accountId}`;
  const [personas, setPersonas] = useState([]);
  const [loading, setLoading] = useState(true);
  const [apiError, setApiError] = useState("");
  const [reload, setReload] = useState(0);
  const [profile, setProfile] = useState();
  const [profileError, setProfileError] = useState("");
  const [profileReload, setProfileReload] = useState(0);
  const [logoutBusy, setLogoutBusy] = useState(false);
  const [logoutError, setLogoutError] = useState("");
  const [dialog, setDialog] = useState(null);
  const [storageWarning, setStorageWarning] = useState(false);
  const [preferences, setPreferences] = useState(() => loadPreferences(undefined, preferencesKey));
  const [savedChats, setSavedChats] = useState(() => loadChats(undefined, chatsKey));
  const [temporaryChats, setTemporaryChats] = useState([]);
  const [chats, setChats] = preferences.remember ? [savedChats, setSavedChats] : [temporaryChats, setTemporaryChats];
  const [selection, setSelection] = useState(null);
  const [mobileChatOpen, setMobileChatOpen] = useState(false);
  const [loungeReading, setLoungeReading] = useState(false);
  const pending = useRef(new Map());
  const sentRecordings = useRef(new Map());
  const [pendingTurns, setPendingTurns] = useState(pending.current);
  const readingThread = useRef(null);
  const mobile = useMobileLayout();
  useAppearance(preferences.theme);
  const { rows, partnerOptions, partnerKey } = useMemo(
    () => buildCompanionList(personas, profile, chats, preferences.partner),
    [personas, profile, chats, preferences.partner],
  );
  const memoryCompanions = useMemo(() => personas.filter(category => !category.adults_only || profile?.age >= 18)
    .flatMap(category => category.characters), [personas, profile?.age]);
  const currentScreen = screens.find(screen => screen.id === (route ?? "chats"));
  const inLounge = currentScreen.id === "voice-lounge";
  const active = rows.find(row => row.character.key === selection?.key) ?? rows.find(row => row.lastMessage)
    ?? (inLounge ? rows.find(row => (row.character.lounge_voices?.length ?? row.character.voice_enabled)) ?? rows[0] : undefined);
  const character = active?.character;
  const selected = (selection?.key === character?.key
    ? active?.threads.find(({ chat }) => chat.id === selection?.id)?.chat : undefined) ?? active?.threads[0]?.chat;
  const gameKey = currentScreen.id === "play-together" ? new URLSearchParams(search).get("companion") : null;
  const gameRow = gameKey ? rows.find(row => row.character.key === gameKey) : undefined;
  const showChat = Boolean(currentScreen.id === "chats" && character && (!mobile || mobileChatOpen));
  const openThreadId = (showChat || (inLounge && loungeReading)) && !dialog ? selected?.id : undefined;
  const pendingTurn = pendingTurns.get(character?.key);
  const responsePending = pendingTurn && pendingTurn.id === selected?.id ? pendingTurn.kind : null;
  const gameSearch = character ? `?${new URLSearchParams({ companion: character.key })}` : "";
  const greeting = useMemo(() => character ? {
    id: "welcome", from: "bot", text: character.greetings[profile?.preferred_language] || character.greetings.english,
  } : null, [character, profile?.preferred_language]);
  const messages = useMemo(() => selected?.messages.length ? selected.messages : greeting ? [greeting] : [], [selected, greeting]);

  useEffect(() => {
    let current = true;
    setLoading(true);
    setApiError("");
    getPersonas().then(value => {
      if (!Array.isArray(value) || value.some(item => !Array.isArray(item.characters))) throw new Error("The companion list couldn’t be loaded.");
      if (current) setPersonas(value);
    }).catch(error => { if (current) setApiError(error.message); }).finally(() => { if (current) setLoading(false); });
    return () => { current = false; };
  }, [reload]);

  useEffect(() => {
    let current = true;
    setProfileError("");
    getProfile(accountId).then(value => { if (current) setProfile(value); })
      .catch(error => { if (current) setProfileError(error.message); });
    return () => { current = false; };
  }, [accountId, profileReload]);

  useEffect(() => {
    if (!route && profile?.age != null) navigate("chats", { replace: true });
  }, [route, profile?.age, navigate]);

  useEffect(() => { setDialog(null); }, [route]);

  useEffect(() => {
    writeStored(preferencesKey, preferences);
  }, [preferences, preferencesKey]);

  useEffect(() => {
    setStorageWarning(!writeStored(chatsKey, savedChats));
  }, [savedChats, chatsKey]);

  useLayoutEffect(() => {
    readingThread.current = openThreadId;
    if (!openThreadId) return;
    function markRead() {
      if (document.visibilityState === "hidden") return;
      setChats(previous => previous.some(chat => chat.id === openThreadId && chat.unread)
        ? previous.map(chat => chat.id === openThreadId ? { ...chat, unread: false } : chat) : previous);
    }
    markRead();
    document.addEventListener("visibilitychange", markRead);
    return () => document.removeEventListener("visibilitychange", markRead);
  }, [openThreadId, setChats]);

  function openCompanion(row) {
    const id = row.threads[0]?.chat.id;
    if (character?.key !== row.character.key || selected?.id !== id) setSelection({ key: row.character.key, id });
    setMobileChatOpen(true);
  }

  function changePreferences(change) {
    if (typeof change.remember === "boolean" && change.remember !== preferences.remember) {
      if (pending.current.size) return;
      for (const chat of temporaryChats) for (const message of chat.messages) sentRecordings.current.delete(message.id);
      setTemporaryChats([]);
      setSelection(character ? { key: character.key } : null);
    }
    if (change.partner && character?.category.key === "partner" && change.partner !== character.key) {
      setSelection(null);
      setMobileChatOpen(false);
    }
    setPreferences(previous => ({ ...previous, ...change, ...(change.remember === false ? { saveDetails: false } : {}) }));
  }

  async function run(text, recording, voiceMode) {
    if (!character || pending.current.has(character.key)) return;
    if (character.category.adults_only && !(profile?.age >= 18)) return;

    const key = character.key;
    const id = selected?.id ?? crypto.randomUUID();
    const fields = { persona: key, conversation_id: id, remember: preferences.remember,
      voice_replies: preferences.voiceReplies, save_details: preferences.saveDetails };
    if (recording && voiceMode) fields.voice_mode = voiceMode;
    const outgoing = text ? [message("me", text)] : [];
    const updatedAt = Date.now();
    pending.current = new Map(pending.current).set(key, { id, kind: recording ? "voice" : "text" });
    setPendingTurns(pending.current);
    setChats(previous => {
      if (selected) return previous.map(chat => chat.id === id
        ? { ...chat, updatedAt, messages: [...(chat.messages.length ? chat.messages : [greeting]), ...outgoing] } : chat);
      return [...previous, { id, personaKey: key, updatedAt, messages: [greeting, ...outgoing] }];
    });

    function append(additions, receivedReply = false) {
      const unread = receivedReply && (readingThread.current !== id || document.visibilityState === "hidden");
      const updatedAt = Date.now();
      setChats(previous => previous.map(chat => chat.id === id ? {
        ...chat, updatedAt, unread: chat.unread || unread, messages: [...chat.messages, ...additions],
      } : chat));
    }

    try {
      const response = recording ? await sendVoice(recording.blob, fields, accountId) : await sendText({ ...fields, message: text }, accountId);
      const additions = [];
      if (response.transcript) {
        const transcript = message("me", response.transcript, { voice: true });
        if (recording) sentRecordings.current.set(transcript.id, recording);
        additions.push(transcript);
      }
      if (response.ai_notice) additions.push(message("system", response.ai_notice));
      additions.push(message("bot", response.reply, { audio: response.audio_b64, crisis: response.crisis }));
      append(additions, true);
      return response;
    } catch (error) {
      append([message("system", error.message, { error: true })]);
      return { error: error.message };
    } finally {
      pending.current = new Map(pending.current);
      pending.current.delete(key);
      setPendingTurns(pending.current);
    }
  }

  async function logout() {
    setLogoutBusy(true);
    setLogoutError("");
    try { await signOut(accountId); onAccountChange(null); }
    catch (error) { setLogoutError(error.message); }
    finally { setLogoutBusy(false); }
  }

  async function updateProfile(values) {
    const saved = await saveProfile(accountId, values);
    if (profile?.age == null) navigate("chats", { replace: true });
    if (saved.age < 18 && character?.category.adults_only) {
      setSelection(null);
      setMobileChatOpen(false);
    }
    setProfile(saved);
    setDialog(null);
  }

  function openProfile() {
    setLogoutError("");
    setDialog("profile");
  }

  function clearChats() {
    if (pending.current.size) return "Wait for the current reply before clearing saved chats.";
    if (!writeStored(chatsKey, [])) return "This browser couldn’t clear your saved chats.";
    for (const chat of savedChats) for (const message of chat.messages) sentRecordings.current.delete(message.id);
    setSavedChats([]);
    if (preferences.remember) {
      setSelection(null);
      setMobileChatOpen(false);
    }
    return "";
  }

  if (profile === undefined) return <main className="profile-loading">
    {profileError ? <><p role="alert">{profileError}</p><button className="button primary" onClick={() => setProfileReload(value => value + 1)}>Try again</button><button className="text-button" onClick={logout} disabled={logoutBusy}>Sign out</button>{logoutError && <p role="alert">{logoutError}</p>}</> : <p role="status">Opening your profile…</p>}
  </main>;
  if (profile?.age == null) {
    const oldName = readStored(`saathi_name:${accountId}`, "");
    return <Onboarding email={account.email} initial={{ ...profile, preferred_name: profile?.preferred_name || (typeof oldName === "string" ? oldName : "") }} onSave={updateProfile} onSignOut={logout} signingOut={logoutBusy} signOutError={logoutError}/>;
  }

  let screen;
  if (currentScreen.id === "chats") {
    screen = <ChatDashboard rows={rows} activeKey={character?.key} openThreadId={openThreadId} mobileChatOpen={mobile && showChat}
      onOpen={openCompanion} onProfile={openProfile}
      loading={loading} error={apiError} onRetry={() => setReload(value => value + 1)}>
      {showChat ? <ChatWindow key={`${character.key}:${selection?.key === character.key ? selection.id ?? "" : ""}`}
        persona={character} messages={messages} threads={active.threads} selectedId={selected?.id}
        busy={Boolean(pendingTurn)} responsePending={responsePending} sentRecordings={sentRecordings.current}
        onSend={text => run(text)} onRecorded={(blob, seconds) => run(null, { blob, seconds })}
        onThread={id => setSelection({ key: character.key, id })}
        onBack={() => setMobileChatOpen(false)} onInfo={() => setDialog("companion")} mobile={mobile}
        navigate={navigate} gameSearch={gameSearch}
        voiceReplies={preferences.voiceReplies} onVoiceReplies={() => changePreferences({ voiceReplies: !preferences.voiceReplies })}
        speed={preferences.speed}/>
        : <main className="chat-welcome"><div><span className="welcome-icon"><Icon name="chat" size={33}/></span>
          <h1>Welcome, {profile.preferred_name}</h1><p>Choose a companion from the sidebar to start chatting.</p>
        </div></main>}
    </ChatDashboard>;
  } else if (currentScreen.id === "home") {
    screen = <HomeScreen profile={profile} accountId={accountId} rows={rows} loading={loading} error={apiError}
      onRetry={() => setReload(value => value + 1)} navigate={navigate}
      onOpenChat={row => { openCompanion(row); navigate("chats"); }}/>;
  } else if (inLounge) {
    const loungeKey = selection?.key === character?.key ? selection?.id ?? "" : "";
    screen = <VoiceLounge persona={character} roomKey={`${character?.key}:${loungeKey}`} rows={rows}
      loading={loading} error={apiError} onRetry={() => setReload(value => value + 1)}
      thread={selected} threads={active?.threads} busy={Boolean(pendingTurn)} voicePending={responsePending === "voice"}
      preferences={preferences} recordings={sentRecordings.current}
      onChangePreferences={changePreferences} onReading={setLoungeReading}
      onPin={() => { if (selection?.key !== character.key) setSelection({ key: character.key }); }}
      onCompanion={key => setSelection({ key })} onThread={id => setSelection({ key: character.key, id })}
      onSend={(recording, mode) => run(null, recording, mode)}/>;
  } else if (currentScreen.id === "group-chats") {
    screen = <GroupChats companions={rows.map(row => row.character)} profileName={profile.preferred_name}
      mobile={mobile} loading={loading} error={apiError} onRetry={() => setReload(value => value + 1)}/>;
  } else if (currentScreen.id === "my-diary") {
    screen = <DiaryScreen accountId={accountId} rows={rows} mobile={mobile} loading={loading} error={apiError}
      onRetry={() => setReload(value => value + 1)} onChat={row => { openCompanion(row); navigate("chats"); }}/>;
  } else if (currentScreen.id === "mood-insights") {
    screen = <MoodInsights rows={rows} loading={loading} error={apiError} navigate={navigate}
      onRetry={() => setReload(value => value + 1)} onChat={row => { openCompanion(row); navigate("chats"); }}/>;
  } else if (currentScreen.id === "memory-lane") {
    screen = <MemoryLane accountId={accountId} companions={memoryCompanions} preferences={preferences} onPreferences={changePreferences}
      loading={loading} error={apiError} onRetry={() => setReload(value => value + 1)} navigate={navigate}/>;
  } else if (currentScreen.id === "settings") {
    screen = <SettingsScreen profile={profile} email={account.email} preferences={preferences} rows={rows} partnerOptions={partnerOptions}
      partnerKey={partnerKey} savedChatCount={savedChats.length} chatBusy={pendingTurns.size > 0} signOutBusy={logoutBusy} signOutError={logoutError}
      search={search} mobile={mobile} navigate={navigate} onSaveProfile={updateProfile} onPreferences={changePreferences} onManage={() => setDialog("memory")}
      onClearChats={clearChats} onLogout={logout} onChat={row => { openCompanion(row); navigate("chats"); }}
      companionsLoading={loading} companionsError={apiError} onRetryCompanions={() => setReload(value => value + 1)}/>;
  } else if (currentScreen.id === "play-together") {
    screen = <PlayTogether key={gameKey ?? "games"} companions={rows.map(row => row.character)} companion={gameRow?.character}
      profileName={profile.preferred_name} loading={loading} error={apiError} onRetry={() => setReload(value => value + 1)} onReturnToChat={() => {
      if (character?.key !== gameRow.character.key) openCompanion(gameRow);
      else setMobileChatOpen(true);
      navigate("chats");
    }}/>;
  } else if (currentScreen.id === "relax-together") {
    screen = <RelaxTogether companions={rows.map(row => row.character)} loading={loading} error={apiError}
      onRetry={() => setReload(value => value + 1)} reduceMotion={preferences.relaxReduceMotion}
      onMotion={value => changePreferences({ relaxReduceMotion: value })}/>;
  }

  return <>
    <AppLayout route={currentScreen.id} navigate={navigate} mobile={mobile} chatOpen={mobile && showChat}>{screen}</AppLayout>
    {storageWarning && <div className="storage-warning" role="status">Your browser couldn’t save this conversation. It will remain available while this page is open.</div>}
    {dialog === "profile" && <Dialog title="Your profile" onClose={() => setDialog(null)}>
      <p>Signed in as {account.email}. Your profile is saved to your account.</p>
      <ProfileForm initial={profile} onSave={updateProfile}/>
      <button className="text-button profile-signout" type="button" onClick={logout} disabled={logoutBusy}>Sign out</button>
      {logoutError && <p role="alert">{logoutError}</p>}
    </Dialog>}
    {dialog === "memory" && <Dialog title="Manage memory" onClose={() => setDialog(null)}>
      <MemoryManager accountId={accountId} companions={memoryCompanions} defaultPersona={character?.key}/>
    </Dialog>}
    {dialog === "companion" && character && <CompanionPanel persona={character} onClose={() => setDialog(null)}
      navigate={navigate} gameSearch={gameSearch}/>}
  </>;
}
