import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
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
import { KeepMoment } from "./components/memory/KeepDialogs";
import SignIn from "./components/SignIn";
import Onboarding, { ProfileForm } from "./components/Profile";
import { Icon } from "./components/Ui";
import { getAccount, getPersonas, getProfile, restartConversation, saveProfile, sendText, sendVoice, signOut, SESSION_CHANGED } from "./api/client";
import { buildCompanionList, consentForRequest, indexCharacters, loadPreferences, readStored, sameChoices,
  withStoredChoices, writeStored } from "./lib/state";
import { chatsKey as chatsKeyFor, contextGeneration, deletionsKey, loadSavedChats, mergeChats, readChats, readDeletions,
  recordDeletion, writeChats } from "./lib/chatStore";
import { beginAccount, page as devicePage, removedKey, removedSinceStart } from "./lib/deviceData";
import { readStatusToken, statusPage } from "./lib/accountDeletion";
import { abortable, abortError, automaticRetry, CLIENT_TIMEOUT_MS, conversationHistory, failureFor, isOffline, placeReply,
  sleep, whenOnline } from "./lib/turns";
import useAppearance from "./lib/useAppearance";
import { screenFor, useScreenRoute } from "./lib/routes";
import { playSearch } from "./lib/games/tictactoe";
import { readScrapbook, removeRecords } from "./lib/scrapbook/store";
import { createHomeCache } from "./lib/home/cache";
import { favouriteKeys } from "./lib/home/selectors";

// Home's cached summaries a screen can change: leaving that screen drops them, so Home asks again.
const HOME_SECTIONS_CHANGED_BY = {
  "play-together": ["games"], "relax-together": ["relaxCurrent", "relaxLast"], "group-chats": ["groups"],
  "my-diary": ["diary"], settings: ["diary"],
};

const MOBILE_LAYOUT = "(max-width: 760px)";
const SETTINGS_CHANGED = "“Remember our conversations” was changed in another tab, so this message wasn’t sent. Check the setting, then send it again.";
const FRESH_START = "This chat started fresh: its earlier context on JoySide AI’s server was deleted, so the companion doesn’t remember what came before.";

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

  if (account === undefined) return <main className="empty-workspace" role="status">Opening JoySide AI…</main>;
  if (account) return <Saathi key={account.id} account={account} route={route} search={search} navigate={navigate} onAccountChange={changeAccount}/>;
  // A deletion asked for in this tab whose answer was lost signs the tab out; its status is still here.
  const deletionAsked = readStatusToken() !== null;
  return <>
    {deletionAsked && <p className="deletion-pending" role="status">An account deletion was asked for in this tab.{" "}
      <a href={statusPage()}>See how it’s going</a></p>}
    <Landing onSignIn={() => setSigningIn(true)}/>
    {signingIn && <SignIn onClose={() => setSigningIn(false)} onSignedIn={changeAccount}/>}
  </>;
}

