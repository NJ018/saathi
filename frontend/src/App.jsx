import { useEffect, useRef, useState } from "react";
import Landing from "./components/Landing";
import PersonaPicker from "./components/PersonaPicker";
import AppShell from "./components/AppShell";
import ChatWindow from "./components/ChatWindow";
import VoiceRecorder from "./components/VoiceRecorder";
import Conversations from "./components/Conversations";
import Dialog from "./components/Dialog";
import MemoryManager from "./components/MemoryManager";
import SignIn from "./components/SignIn";
import { Icon } from "./components/Ui";
import { getAccount, getPersonas, sendText, sendVoice, signOut, SESSION_CHANGED } from "./api/client";
import { loadChats, loadPreferences, PERSONA_DETAILS, readStored, writeStored } from "./lib/state";

function message(from, text, extra = {}) { return { id: crypto.randomUUID(), from, text, createdAt: Date.now(), ...extra }; }

export default function App() {
  const [account, setAccount] = useState();
  const [entryPage, setEntryPage] = useState("home");
  const sessionRevision = useRef(0);

  useEffect(() => {
    async function refreshAccount(event) {
      const revision = ++sessionRevision.current;
      try {
        const restored = await getAccount();
        if (revision === sessionRevision.current) setAccount(restored);
      } catch {
        // A temporary network failure should leave the current screen usable.
        if (revision === sessionRevision.current) {
          setAccount(previous => event?.type === SESSION_CHANGED ? null : previous ?? null);
        }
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

  function changeAccount(next, page) {
    sessionRevision.current++;
    setEntryPage(page);
    setAccount(next);
  }

  if (account === undefined) return <main className="empty-workspace" role="status">Opening Saathi…</main>;
  return <Saathi key={account?.id || "guest"} account={account} initialPage={entryPage} onAccountChange={changeAccount}/>;
}

function Saathi({ account, initialPage, onAccountChange }) {
  const [page, setPage] = useState(initialPage);
  const [personas, setPersonas] = useState([]);
  const [loading, setLoading] = useState(true);
  const [apiError, setApiError] = useState("");
  const [reload, setReload] = useState(0);
  const [isAdult, setIsAdult] = useState(false);
  const preferencesKey = `saathi_preferences:${account?.id}`;
  const chatsKey = `saathi_chats:${account?.id}`;
  const nameKey = `saathi_name:${account?.id}`;
  const [preferences, setPreferences] = useState(() => loadPreferences(undefined, preferencesKey));
  const [chats, setChats] = useState(() => preferences.remember ? loadChats(undefined, chatsKey) : []);
  const [selectedId, setSelectedId] = useState(null);
  const [busyId, setBusyId] = useState(null);
  const busy = useRef(false);
  const [dialog, setDialog] = useState(null);
  const [name, setName] = useState(() => { const value = readStored(nameKey, ""); return typeof value === "string" ? value : ""; });
  const [profileDraft, setProfileDraft] = useState("");
  const [logoutBusy, setLogoutBusy] = useState(false);
  const [logoutError, setLogoutError] = useState("");
  const [storageWarning, setStorageWarning] = useState(false);
  const selected = chats.find(chat => chat.id === selectedId);
  const persona = personas.find(item => item.key === selected?.personaKey) || personas[0];

  useEffect(() => { let current = true; setLoading(true); setApiError(""); getPersonas().then(value => { if (!Array.isArray(value)) throw new Error("The companion list couldn’t be loaded."); if (current) setPersonas(value); }).catch(error => { if (current) setApiError(error.message); }).finally(() => { if (current) setLoading(false); }); return () => { current = false; }; }, [reload]);
  useEffect(() => {
    if (!account) return;
    writeStored(preferencesKey, preferences);
    const saved = writeStored(chatsKey, preferences.remember ? chats : []);
    setStorageWarning(!saved);
  }, [account, chats, preferences, chatsKey, preferencesKey]);
  useEffect(() => { if (["home", "companions"].includes(page)) window.scrollTo(0, 0); }, [page]);

  function pick(item, fresh = false) {
    if (item.adults_only && !isAdult) { setPage("companions"); return; }
    if (!account) { setDialog("signin"); return; }
    const existing = !fresh && chats.filter(chat => chat.personaKey === item.key).sort((a, b) => b.updatedAt - a.updatedAt)[0];
    if (existing) setSelectedId(existing.id);
    else { const chat = { id: crypto.randomUUID(), personaKey: item.key, updatedAt: Date.now(), messages: [message("bot", PERSONA_DETAILS[item.key].greeting)] }; setChats(previous => [...previous, chat]); setSelectedId(chat.id); }
    setPage("chat");
  }
  function navigate(next, section) { if (section) { setPage(next); requestAnimationFrame(() => document.getElementById(section)?.scrollIntoView({ behavior: "smooth" })); return; } if (["chat", "voice"].includes(next) && !selected) { if (personas[0]) { pick(personas[0]); if (next === "voice") setPage("voice"); } else setPage("companions"); return; } setPage(next); }
  function updateChat(id, additions) { setChats(previous => previous.map(chat => chat.id === id ? { ...chat, updatedAt: Date.now(), messages: [...chat.messages, ...additions] } : chat)); }
  async function run(text, blob) {
    if (!selected || !persona || busy.current) return;
    if (persona.adults_only && !isAdult) { setPage("companions"); return; }
    const id = selected.id;
    const fields = { persona: persona.key, is_adult: isAdult, user_name: name, conversation_id: id, remember: preferences.remember, voice_replies: preferences.voiceReplies, save_details: preferences.saveDetails };
    busy.current = true; setBusyId(id); setPage("chat");
    if (text) updateChat(id, [message("me", text)]);
    try {
      const response = blob ? await sendVoice(blob, fields, account.id) : await sendText({ ...fields, message: text }, account.id);
      const additions = [];
      if (response.transcript) additions.push(message("me", response.transcript, { voice: true }));
      if (response.ai_notice) additions.push(message("system", response.ai_notice));
      additions.push(message("bot", response.reply, { audio: response.audio_b64, crisis: response.crisis }));
      updateChat(id, additions);
    } catch (error) { updateChat(id, [message("system", error.message, { error: true })]); }
    finally { busy.current = false; setBusyId(null); }
  }
  async function logout() {
    setLogoutBusy(true);
    setLogoutError("");
    try {
      await signOut(account.id);
      onAccountChange(null, "home");
    } catch (error) {
      setLogoutError(error.message);
    } finally {
      setLogoutBusy(false);
    }
  }
  function openChat(chat) { const item = personas.find(p => p.key === chat.personaKey); if (!item) return; if (item.adults_only && !isAdult) { setPage("companions"); return; } setSelectedId(chat.id); setPage("chat"); }
  const common = { account, onNavigate: navigate, onProfile: () => {
    setProfileDraft(name);
    setLogoutError("");
    setDialog(account ? "profile" : "signin");
  } };
  let screen;
  if (page === "home") screen = <Landing {...common}/>;
  else if (page === "companions") screen = <PersonaPicker {...common} personas={personas} isAdult={isAdult} onAdultChange={setIsAdult} onPick={pick} loading={loading} error={apiError} onRetry={() => setReload(value => value + 1)}/>;
  else screen = <AppShell {...common} page={page} persona={persona} personas={personas} isAdult={isAdult} onPick={pick} onHelp={() => setDialog("help")}>
    {page === "voice" && persona ? <VoiceRecorder key={selectedId} persona={persona} busy={Boolean(busyId)} onCancel={() => navigate("chat")} onRecorded={blob => run(null, blob)}/> : ["conversations", "preferences"].includes(page) ? <Conversations page={page} chats={chats} preferences={preferences} onPreferences={change => setPreferences(previous => ({ ...previous, ...change, ...(change.remember === false ? { saveDetails: false } : {}) }))} onOpen={openChat} onNew={() => navigate("companions")} onManage={() => setDialog("memory")}/> : persona && selected ? <ChatWindow key={selected.id} persona={persona} messages={selected.messages} busy={Boolean(busyId)} typing={busyId === selected.id} onSend={text => run(text)} onVoice={() => navigate("voice")} onInfo={() => setDialog("help")} speed={preferences.speed}/> : <div className="empty-workspace"><p>Choose a companion to get comfortable with.</p><button className="button primary" onClick={() => navigate("companions")}>Find your Saathi</button></div>}
  </AppShell>;
  return <>{screen}{storageWarning && <div className="storage-warning" role="status">Your browser couldn’t save this conversation. It will remain available while this page is open.</div>}{dialog === "signin" && <SignIn onClose={() => setDialog(null)} onSignedIn={next => onAccountChange(next, page)}/>}{dialog && dialog !== "signin" && <Dialog title={dialog === "profile" ? "Make yourself at home" : dialog === "memory" ? "A fresh start, whenever you need" : "A little about your Saathi"} onClose={() => setDialog(null)}>
    {dialog === "profile" ? <form onSubmit={event => { event.preventDefault(); writeStored(nameKey, profileDraft.trim()); setName(profileDraft.trim()); setDialog(null); }}><p>Signed in as {account.email}</p><p>A name can make this space feel a little more like yours. This profile is saved on this device.</p><label className="setting-field">What should we call you?<input value={profileDraft} maxLength={50} onChange={e => setProfileDraft(e.target.value)} placeholder="Your name (optional)"/></label><button className="button primary" type="submit">Save my space <Icon name="heart" size={16}/></button><button className="button soft" type="button" onClick={logout} disabled={logoutBusy}>Sign out</button>{logoutError && <p role="alert">{logoutError}</p>}</form> : dialog === "memory" ? <><MemoryManager accountId={account.id} personas={personas} defaultPersona={persona?.key}/><hr/><p>You can also clear the chat history on this device. The next conversation will have a fresh history. Separately saved details remain available until you forget them above or disable saved-detail consent.</p><p className="muted">This doesn’t delete usage records or previously stored data on the server.</p><button className="button soft" onClick={() => setDialog(null)}>Keep my conversations</button><button className="button primary" disabled={Boolean(busyId)} onClick={() => { setChats([]); setSelectedId(null); writeStored(chatsKey, []); setDialog(null); navigate("companions"); }}>Clear saved chats</button></> : <><p>Saathi is an AI companion for everyday emotional support. It can listen, reflect, and help you talk things through. It isn’t a human or a licensed professional.</p><p>You can type or record a message. For a spoken reply, ask “send me a voice note.” Counsellor and crisis responses stay in text.</p><button className="button primary" onClick={() => setDialog(null)}>Got it</button></>}
  </Dialog>}</>;
}
