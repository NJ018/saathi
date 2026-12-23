import { useId, useState } from "react";
import { languages, sounds } from "../../lib/relax/catalog";
import { newRequestId } from "../../lib/relax/session";
import Dialog from "../Dialog";
import { Icon, Portrait } from "../Ui";
import { SoundPicker } from "./RelaxSound";
import { StoryChooser } from "./RelaxStory";

// The choices offered for each setting; the server's catalogue decides which of them are allowed.
const CHOICES = {
  breathing: { minutes: [1, 2, 3, 5, 10, 15, 20, 30], inhale: [3, 4, 5, 6, 7, 8], exhale: [4, 5, 6, 7, 8, 9, 10] },
  relaxation: { minutes: [3, 5, 10] },
  focus: { minutes: [10, 15, 20, 25, 30, 45, 50, 60, 90, 120] },
  study: { work: [15, 20, 25, 30, 45, 50, 60], short_break: [3, 5, 10, 15], long_break: [0, 10, 15, 20, 30], rounds: [1, 2, 3, 4, 5, 6, 7, 8] },
  ambient: { minutes: [null, 15, 30, 45, 60, 90, 120, 180] },
  quiet: { minutes: [null, 10, 15, 20, 30, 45, 60] },
};
const LABELS = { minutes: "Length", inhale: "Breathe in", exhale: "Breathe out", work: "Focus rounds", short_break: "Short breaks",
  long_break: "Long break", rounds: "Rounds" };

function allowed(limit, value) {
  if (value == null) return Boolean(limit?.optional);
  if (limit?.enum) return limit.enum.includes(value);
  return (limit?.minimum ?? -Infinity) <= value && value <= (limit?.maximum ?? Infinity);
}

function optionText(field, value) {
  if (value == null) return "No timer";
  if (field === "rounds") return `${value} round${value === 1 ? "" : "s"}`;
  if (field === "inhale" || field === "exhale") return `${value} seconds`;
  if (field === "long_break" && value === 0) return "No long break";
  return `${value} min`;
}

export function defaultsFor(activity, catalog, language, today = new Date()) {
  const settings = catalog?.activities.find(item => item.id === activity)?.settings ?? {};
  const config = Object.fromEntries(Object.entries(settings).map(([key, limit]) => [key, limit.default ?? null]));
  if (activity === "relaxation") config.script = catalog.scripts[0]?.id ?? null;
  if (activity === "story") config.story = (catalog.stories.find(story => story.languages.includes(language)) ?? catalog.stories[0])?.id ?? null;
  if (activity === "gratitude" && catalog.prompts.length) {
    const day = Math.floor((today.getTime() - today.getTimezoneOffset() * 60_000) / 86_400_000);
    config.prompt = catalog.prompts[day % catalog.prompts.length].id;
  }
  for (const key of Object.keys(config)) if (config[key] === null && !settings[key]?.optional) delete config[key];
  return { config, language };
}

function NumberChoice({ field, value, limit, options, onChange }) {
  return <label className="relax-setup-field">{LABELS[field]}
    <select value={value ?? ""} onChange={event => onChange(event.target.value === "" ? null : Number(event.target.value))}>
      {options.filter(option => allowed(limit, option)).map(option => <option key={option ?? "none"} value={option ?? ""}>{optionText(field, option)}</option>)}
    </select>
  </label>;
}

function ActivitySettings({ activity, catalog, config, language, onConfig, accountId, companion, onStory, onLanguage }) {
  const settings = catalog.activities.find(item => item.id === activity.id)?.settings ?? {};
  const name = useId();
  const numbers = Object.entries(CHOICES[activity.id] ?? {}).filter(([field]) => settings[field]);
  return <>
    {numbers.length > 0 && <fieldset className="relax-setup-numbers">
      <legend>{activity.id === "study" ? "Rounds and breaks" : "Timing"}</legend>
      <div>{numbers.map(([field, options]) => <NumberChoice key={field} field={field} value={config[field]} limit={settings[field]}
        options={options} onChange={value => onConfig({ ...config, [field]: value })}/>)}</div>
      {activity.id === "breathing" && config.exhale < config.inhale && <p className="relax-setup-hint" role="alert">Breathing out should take at least as long as breathing in.</p>}
      {activity.id === "study" && <p className="relax-setup-hint">Each break and round starts only when you choose. Nothing runs on without you.</p>}
    </fieldset>}
    {activity.id === "relaxation" && <fieldset>
      <legend>Choose a relaxation</legend>
      <div className="relax-setup-list">{catalog.scripts.map(script => <label className="relax-setup-choice" key={script.id}>
        <input className="sr-only" type="radio" name={name} checked={config.script === script.id} onChange={() => onConfig({ ...config, script: script.id })}/>
        <span><strong>{script.title[language] ?? script.title.english}</strong><small>{script.summary[language] ?? script.summary.english}</small></span>
        {config.script === script.id && <Icon name="check" size={16}/>}
      </label>)}</div>
    </fieldset>}
    {activity.id === "story" && <StoryChooser accountId={accountId} catalog={catalog} config={config} language={language}
      companion={companion} onChoose={onStory} onLanguage={onLanguage}/>}
    {activity.id === "ambient" && <SoundPicker value={config.sound} onChange={sound => onConfig({ ...config, sound })}/>}
    {(activity.id === "focus" || activity.id === "study") && <label className="relax-setup-field">Background sound <small>(optional, starts only when you press play)</small>
      <select value={config.sound ?? ""} onChange={event => onConfig({ ...config, sound: event.target.value || null })}>
        <option value="">None</option>
        {sounds.map(sound => <option key={sound.id} value={sound.id}>{sound.name}</option>)}
      </select>
    </label>}
    {activity.id === "gratitude" && <label className="relax-setup-field">Prompt
      <select value={config.prompt ?? ""} onChange={event => onConfig({ ...config, prompt: event.target.value || null })}>
        {catalog.prompts.map(prompt => <option key={prompt.id} value={prompt.id}>{prompt.text[language] ?? prompt.text.english}</option>)}
      </select>
    </label>}
  </>;
}

