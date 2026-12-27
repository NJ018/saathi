import { useCallback, useEffect, useId, useState } from "react";
import { deleteRelaxStory, getRelaxStories, getRelaxStory, narrateRelaxStory, writeRelaxStory } from "../../api/client";
import { languageName, storyCategories, storyThemes } from "../../lib/relax/catalog";
import { newRequestId, relaxErrorText } from "../../lib/relax/session";
import { useDeviceVoice } from "../../lib/relax/speech";
import AudioPlayer from "../AudioPlayer";
import { Icon } from "../Ui";

const PAGE = 2;                 // paragraphs on screen at once; the bookmark is the first of them
// Narration fetched during this visit, so listening again never asks the server again.
const narrations = new Map();

const languageList = ids => ids.map(languageName).join(", ");
const htmlLang = language => ({ hindi: "hi", hinglish: "hi-Latn" }[language] ?? "en");

// Choosing what to read: a curated story, one written earlier, or a new one written on request.
export function StoryChooser({ accountId, catalog, config, language, companion, onChoose, onLanguage }) {
  const name = useId();
  const [category, setCategory] = useState("all");
  const [library, setLibrary] = useState(null);
  const [libraryError, setLibraryError] = useState("");
  const [confirmDelete, setConfirmDelete] = useState("");

  const loadLibrary = useCallback(async () => {
    try {
      setLibrary(await getRelaxStories(accountId));
      setLibraryError("");
    } catch {
      setLibraryError("Your written stories couldn't load. The curated stories are all here.");
    }
  }, [accountId]);
  useEffect(() => { loadLibrary(); }, [loadLibrary]);

  const curated = catalog.stories.filter(story => category === "all" || story.category === category);
  const written = library?.stories ?? [];
  const chosen = catalog.stories.find(story => story.id === config.story) ?? written.find(story => story.id === config.story);
  const missing = chosen && !chosen.languages.includes(language);

  async function remove(story) {
    setConfirmDelete("");
    try {
      await deleteRelaxStory(accountId, story.id);
    } catch (err) {
      if (err?.code !== "story_unavailable") { setLibraryError(relaxErrorText(err)); return; }
    }
    if (config.story === story.id) {
      const fallback = catalog.stories.find(item => item.languages.includes(language)) ?? catalog.stories[0];
      onChoose(fallback.id, fallback.languages);
    }
    loadLibrary();
  }

  return <div className="relax-story-chooser">
    <fieldset>
      <legend>Choose a story</legend>
      <label className="relax-setup-field">Kind of story
        <select value={category} onChange={event => setCategory(event.target.value)}>
          <option value="all">All stories</option>
          {Object.entries(storyCategories).map(([id, label]) => <option key={id} value={id}>{label}</option>)}
        </select>
      </label>
      <div className="relax-setup-list relax-story-list">{curated.map(story => <label className="relax-setup-choice" key={story.id}>
        <input className="sr-only" type="radio" name={name} checked={config.story === story.id} onChange={() => onChoose(story.id, story.languages)}/>
        <span><strong>{story.title[language] ?? story.title.english}</strong>
          <small>{story.minutes[language] ?? story.minutes.english} min · {languageList(story.languages)}</small></span>
        {config.story === story.id && <Icon name="check" size={16}/>}
      </label>)}</div>
    </fieldset>
    {missing && <div className="relax-setup-problem" role="alert">
      <p>“{chosen.title[language] ?? chosen.title.english ?? chosen.title}” isn't available in {languageName(language)}. Read it in:</p>
      <div className="relax-setup-buttons">{chosen.languages.map(option => <button key={option} type="button" className="button soft"
        onClick={() => onLanguage(option)}>{languageName(option)}</button>)}</div>
    </div>}
    {written.length > 0 && <fieldset>
      <legend>Stories written for you</legend>
      <div className="relax-setup-list">{written.map(story => <div className="relax-written-story" key={story.id}>
        <label className="relax-setup-choice">
          <input className="sr-only" type="radio" name={name} checked={config.story === story.id} onChange={() => onChoose(story.id, story.languages)}/>
          <span><strong>{story.title}</strong><small>{story.minutes} min · {languageName(story.language)} · kept until {new Date(story.expires_at).toLocaleDateString()}</small></span>
          {config.story === story.id && <Icon name="check" size={16}/>}
        </label>
        {confirmDelete === story.id
          ? <span className="relax-delete-confirm"><button type="button" className="button primary" onClick={() => remove(story)}>Delete</button>
            <button type="button" className="button soft" onClick={() => setConfirmDelete("")}>Keep</button></span>
          : <button type="button" className="icon-button" aria-label={`Delete ${story.title}`} onClick={() => setConfirmDelete(story.id)}><Icon name="trash" size={16}/></button>}
      </div>)}</div>
    </fieldset>}
    {libraryError && <p className="relax-setup-hint" role="alert">{libraryError}</p>}
    {library && <StoryWriter accountId={accountId} library={library} language={language} companion={companion}
      onWritten={story => { onChoose(story.id, story.languages); loadLibrary(); }} onSpent={loadLibrary}
      onAlternative={story => onChoose(story.id, story.languages)}/>}
  </div>;
}