function Saathi({ account, route, search, navigate, onAccountChange }) {
  const accountId = account.id;
  // Before anything is written: a tab open before this account's data was removed here can't write it back.
  useState(() => beginAccount(accountId));
  const preferencesKey = `saathi_preferences:${accountId}`;
  const chatsKey = chatsKeyFor(accountId);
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
  // The chat message being kept as a moment, and a message to show when a moment's chat is opened.
  const [keeping, setKeeping] = useState(null);
  const [focusMessage, setFocusMessage] = useState(null);
  const clearFocusMessage = useCallback(() => setFocusMessage(null), []);
  // A new diary entry Mood Insights asked for. Kept in memory for this account only (this component is
  // remounted for another account) and dropped once My Diary uses it or another screen opens.
  const [diaryIntent, setDiaryIntent] = useState(null);
  const [storageWarning, setStorageWarning] = useState(false);
  const [settingsNotice, setSettingsNotice] = useState(false);
  const [preferences, setPreferences] = useState(() => loadPreferences(undefined, preferencesKey));
  const latestPreferences = useRef(preferences);
  latestPreferences.current = preferences;
  // The choices changed in this tab since the last write, and whether the next change of `preferences` only
  // took on another tab's choices (and so mustn't be written back).
  const changedHere = useRef(new Set());
  const followedOtherTab = useRef(false);
  const [savedChats, setSavedChats] = useState(() => loadSavedChats(accountId));
  // The saved chats as last written or taken from storage. They are written once on loading too: a turn
  // marked failed there loses, by its older time, to the reply another tab may still be waiting for.
  const writtenChats = useRef(null);
  const [temporaryChats, setTemporaryChats] = useState([]);
  const latestTemporaryChats = useRef(temporaryChats);
  latestTemporaryChats.current = temporaryChats;
  const [chats, setChats] = preferences.remember ? [savedChats, setSavedChats] : [temporaryChats, setTemporaryChats];
  const [selection, setSelection] = useState(null);
  const [mobileChatOpen, setMobileChatOpen] = useState(false);
  const [loungeReading, setLoungeReading] = useState(false);
  const pending = useRef(new Map());
  const turnControllers = useRef(new Map());
  const sentRecordings = useRef(new Map());
  const restarting = useRef(false);
  const [pendingTurns, setPendingTurns] = useState(pending.current);
  const readingThread = useRef(null);
  const mobile = useMobileLayout();
  // Home's server summaries for this account only; this component is remounted for another account.
  const [homeCache] = useState(() => createHomeCache());
  useEffect(() => () => homeCache.clear(), [homeCache]);
  useAppearance(preferences.theme, preferences.reduceMotion);
  const { rows, partnerOptions, partnerKey } = useMemo(
    () => buildCompanionList(personas, profile, chats, preferences.partner),
    [personas, profile, chats, preferences.partner],
  );
  const characters = useMemo(() => indexCharacters(personas), [personas]);
  const favourites = useMemo(() => favouriteKeys(preferences.favourites, characters), [preferences.favourites, characters]);
  const memoryCompanions = useMemo(() => personas.filter(category => !category.adults_only || profile?.age >= 18)
    .flatMap(category => category.characters), [personas, profile?.age]);
  // Every companion, for showing group members the account can no longer talk to as unavailable.
  const roster = useMemo(() => personas.flatMap(category => category.characters
    .map(character => ({ ...character, adultsOnly: Boolean(category.adults_only) }))), [personas]);
  const currentScreen = screenFor(route ?? "chats");
  // Leaving a screen that can change one of Home's summaries forgets it. This runs while rendering, before Home
  // mounts and reads the cache (its effects run before App's); forgetting twice only costs one more request.
  const shownScreen = useRef(currentScreen.id);
  if (shownScreen.current !== currentScreen.id) {
    const left = shownScreen.current;
    shownScreen.current = currentScreen.id;
    if (HOME_SECTIONS_CHANGED_BY[left]) homeCache.forget(...HOME_SECTIONS_CHANGED_BY[left]);
  }
  // Also when leaving Mood Insights was refused, so an intent never waits for a later visit to My Diary.
  useEffect(() => { if (diaryIntent && currentScreen.id !== "my-diary") setDiaryIntent(null); }, [currentScreen.id, diaryIntent]);
  const inLounge = currentScreen.id === "voice-lounge";
  const active = rows.find(row => row.character.key === selection?.key) ?? rows.find(row => row.lastMessage)
    ?? (inLounge ? rows.find(row => (row.character.lounge_voices?.length ?? row.character.voice_enabled)) ?? rows[0] : undefined);
  const character = active?.character;
  const selected = (selection?.key === character?.key
    ? active?.threads.find(({ chat }) => chat.id === selection?.id)?.chat : undefined) ?? active?.threads[0]?.chat;
  const gameParams = new URLSearchParams(currentScreen.id === "play-together" ? search : "");
  const gameKey = gameParams.get("companion");
  const matchId = gameParams.get("match");
  const gameRow = gameKey ? rows.find(row => row.character.key === gameKey) : undefined;
  const showChat = Boolean(currentScreen.id === "chats" && character && (!mobile || mobileChatOpen));
  const openThreadId = (showChat || (inLounge && loungeReading)) && !dialog ? selected?.id : undefined;
  const pendingTurn = pendingTurns.get(character?.key);
  const responsePending = pendingTurn && pendingTurn.id === selected?.id ? pendingTurn.kind : null;
  const responseWaiting = Boolean(responsePending && pendingTurn.waiting);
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

  // Leaving the account (sign-out or switch) stops waiting for its replies. A turn
  // left "sending" is shown as interrupted, with a retry, when the chats load again.
  useEffect(() => {
    const controllers = turnControllers.current;
    return () => { for (const controller of controllers.values()) controller.abort("closed"); };
  }, []);

  // The preferences stored for this account, or null if there are none or the browser won't read them (then
  // this tab's own choices stand).
  const storedPreferences = useCallback(() => {
    try { if (globalThis.localStorage.getItem(preferencesKey) === null) return null; } catch { return null; }
    return loadPreferences(undefined, preferencesKey);
  }, [preferencesKey]);

  // Write only what this tab changed, keep what other tabs stored for everything else, and show it here.
  useEffect(() => {
    const followed = followedOtherTab.current;
    followedOtherTab.current = false;
    if (followed && !changedHere.current.size) return;
    const stored = storedPreferences();
    const next = stored ? withStoredChoices(preferences, stored, changedHere.current) : preferences;
    changedHere.current = new Set();
    writeStored(preferencesKey, next);
    if (!sameChoices(next, preferences)) {
      followedOtherTab.current = true;
      setPreferences(next);
    }
  }, [preferences, preferencesKey, storedPreferences]);

  // Another tab changed a choice: follow it here without writing anything back. Choices this tab changed but
  // hasn't written yet stay. A tab that was asleep checks again when it is shown.
  const followPreferences = useCallback(() => {
    const stored = storedPreferences();
    if (!stored || sameChoices(withStoredChoices(latestPreferences.current, stored, changedHere.current), latestPreferences.current)) return;
    followedOtherTab.current = true;
    setPreferences(previous => withStoredChoices(previous, stored, changedHere.current));
  }, [storedPreferences]);

  // Take what other tabs stored into this tab's saved chats (dropping anything deleted), keeping what only this
  // tab has; the write below then stores that too. A conversation open here is read.
  const followChats = useCallback(() => {
    setSavedChats(previous => {
      const merged = mergeChats(readChats(accountId), previous, readDeletions(accountId));
      const open = document.visibilityState !== "hidden" && readingThread.current;
      return merged.some(chat => chat.id === open && chat.unread)
        ? merged.map(chat => chat.id === open ? { ...chat, unread: false } : chat) : merged;
    });
  }, [accountId]);

  useEffect(() => {
    function stored(event) {
      if ((event.key === null || event.key === removedKey(accountId)) && removedSinceStart(accountId)) { devicePage.reload(); return; }
      if (event.key === null || event.key === preferencesKey) followPreferences();
      if (event.key === null || event.key === chatsKey || event.key === deletionsKey(accountId)) followChats();
    }
    function shown() {
      if (document.visibilityState === "hidden") return;
      if (removedSinceStart(accountId)) { devicePage.reload(); return; }
      followPreferences();
      followChats();
    }
    window.addEventListener("storage", stored);
    window.addEventListener("focus", shown);
    window.addEventListener("pageshow", shown);
    document.addEventListener("visibilitychange", shown);
    return () => {
      window.removeEventListener("storage", stored);
      window.removeEventListener("focus", shown);
      window.removeEventListener("pageshow", shown);
      document.removeEventListener("visibilitychange", shown);
    };
  }, [accountId, chatsKey, preferencesKey, followPreferences, followChats]);

  // Store this tab's saved chats merged with what other tabs stored meanwhile, never replacing them.
  useEffect(() => {
    if (savedChats === writtenChats.current) return;
    const merged = mergeChats(readChats(accountId), savedChats, readDeletions(accountId));
    writtenChats.current = merged;
    setStorageWarning(!writeChats(accountId, merged));
    if (merged !== savedChats) setSavedChats(merged);
  }, [savedChats, accountId]);

  // "Remember our conversations" changed, here or in another tab: temporary chats end, and the companion
  // shown stays open.
  const shownCharacterKey = useRef();
  const rememberShown = useRef(preferences.remember);
  useEffect(() => {
    if (rememberShown.current === preferences.remember) return;
    rememberShown.current = preferences.remember;
    for (const chat of latestTemporaryChats.current) for (const item of chat.messages) sentRecordings.current.delete(item.id);
    setTemporaryChats([]);
    setSelection(shownCharacterKey.current ? { key: shownCharacterKey.current } : null);
  }, [preferences.remember]);
  useEffect(() => { shownCharacterKey.current = character?.key; });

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
    if (typeof change.remember === "boolean" && change.remember !== preferences.remember && pending.current.size) return;
    if (change.partner && character?.category.key === "partner" && change.partner !== character.key) {
      setSelection(null);
      setMobileChatOpen(false);
    }
    // Turning remembering off turns saved details off too, and that is this tab's change as well.
    const effective = { ...change, ...(change.remember === false ? { saveDetails: false } : {}) };
    for (const key of Object.keys(effective)) changedHere.current.add(key);
    setPreferences(previous => ({ ...previous, ...effective }));
  }

  function setPendingTurn(key, value) {
    pending.current = new Map(pending.current);
    if (value) pending.current.set(key, value);
    else pending.current.delete(key);
    setPendingTurns(pending.current);
  }

  // A tab that hasn't yet heard that another tab changed "Remember our conversations" mustn't send under the
  // old choice, or put the message in the wrong kind of chat. It takes on the new choice instead.
  function rememberChanged() {
    const stored = storedPreferences();
    if (!stored || stored.remember === preferences.remember) return false;
    followPreferences();
    setSettingsNotice(true);
    return true;
  }

  // One turn: the user's message (or voice note) and the companion's reply. The turn
  // id lets the server recognise a retry, so a reply is never generated twice. A remembered chat
  // names the generation of its server context it knows; the server refuses an old one.
  async function run(text, recording, voiceMode, retryOf, generation) {
    if (!character || pending.current.has(character.key)) return;
    if (character.category.adults_only && !(profile?.age >= 18)) return;
    if (rememberChanged()) return { error: SETTINGS_CHANGED };
    setSettingsNotice(false);

    const key = character.key;
    const thread = selected;
    // Saved details are read again from storage too: another tab may have just turned them off.
    const consent = consentForRequest(preferences, storedPreferences() ?? preferences);
    // Replies to a saved chat cleared or deleted meanwhile, here or in another tab, are dropped.
    const clearedBefore = preferences.remember ? readDeletions(accountId).generation : undefined;
    const deleted = () => {
      if (clearedBefore === undefined) return false;
      const deletions = readDeletions(accountId);
      return deletions.generation !== clearedBefore || Object.hasOwn(deletions.chats, id);
    };
    const id = thread?.id ?? crypto.randomUUID();
    // A note re-sent from the Voice Lounge carries the turn id of its first attempt.
    const earlier = retryOf ?? (recording?.turnId
      ? thread?.messages.find(item => item.turnId === recording.turnId && item.status === "failed") : undefined);
    const turnId = earlier?.turnId ?? recording?.turnId ?? crypto.randomUUID();
    if (recording) recording.turnId = turnId;
    const mode = voiceMode ?? earlier?.voiceMode;
    let sent;
    if (earlier) {
      const { failure: _failure, ...rest } = earlier;
      sent = { ...rest, status: "sending", changedAt: Date.now() };
    } else {
      sent = message("me", recording ? "Voice note" : text, { turnId, status: "sending",
        ...(recording ? { voice: true, ...(mode ? { voiceMode: mode } : {}) } : {}) });
    }
    if (recording) sentRecordings.current.set(sent.id, recording);
    const fields = { persona: key, conversation_id: id, remember: consent.remember,
      voice_replies: preferences.voiceReplies, save_details: consent.saveDetails, turn_id: turnId };
    if (recording && mode) fields.voice_mode = mode;
    // Temporary chats have no server checkpoint, so recent turns travel with the request.
    if (!consent.remember) fields.history = conversationHistory(thread?.messages ?? [], sent.id);
    else fields.context_generation = generation ?? contextGeneration(thread);
    const updatedAt = Date.now();
    setPendingTurn(key, { id, kind: recording ? "voice" : "text", turnId });
    setChats(previous => {
      if (thread) return previous.map(chat => chat.id === id ? { ...chat, updatedAt, messages: earlier
        ? chat.messages.map(item => item.id === sent.id ? sent : item)
        : [...(chat.messages.length ? chat.messages : [greeting]), sent] } : chat);
      return [...previous, { id, personaKey: key, updatedAt, messages: [greeting, sent] }];
    });

    function updateSent(change) {
      if (deleted()) return;
      setChats(previous => previous.map(chat => chat.id === id ? { ...chat, updatedAt: Date.now(),
        messages: chat.messages.map(item => item.id === sent.id ? { ...change(item), changedAt: Date.now() } : item) } : chat));
    }

    function receive(response) {
      if (deleted()) return;
      const unread = readingThread.current !== id || document.visibilityState === "hidden";
      setChats(previous => previous.map(chat => {
        if (chat.id !== id) return chat;
        const index = chat.messages.findIndex(item => item.id === sent.id);
        const { status: _status, failure: _failure, ...delivered } = chat.messages[index] ?? sent;
        delivered.changedAt = Date.now();
        if (response.transcript) delivered.text = response.transcript;
        if (!response.replayed && index !== -1 && index !== chat.messages.length - 1) delivered.createdAt = Date.now();
        const replies = [...(response.ai_notice ? [message("system", response.ai_notice)] : []),
          message("bot", response.reply, { audio: response.audio_b64, crisis: response.crisis,
            ...(response.forget_request ? { forgetRequest: true } : {}) })];
        return { ...chat, updatedAt: Date.now(), unread: chat.unread || unread,
          ...(Number.isSafeInteger(response.context_generation) ? { contextGeneration: response.context_generation } : {}),
          messages: placeReply(chat.messages, sent.id, delivered, replies, { replayed: response.replayed }) };
      }));
    }

    // Another tab or device started this chat fresh: a retry carries on in its generation.
    function follow(error) {
      if (error?.code !== "conversation_outdated" || !Number.isSafeInteger(error.contextGeneration) || deleted()) return;
      setChats(previous => previous.map(chat => chat.id === id && contextGeneration(chat) < error.contextGeneration
        ? { ...chat, contextGeneration: error.contextGeneration } : chat));
    }

    async function attempt(signal) {
      const request = new AbortController();
      const stop = () => request.abort(signal.reason);
      signal.addEventListener("abort", stop, { once: true });
      const timer = setTimeout(() => request.abort("timeout"), CLIENT_TIMEOUT_MS);
      try {
        const call = recording ? sendVoice(recording.blob, fields, accountId, request.signal)
          : sendText({ ...fields, message: sent.text }, accountId, request.signal);
        return await abortable(call, request.signal);
      } catch (error) {
        throw request.signal.aborted ? abortError(request.signal.reason) : error;
      } finally {
        clearTimeout(timer);
        signal.removeEventListener("abort", stop);
      }
    }

    const controller = new AbortController();
    turnControllers.current.set(key, controller);
    let busyAttempts = 0;
    let networkRetried = false;
    try {
      for (;;) {
        try {
          if (isOffline()) {
            setPendingTurn(key, { ...pending.current.get(key), waiting: true });
            await whenOnline(controller.signal);
            setPendingTurn(key, { ...pending.current.get(key), waiting: false });
          }
          const response = await attempt(controller.signal);
          receive(response);
          return response;
        } catch (error) {
          if (controller.signal.reason === "closed") return { error: "closed" };
          const retry = !controller.signal.aborted && automaticRetry(error, { busyAttempts, networkRetried });
          if (retry) {
            if (retry.kind === "busy") busyAttempts += 1;
            else networkRetried = true;
            try { await sleep(retry.delay, controller.signal); } catch { /* stopped; reported on the next pass */ }
            continue;
          }
          const failure = failureFor(controller.signal.aborted ? abortError(controller.signal.reason) : error,
            { offline: isOffline() });
          follow(error);
          updateSent(item => ({ ...item, status: "failed",
            failure: { ...failure, retryable: failure.retryable && (!item.voice || sentRecordings.current.has(item.id)) } }));
          return { error: failure.text };
        }
      }
    } finally {
      if (turnControllers.current.get(key) === controller) turnControllers.current.delete(key);
      setPendingTurn(key, null);
    }
  }

  function stopWaiting() {
    if (character) turnControllers.current.get(character.key)?.abort("cancelled");
  }

  function retryMessage(failed) {
    const recording = sentRecordings.current.get(failed.id);
    if (failed.voice && !recording) return;
    if (failed.failure?.restart) startFresh(failed, recording);
    else run(failed.text, recording, failed.voiceMode, failed);
  }

  // The user chose to carry on in a chat whose server context was deleted: the server opens a new, empty
  // generation (or says which one another tab already opened), then the message is sent again into it.
  async function startFresh(failed, recording) {
    const thread = selected;
    if (!character || !thread || pending.current.has(character.key) || restarting.current) return;
    restarting.current = true;
    let generation;
    try {
      ({ context_generation: generation } = await restartConversation(accountId, character.key, thread.id));
    } catch (error) {
      if (error.code === "conversation_active" && Number.isSafeInteger(error.contextGeneration)) generation = error.contextGeneration;
      else {
        const failure = failureFor(error, { offline: isOffline() });
        setChats(previous => previous.map(chat => chat.id === thread.id ? { ...chat, messages: chat.messages.map(item =>
          item.id === failed.id ? { ...item, changedAt: Date.now(), failure: { ...failed.failure, text: failure.text } } : item) } : chat));
        return;
      }
    } finally {
      restarting.current = false;
    }
    setChats(previous => previous.map(chat => {
      if (chat.id !== thread.id) return chat;
      const at = chat.messages.findIndex(item => item.id === failed.id);
      const note = message("system", FRESH_START);
      const messages = at === -1 ? [...chat.messages, note] : [...chat.messages.slice(0, at), note, ...chat.messages.slice(at)];
      return { ...chat, contextGeneration: Math.max(generation, contextGeneration(chat)), updatedAt: Date.now(), messages };
    }));
    run(failed.text, recording, failed.voiceMode, failed, generation);
  }

  function discardMessage(failed) {
    if (!selected || failed.status !== "failed") return;
    // Recorded first, so another tab's copy of the message can't bring it back.
    if (preferences.remember && !recordDeletion(accountId, { messages: [failed.id] })) return;
    sentRecordings.current.delete(failed.id);
    setChats(previous => previous.map(chat => chat.id === selected.id
      ? { ...chat, messages: chat.messages.filter(item => item.id !== failed.id) } : chat));
  }

  async function logout() {
    setLogoutBusy(true);
    setLogoutError("");
    try { await signOut(accountId); onAccountChange(null); }
    catch (error) { setLogoutError(error.message); }
    finally { setLogoutBusy(false); }
  }

  function showProfile(next) {
    if (next.age < 18 && character?.category.adults_only) {
      setSelection(null);
      setMobileChatOpen(false);
    }
    setProfile(next);
  }

  async function updateProfile(values) {
    let saved;
    try { saved = await saveProfile(accountId, values); }
    catch (error) {
      // Changed elsewhere since the form opened: show the saved version everywhere, and the form says why.
      if (error.code === "profile_changed" && error.current) showProfile(error.current);
      throw error;
    }
    if (profile?.age == null) navigate("chats", { replace: true });
    showProfile(saved);
    setDialog(null);
  }

  function openProfile() {
    setLogoutError("");
    setDialog("profile");
  }

  // Scrapbook moments kept from this account's saved chats.
  function chatMoments() {
    const store = readScrapbook(accountId);
    if (store.status !== "ready") return [];
    const threads = new Set(savedChats.map(chat => chat.id));
    return store.records.filter(record => record.type === "moment" && threads.has(record.source?.threadId)).map(record => record.id);
  }

  function clearChats({ moments = false } = {}) {
    if (pending.current.size) return "Wait for the current reply before clearing saved chats.";
    const kept = moments ? chatMoments() : [];
    // The clear is recorded before the chats go, so a tab that hasn't caught up, or a reply still on its way,
    // can't store them again. Once it is recorded, the chats are cleared even if removing the list fails.
    if (!recordDeletion(accountId, { all: true })) return "This browser couldn’t clear your saved chats.";
    writeChats(accountId, []);
    for (const chat of savedChats) for (const message of chat.messages) sentRecordings.current.delete(message.id);
    writtenChats.current = [];
    setSavedChats(writtenChats.current);
    if (preferences.remember) {
      setSelection(null);
      setMobileChatOpen(false);
    }
    if (kept.length && removeRecords(accountId, kept).error) {
      return "Your saved chats were cleared, but the moments kept from them couldn’t be removed from this browser. You can delete them in Memory Lane.";
    }
    return "";
  }

  // Whether a kept moment's message can be opened: "open", "hidden" (saved here, but saved chats are off or the
  // companion isn't available), or "gone".
  function chatOf(source) {
    const has = chat => chat.id === source.threadId && chat.messages.some(item => item.id === source.messageId);
    if (preferences.remember && rows.some(row => row.threads.some(({ chat }) => has(chat)))) return "open";
    return savedChats.some(has) ? "hidden" : "gone";
  }

  function openScrapbookItem(id) {
    navigate("memory-lane", { search: `?${new URLSearchParams({ item: id })}` });
  }

  function openMomentChat(source) {
    const row = rows.find(item => item.threads.some(({ chat }) => chat.id === source.threadId));
    if (!row || !preferences.remember) return;
    setSelection({ key: row.character.key, id: source.threadId });
    setMobileChatOpen(true);
    setFocusMessage(source.messageId);
    navigate("chats");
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
        busy={Boolean(pendingTurn)} responsePending={responsePending} responseWaiting={responseWaiting} sentRecordings={sentRecordings.current}
        onSend={text => { if (rememberChanged()) return false; run(text); }} onRecorded={(blob, seconds) => run(null, { blob, seconds })}
        onCancel={stopWaiting} onRetry={retryMessage} onDiscard={discardMessage}
        onThread={id => setSelection({ key: character.key, id })}
        onBack={() => setMobileChatOpen(false)} onInfo={() => setDialog("companion")} mobile={mobile}
        navigate={navigate} gameSearch={gameSearch}
        voiceReplies={preferences.voiceReplies} onVoiceReplies={() => changePreferences({ voiceReplies: !preferences.voiceReplies })}
        speed={preferences.speed}
        onKeep={preferences.remember && selected ? item => { setKeeping({ message: item, threadId: selected.id, messages: selected.messages }); setDialog("keep"); } : undefined}
        onManageMemory={() => setDialog("memory")}
        focusMessageId={focusMessage} onFocused={clearFocusMessage}/>
        : <main className="chat-welcome"><div><span className="welcome-icon"><Icon name="chat" size={33}/></span>
          <h1>Welcome, {profile.preferred_name}</h1><p>Choose a companion from the sidebar to start chatting.</p>
        </div></main>}
    </ChatDashboard>;
  } else if (currentScreen.id === "home") {
    screen = <HomeScreen profile={profile} accountId={accountId} rows={rows} loading={loading} error={apiError}
      moodCloud={preferences.moodCloud} moodNewCheckins={preferences.moodNewCheckins} preferences={preferences}
      favourites={favourites} cache={homeCache} onRetry={() => setReload(value => value + 1)} navigate={navigate}
      onOpenChat={row => { openCompanion(row); navigate("chats"); }}
      onDiary={intent => { setDiaryIntent(intent); navigate("my-diary"); }}/>;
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
    screen = <GroupChats accountId={accountId} companions={rows.map(row => row.character)} roster={roster} profileName={profile.preferred_name}
      mobile={mobile} loading={loading} error={apiError} onRetry={() => setReload(value => value + 1)}
      requested={new URLSearchParams(search).get("group")} onRequestHandled={() => navigate("group-chats", { replace: true })}/>;
  } else if (currentScreen.id === "my-diary") {
    screen = <DiaryScreen accountId={accountId} rows={rows} mobile={mobile} loading={loading} error={apiError}
      intent={diaryIntent} onIntentUsed={() => setDiaryIntent(null)}
      onRetry={() => setReload(value => value + 1)} language={profile?.preferred_language} preferences={preferences} navigate={navigate}
      onKept={openScrapbookItem} onOpenSettings={() => navigate("settings", { search: "?section=diary" })}/>;
  } else if (currentScreen.id === "mood-insights") {
    screen = <MoodInsights accountId={accountId} language={profile?.preferred_language} preferences={preferences} rows={rows} loading={loading}
      onKept={openScrapbookItem}
      onDiary={intent => { setDiaryIntent(intent); navigate("my-diary"); }}
      error={apiError} navigate={navigate} onRetry={() => setReload(value => value + 1)} onChat={row => { openCompanion(row); navigate("chats"); }}/>;
  } else if (currentScreen.id === "memory-lane") {
    screen = <MemoryLane accountId={accountId} companions={memoryCompanions} language={profile?.preferred_language} preferences={preferences} onPreferences={changePreferences}
      loading={loading} error={apiError} onRetry={() => setReload(value => value + 1)} navigate={navigate}
      chatOf={chatOf} onOpenChat={openMomentChat} focusItem={new URLSearchParams(search).get("item")}/>;
  } else if (currentScreen.id === "settings") {
    screen = <SettingsScreen accountId={accountId} profile={profile} email={account.email} preferences={preferences} favourites={favourites}
      characters={characters} rows={rows} partnerOptions={partnerOptions}
      partnerKey={partnerKey} savedChatCount={savedChats.length} chatBusy={pendingTurns.size > 0} signOutBusy={logoutBusy} signOutError={logoutError}
      search={search} mobile={mobile} navigate={navigate} onSaveProfile={updateProfile} onPreferences={changePreferences} onManage={() => setDialog("memory")}
      onClearChats={clearChats} chatMoments={chatMoments} onLogout={logout} onSignedOut={() => onAccountChange(null)}
      onRemovedFromBrowser={() => { onAccountChange(null); devicePage.reload(); }}
      onChat={row => { openCompanion(row); navigate("chats"); }}
      companionsLoading={loading} companionsError={apiError} onRetryCompanions={() => setReload(value => value + 1)}/>;
  } else if (currentScreen.id === "play-together") {
    screen = <PlayTogether key={gameKey ?? "games"} accountId={accountId} matchId={matchId} requestedGame={gameParams.get("game")}
      onRequestHandled={() => navigate("play-together", { search: playSearch(gameKey, matchId), replace: true })}
      onOpenMatch={(id, { replace = false } = {}) => navigate("play-together", { search: playSearch(gameKey, id), replace })}
      companions={rows.map(row => row.character)} companion={gameRow?.character}
      gameSpeed={preferences.gameSpeed} onGameSpeed={value => changePreferences({ gameSpeed: value })}
      profileName={profile.preferred_name} loading={loading} error={apiError} onRetry={() => setReload(value => value + 1)} onReturnToChat={() => {
      if (character?.key !== gameRow.character.key) openCompanion(gameRow);
      else setMobileChatOpen(true);
      navigate("chats");
    }}/>;
  } else if (currentScreen.id === "relax-together") {
    screen = <RelaxTogether accountId={accountId} companions={rows.map(row => row.character)} language={profile?.preferred_language}
      loading={loading} error={apiError} requested={new URLSearchParams(search).get("activity")}
      onRequestHandled={() => navigate("relax-together", { replace: true })}
      onRetry={() => setReload(value => value + 1)} reduceMotion={preferences.relaxReduceMotion} appReduceMotion={preferences.reduceMotion === "reduce"}
      onMotion={value => changePreferences({ relaxReduceMotion: value })}/>;
  }

  return <>
    <AppLayout route={currentScreen.id} navigate={navigate} mobile={mobile} chatOpen={mobile && showChat}>{screen}</AppLayout>
    {storageWarning && <div className="storage-warning" role="status">Your browser couldn’t save this conversation. It will remain available while this page is open.</div>}
    {settingsNotice && <div className="storage-warning" role="status">{SETTINGS_CHANGED}</div>}
    {dialog === "profile" && <Dialog title="Your profile" onClose={() => setDialog(null)}>
      <p>Signed in as {account.email}. Your profile is saved to your account.</p>
      <ProfileForm initial={profile} onSave={updateProfile}/>
      <button className="text-button profile-signout" type="button" onClick={logout} disabled={logoutBusy}>Sign out</button>
      {logoutError && <p role="alert">{logoutError}</p>}
    </Dialog>}
    {dialog === "memory" && <Dialog title="Manage memory" onClose={() => setDialog(null)}>
      <MemoryManager accountId={accountId} companions={memoryCompanions} defaultPersona={character?.key} deviceOn={preferences.saveDetails}/>
    </Dialog>}
    {dialog === "keep" && keeping && character && <KeepMoment accountId={accountId} message={keeping.message} messages={keeping.messages}
      threadId={keeping.threadId} companion={character} onClose={() => setDialog(null)}
      onOpen={openScrapbookItem}/>}
    {dialog === "companion" && character && <CompanionPanel persona={character} onClose={() => setDialog(null)}
      navigate={navigate} gameSearch={gameSearch}/>}
  </>;
}