export default function RelaxSetup({ accountId, activity, catalog, environment, companions, preferred, language: initialLanguage, loading, error,
  onRetry, busy, problem, onClose, onStart }) {
  const name = useId();
  const [selected, setSelected] = useState(preferred);
  const [{ config, language }, setChoice] = useState(() => defaultsFor(activity.id, catalog, initialLanguage));
  // Kept while the dialog is open, so trying again after a dropped connection can't start two sessions.
  const [requestId] = useState(newRequestId);
  const choice = companions.some(companion => companion.key === selected) ? selected : "";
  const companion = companions.find(item => item.key === choice);
  // The chosen story's languages: a story missing the guidance language is offered in the ones it has.
  const [storyLanguages, setStoryLanguages] = useState(() => catalog.stories.find(story => story.id === config.story)?.languages ?? []);
  const invalid = (activity.id === "breathing" && config.exhale < config.inhale)
    || (activity.id === "story" && (!config.story || !storyLanguages.includes(language)));

  function submit(event) {
    event.preventDefault();
    if (invalid || busy) return;
    onStart({ request_id: requestId, activity: activity.id, environment: environment.id, companion: choice || null, language, config, start: true });
  }

  return <Dialog title={`Set up ${activity.name}`} className="relax-setup" onClose={onClose}>
    <form onSubmit={submit}>
      <div className="relax-setup-scene">
        <img src={environment.thumbnail} alt=""/><div><strong>{environment.name}</strong><span>{activity.description}</span></div>
      </div>
      <ActivitySettings activity={activity} catalog={catalog} config={config} language={language} onConfig={next => setChoice({ config: next, language })}
        accountId={accountId} companion={companion} onLanguage={next => setChoice({ config, language: next })}
        onStory={(story, available) => { setStoryLanguages(available); setChoice({ config: { ...config, story }, language }); }}/>
      <label className="relax-setup-field">{activity.id === "story" ? "Language" : "Language for guidance"}
        <select value={language} onChange={event => setChoice({ config, language: event.target.value })}>
          {languages.map(option => <option key={option.id} value={option.id}>{option.name}</option>)}
        </select>
      </label>
      <fieldset>
        <legend>Who's with you</legend>
        {loading && <p role="status">Loading companions…</p>}
        {error && <p role="alert">{error} <button type="button" className="text-button" onClick={onRetry}>Try again</button></p>}
        <div className="relax-setup-roster">
          <label className="relax-setup-choice">
            <input className="sr-only" type="radio" name={name} checked={choice === ""} onChange={() => setSelected("")}/>
            <span className="relax-solo-icon"><Icon name="leaf" size={21}/></span><span><strong>On my own</strong><small>Just you and the scene</small></span>
            {choice === "" && <Icon name="check" size={16}/>}
          </label>
          {companions.map(option => <label className="relax-setup-choice" key={option.key}>
            <input className="sr-only" type="radio" name={name} value={option.key} checked={choice === option.key}
              onChange={() => setSelected(option.key)} aria-label={option.name}/>
            <Portrait image={option.image}/><span><strong>{option.name}</strong><small>{option.role}</small></span>
            {choice === option.key && <Icon name="check" size={16}/>}
          </label>)}
        </div>
      </fieldset>
      {companion && <label className="relax-setup-toggle preference-toggle">
        <span><strong>Words of encouragement</strong><small>A few short lines from {companion.name}, written in advance. No AI reply is used.</small></span>
        <input type="checkbox" role="switch" checked={config.encouragement !== false} onChange={event => setChoice({ config: { ...config, encouragement: event.target.checked }, language })}/>
        <i aria-hidden="true"/>
      </label>}
      {problem && <p className="relax-setup-problem" role="alert">{problem}</p>}
      <footer className="relax-setup-actions">
        <button type="button" className="button soft" onClick={onClose}>Cancel</button>
        <button type="submit" className="button primary" disabled={invalid || busy}>{busy ? "Starting…" : "Begin"} <Icon name="arrow" size={16}/></button>
      </footer>
    </form>
  </Dialog>;
}