// Writing a new story: one explicit request. The request ID is kept until the server answers, so trying
// again after a dropped connection returns the same story instead of writing another.
function StoryWriter({ accountId, library, language, companion, onWritten, onSpent, onAlternative }) {
  const [open, setOpen] = useState(false);
  const [theme, setTheme] = useState("forest");
  const [length, setLength] = useState("short");
  const [requestId, setRequestId] = useState(newRequestId);
  const [writing, setWriting] = useState(false);
  const [problem, setProblem] = useState("");
  const [declined, setDeclined] = useState("");
  const [alternative, setAlternative] = useState(null);
  const left = Math.max(0, library.daily_limit - library.written_today);
  const full = library.stories.length >= library.saved_limit;

  if (!library.daily_limit) return <p className="relax-setup-hint">Writing new stories is switched off. The curated stories are ready to read.</p>;

  async function write() {
    setWriting(true);
    setProblem("");
    setDeclined("");
    setAlternative(null);
    try {
      const result = await writeRelaxStory(accountId, { request_id: requestId, theme, length, language, companion: companion?.key ?? null });
      setRequestId(newRequestId());
      if (result.status === "accepted") { onWritten(result.story); setOpen(false); }
      else { setDeclined(result.detail); setAlternative(result.alternative ?? null); onSpent(); }
    } catch (err) {
      if (!(err instanceof TypeError) && err?.code !== "story_in_progress") setRequestId(newRequestId());
      setProblem(relaxErrorText(err));
    } finally {
      setWriting(false);
    }
  }

  return <section className="relax-story-writer" aria-labelledby="relax-writer-title">
    <h3 id="relax-writer-title">Write a new story</h3>
    {!open ? <>
      <p className="relax-setup-hint">A short story written for you by an AI writer and checked by a second AI reviewer before you see it. {left} of {library.daily_limit} left today.</p>
      <button type="button" className="button soft" disabled={!left || full} onClick={() => setOpen(true)}><Icon name="pen" size={15}/>Write a new story</button>
      {full && <p className="relax-setup-hint">You're keeping {library.saved_limit} written stories, the most at once. Delete one to write another.</p>}
    </> : <>
      <label className="relax-setup-field">Theme
        <select value={theme} onChange={event => setTheme(event.target.value)}>
          {Object.entries(storyThemes).map(([id, label]) => <option key={id} value={id}>{label}</option>)}
        </select>
      </label>
      <label className="relax-setup-field">Length
        <select value={length} onChange={event => setLength(event.target.value)}>
          <option value="short">Short (about 3 minutes)</option>
          <option value="medium">Longer (about 4 minutes)</option>
        </select>
      </label>
      <p className="relax-setup-hint">In {languageName(language)}{companion ? `, told in ${companion.name}'s storytelling style` : ""}. Only the theme, length and language are sent; nothing from your chats, diary or saved details. Stories are kept for {library.keep_days} days and you can delete them sooner.</p>
      <div className="relax-setup-buttons">
        <button type="button" className="button primary" disabled={writing || !left} onClick={write}>{writing ? "Writing…" : "Write it"}</button>
        <button type="button" className="button soft" disabled={writing} onClick={() => setOpen(false)}>Cancel</button>
      </div>
    </>}
    {writing && <p role="status" className="relax-setup-hint">Writing and checking your story. This can take a little while.</p>}
    {declined && <div className="relax-setup-problem" role="alert">
      <p>{declined}</p>
      {alternative && <div className="relax-setup-buttons">
        <button type="button" className="button soft" onClick={() => { onAlternative(alternative); setDeclined(""); setAlternative(null); }}>
          Read “{alternative.title}” instead</button>
      </div>}
    </div>}
    {problem && <p className="relax-setup-problem" role="alert">{problem}</p>}
  </section>;
}

function StoryGone({ generated, busy, onFinish }) {
  return <div className="relax-panel relax-story-gone" role="status">
    <h2>This story isn't available any more</h2>
    <p className="relax-cue">{generated
      ? "Stories written for you are kept for 30 days and can be deleted sooner. This one has expired or was deleted, so its text is gone. The session stays in your history."
      : "This story can't be shown right now."}</p>
    <p className="relax-player-note">Finish this session, then start a new one to read a curated story or write a new one.</p>
    <button type="button" className="relax-quiet-button strong" disabled={Boolean(busy)} onClick={onFinish}>Finish this session</button>
  </div>;
}

function Narration({ accountId, session, story, pageText, companion, claimAudio }) {
  const device = useDeviceVoice(story.language);
  const [offered, setOffered] = useState(false);
  const key = [accountId, story.id, story.language, companion?.key ?? ""].join(":");
  const [ready, setReady] = useState(() => narrations.get(key) ?? null);
  const [loading, setLoading] = useState(false);
  const [problem, setProblem] = useState("");
  const { stop } = device;

  useEffect(() => {
    let live = true;
    getRelaxStories(accountId).then(value => live && setOffered(value.narration)).catch(() => {});
    return () => { live = false; };
  }, [accountId]);
  useEffect(() => { setReady(narrations.get(key) ?? null); setProblem(""); }, [key]);
  useEffect(() => stop, [pageText, stop]);

  async function listen() {
    setLoading(true);
    setProblem("");
    try {
      const value = await narrateRelaxStory(accountId, { story: story.id, language: story.language, companion: companion?.key });
      narrations.set(key, value);
      setReady(value);
    } catch (err) {
      setProblem(relaxErrorText(err));
    } finally {
      setLoading(false);
    }
  }

  return <section className="relax-narration" aria-label="Listen">
    {device.available
      ? <button type="button" className="relax-quiet-button" aria-pressed={device.speaking}
        onClick={() => (device.speaking ? device.stop() : device.speak(pageText))}>
        <Icon name={device.speaking ? "stop" : "volume"} size={15}/>{device.speaking ? "Stop reading" : "Read this page aloud"}</button>
      : <p className="relax-player-note">This device has no {languageName(story.language)} voice of its own for reading aloud, and online voices aren't used. {offered ? "You can read the story here or listen to the narration." : "The story stays here to read."}</p>}
    {offered && !ready && <button type="button" className="relax-quiet-button" disabled={loading || session.status !== "running"} onClick={listen}>
      <Icon name="play" size={15}/>{loading ? "Preparing narration…" : companion ? `Listen to the whole story with ${companion.name}` : "Listen to the whole story"}</button>}
    {offered && !ready && <p className="relax-player-note">Narration uses your daily voice allowance. Listening again during this visit doesn't.</p>}
    {ready && <>
      <AudioPlayer src={`data:${ready.media_type ?? "audio/mpeg"};base64,${ready.audio_b64}`} label="narration" onPlayback={() => claimAudio?.()}/>
      <p className="relax-player-note">{ready.voice === "companion" ? `Read in ${companion?.name ?? "your companion"}'s voice.` : "Read by JoySide AI's narrator voice."} The voice is AI-generated.</p>
    </>}
    {problem && <p className="relax-problem" role="alert">{problem} The story is still here to read.</p>}
  </section>;
}

export function StoryPanel({ session, accountId, onPatch, onAction, busy, companion, claimAudio }) {
  const storyId = session.config.story;
  const gone = session.story ? !session.story.available : false;
  const [story, setStory] = useState(null);
  const [problem, setProblem] = useState("");
  const bookmark = session.progress.bookmark ?? 0;
  const [page, setPage] = useState(Math.floor(bookmark / PAGE));
  useEffect(() => setPage(Math.floor(bookmark / PAGE)), [bookmark]);

  useEffect(() => {
    if (gone) return undefined;
    let live = true;
    setProblem("");
    getRelaxStory(accountId, storyId, session.language)
      .then(value => live && setStory(value))
      .catch(err => live && setProblem(err?.code === "story_unavailable" ? "gone" : relaxErrorText(err)));
    return () => { live = false; };
  }, [accountId, storyId, session.language, gone]);

  if (gone || problem === "gone") return <StoryGone generated={session.story?.generated ?? true} busy={busy} onFinish={() => onAction("finish")}/>;
  if (problem) return <p className="relax-problem" role="alert">{problem}</p>;
  if (!story || story.language !== session.language) return <p className="relax-cue" role="status">Opening the story…</p>;

  const pages = Math.max(1, Math.ceil(story.paragraphs.length / PAGE));
  const current = Math.min(page, pages - 1);
  const shown = story.paragraphs.slice(current * PAGE, current * PAGE + PAGE);
  const last = current === pages - 1;
  const open = session.status === "running";
  const go = next => { setPage(next); onPatch({ bookmark: next * PAGE }); };

  return <div className="relax-panel relax-story-panel">
    <article className="relax-story" lang={htmlLang(story.language)} aria-labelledby="relax-story-title">
      <h2 id="relax-story-title">{story.title}</h2>
      {shown.map((paragraph, index) => <p key={current * PAGE + index}>{paragraph}</p>)}
      {last && <p className="relax-story-end">The end. Sleep well.</p>}
    </article>
    <nav className="relax-story-pages" aria-label="Story pages">
      <button type="button" className="relax-quiet-button" disabled={current === 0 || !open} onClick={() => go(current - 1)}>Previous</button>
      <span aria-live="polite">Page {current + 1} of {pages}</span>
      {last ? <button type="button" className="relax-quiet-button strong" disabled={Boolean(busy) || !open} onClick={() => onAction("finish")}>Finish</button>
        : <button type="button" className="relax-quiet-button strong" disabled={!open} onClick={() => go(current + 1)}>Next page</button>}
    </nav>
    {story.languages.length > 1 && <label className="relax-setup-field relax-story-language">Read in
      <select value={session.language} disabled={!open} onChange={event => onPatch({ language: event.target.value })}>
        {story.languages.map(option => <option key={option} value={option}>{languageName(option)}</option>)}
      </select>
    </label>}
    {story.generated && <p className="relax-player-note"><Icon name="info" size={15}/>Written for you by an AI writer and checked by an AI reviewer. It's kept until {new Date(story.expires_at).toLocaleDateString()}.</p>}
    <Narration accountId={accountId} session={session} story={story} companion={companion} claimAudio={claimAudio}
      pageText={[current === 0 ? story.title : "", ...shown].filter(Boolean).join("\n\n")}/>
  </div>;
}
