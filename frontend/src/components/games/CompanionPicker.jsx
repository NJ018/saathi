import { useEffect, useRef, useState } from "react";
import { DEFAULT_QUIZ, QUIZ_CATEGORIES, QUIZ_LENGTHS } from "../../lib/games/quiz";
import { gameFailure } from "../../lib/games/tictactoe";
import { ANY, DEFAULT_MODE, MODES, MYSTERY_CATEGORIES, SURPRISE } from "../../lib/games/twentyQuestions";
import { CHOICE_CATEGORIES, DEFAULT_CATEGORY } from "../../lib/games/wouldYouRather";
import Dialog from "../Dialog";
import { Icon, Portrait } from "../Ui";

// Playable games (`game.playable`) start a real, saved match; the others still set up a preview.
// Quiz Battle has no difficulty or first move: everyone gets the same questions, so its setup
// asks for a category and a length instead. Truth or Dare has neither, only who plays. Would You Rather
// asks only for a category, Surprise Me unless the user picks one. 20 Questions asks how to play, who hosts
// and, when a companion may host, the mystery's category; a secret of the user's own is chosen in the game.
// `setup.quiz`, `setup.wouldYouRather`, `setup.twentyQuestions` and `setup.focus` come from "Change category",
// "Change mode" or "Change companions" after a game.
export default function CompanionPicker({ setup, companions, loading, error, onRetry, onClose, onPreview,
  catalogue, catalogueError, onRetryCatalogue, onStart }) {
  const { game } = setup;
  const quiz = game.id === "quiz-battle";
  const truthOrDare = game.id === "truth-or-dare";
  const wouldYouRather = game.id === "would-you-rather";
  const twentyQuestions = game.id === "20-questions";
  const levelless = quiz || truthOrDare || wouldYouRather || twentyQuestions;
  const [mode, setMode] = useState(setup.twentyQuestions?.mode ?? DEFAULT_MODE);
  const [host, setHost] = useState(setup.twentyQuestions?.host ?? null);
  const [mysteryCategory, setMysteryCategory] = useState(setup.twentyQuestions?.category ?? ANY);
  const [choiceCategory, setChoiceCategory] = useState(setup.wouldYouRather?.category ?? DEFAULT_CATEGORY);
  const [category, setCategory] = useState(setup.quiz?.category ?? DEFAULT_QUIZ.category);
  const [length, setLength] = useState(setup.quiz?.length ?? DEFAULT_QUIZ.length);
  const form = useRef(null);
  const [players, setPlayers] = useState(setup.players);
  const [picks, setPicks] = useState(setup.keys);
  const [level, setLevel] = useState(null);
  const [first, setFirst] = useState("human");
  const [colour, setColour] = useState(null);
  const [ownLevels, setOwnLevels] = useState(null);   // { companion: level } once levels are set one by one
  // A new id for each distinct choice; resubmitting the same choice after a failure reuses it,
  // so the server creates the match at most once.
  const [requestId, setRequestId] = useState(() => crypto.randomUUID());
  const [starting, setStarting] = useState(false);
  const [startError, setStartError] = useState("");
  const difficulty = levelless ? catalogue?.default_level ?? "standard" : level ?? catalogue?.default_level ?? null;
  const seats = players - 1;
  // Games with more than two seats send a list of opponents; two-seat games send one companion.
  const table = game.players.some(count => count > 2);
  const chosenColour = colour ?? catalogue?.colours?.[0];
  const eligible = new Set(companions.map(companion => companion.key));
  const selected = picks.filter(key => eligible.has(key));
  // Some categories are only for one companion; with more, Surprise Me takes their place.
  const choiceFor = CHOICE_CATEGORIES.find(option => option.key === choiceCategory)?.alone && seats > 1
    ? DEFAULT_CATEGORY : choiceCategory;
  // Who may host depends on the mode and the companions chosen; a choice that no longer fits falls back.
  const hosts = mode === "guess_companion" ? [...selected, SURPRISE] : mode === "group" ? ["user", ...selected, SURPRISE] : ["user"];
  const hostFor = hosts.includes(host) ? host : mode === "guess_companion" && selected.length === 1 ? selected[0] : hosts[0];
  const hostName = key => key === "user" ? "You" : key === SURPRISE ? "Surprise me" : companions.find(companion => companion.key === key)?.name ?? key;

  useEffect(() => {
    const target = { category: ".quiz-picker-categories :checked", companions: ".game-picker-roster input:not(:disabled)",
      mode: ".tq-picker-modes :checked" }[setup.focus];
    if (target) form.current.querySelector(target)?.focus();
  }, []);

  function changePlayers(count) {
    changed();
    setPlayers(count);
    setPicks(selected.slice(0, count - 1));
  }

  function changed() {
    setRequestId(crypto.randomUUID());
    setStartError("");
  }

  function changeCompanion(key) {
    changed();
    if (seats === 1) setPicks([key]);
    else if (selected.includes(key)) setPicks(selected.filter(pick => pick !== key));
    else if (selected.length < seats) setPicks([...selected, key]);
  }

  async function submit(event) {
    event.preventDefault();
    if (selected.length !== seats) return;
    if (!game.playable) {
      onPreview({ game, players, keys: selected });
      return;
    }
    if (!difficulty || starting) return;
    setStarting(true);
    setStartError("");
    try {
      const lineup = table
        ? { opponents: selected.map(key => ({ companion: key, ...(seats > 1 && ownLevels && { difficulty: ownLevels[key] ?? difficulty }) })),
          colour: chosenColour }
        : { companion: selected[0] };
      const options = quiz ? { quiz: { category, length } } : truthOrDare ? {}
        : wouldYouRather ? { would_you_rather: { category: choiceFor } }
          : twentyQuestions ? { twenty_questions: { mode, host: hostFor, category: hostFor === "user" ? ANY : mysteryCategory } } : { first };
      await onStart({ game: game.id, ...lineup, difficulty, ...options, request_id: requestId });
    } catch (failure) {
      const text = gameFailure(failure);
      if (text) setStartError(text);
      setStarting(false);
    }
  }

  const chosen = companions.find(companion => companion.key === selected[0]);
  // In chess White goes first, so choosing a colour settles who does.
  const opening = game.id === "chess"
    ? { legend: "Your colour", options: [["human", "White"], ["companion", "Black"], ["random", "Random"]] }
    : { legend: "Who goes first", options: [["human", "You first"], ["companion", `${chosen?.name ?? "Companion"} first`], ["random", "Random"]] };
  const ready = selected.length === seats && (!game.playable || Boolean(difficulty)) && !starting;

  return <Dialog title={`Set up ${game.name}`} onClose={onClose} className="game-picker">
    <form ref={form} onSubmit={submit} className="game-picker-form">
      <div className="game-picker-summary">
        <img src={game.image} alt=""/>
        <p>{quiz ? "Choose who you’d like to play with, a category and how many questions."
          : truthOrDare ? "Choose who you’d like to play with. There are no levels or scores, just questions, dares and good company."
          : wouldYouRather ? "Choose who you’d like to play with and, if you like, a kind of question. No levels and no scores: everyone just picks a side."
          : twentyQuestions ? "Choose who you’d like to play with and how to play. Everyone guessing is one team, with twenty attempts to find the mystery."
          : game.playable ? "Choose who you’d like to play with and how hard the game should be."
            : "Pick your lineup to preview the match. The player count includes you."}</p>
      </div>
      <fieldset className="game-picker-count">
        <legend>Total players</legend>
        <div className="game-count-options">
          {game.players.map(count => <label key={count}>
            <input className="sr-only" type="radio" name="game-player-count" value={count} checked={players === count} onChange={() => changePlayers(count)}/>
            <span>{count} players</span>
          </label>)}
        </div>
      </fieldset>
      <fieldset className="game-picker-companions" aria-describedby="game-seat-count">
        <legend>{seats === 1 ? "Choose a companion" : "Choose companions"}</legend>
        <p id="game-seat-count" className="game-seat-count" role="status">{selected.length} of {seats} {seats === 1 ? "companion" : "companions"} selected</p>
        {loading && !companions.length && <p role="status">Loading companions…</p>}
        {error && <p role="alert">{error} <button type="button" className="text-button" onClick={onRetry}>Try again</button></p>}
        {!loading && !error && !companions.length && <p>No companions are available for setup.</p>}
        {companions.length > 0 && <ul className="game-picker-roster">
          {companions.map(companion => {
            const checked = selected.includes(companion.key);
            const roleId = `game-role-${companion.key}`;
            return <li key={companion.key}><label className="game-picker-option">
              <input className="sr-only" type={seats === 1 ? "radio" : "checkbox"} name="game-companion" value={companion.key}
                checked={checked} disabled={seats > 1 && !checked && selected.length >= seats}
                onChange={() => changeCompanion(companion.key)} aria-label={companion.name} aria-describedby={roleId}/>
              <Portrait image={companion.image}/>
              <span className="picker-character"><strong>{companion.name}</strong><small id={roleId}>{companion.role}</small></span>
              <span className="picker-check" aria-hidden="true">{checked && <Icon name="check" size={14}/>}</span>
            </label></li>;
          })}
        </ul>}
      </fieldset>
      {quiz && <>
        <fieldset className="game-picker-count quiz-picker-categories">
          <legend>Category</legend>
          <div className="quiz-category-options">
            {QUIZ_CATEGORIES.map(option => <label key={option.key}>
              <input className="sr-only" type="radio" name="quiz-category" value={option.key} checked={category === option.key}
                onChange={() => { changed(); setCategory(option.key); }} aria-label={option.name} aria-describedby={`quiz-category-${option.key}`}/>
              <span><strong>{option.name}</strong><small id={`quiz-category-${option.key}`}>{option.description}</small></span>
            </label>)}
          </div>
        </fieldset>
        <fieldset className="game-picker-count">
          <legend>Length</legend>
          <div className="game-count-options">
            {QUIZ_LENGTHS.map(option => <label key={option.value}>
              <input className="sr-only" type="radio" name="quiz-length" value={option.value} checked={length === option.value}
                onChange={() => { changed(); setLength(option.value); }} aria-label={`${option.name}, ${option.detail}`}/>
              <span>{option.name} · {option.value}</span>
            </label>)}
          </div>
        </fieldset>
        {startError && <p className="game-picker-error" role="alert">{startError}</p>}
      </>}
      {truthOrDare && startError && <p className="game-picker-error" role="alert">{startError}</p>}
      {wouldYouRather && <>
        <fieldset className="game-picker-count wyr-picker-categories" aria-describedby="wyr-category-note">
          <legend>Category</legend>
          <div className="game-count-options">
            {CHOICE_CATEGORIES.map(option => <label key={option.key}>
              <input className="sr-only" type="radio" name="wyr-category" value={option.key} checked={choiceFor === option.key}
                disabled={option.alone && seats > 1} onChange={() => { changed(); setChoiceCategory(option.key); }}/>
              <span>{option.name}</span>
            </label>)}
          </div>
          <p id="wyr-category-note" className="game-seat-count">Love & romance and Impossible choices are for adults playing with one companion.</p>
        </fieldset>
        {startError && <p className="game-picker-error" role="alert">{startError}</p>}
      </>}
      {twentyQuestions && <>
        <fieldset className="game-picker-count quiz-picker-categories tq-picker-modes">
          <legend>How to play</legend>
          <div className="quiz-category-options">
            {MODES.map(option => <label key={option.key}>
              <input className="sr-only" type="radio" name="tq-mode" value={option.key} checked={mode === option.key}
                onChange={() => { changed(); setMode(option.key); }} aria-label={option.name} aria-describedby={`tq-mode-${option.key}`}/>
              <span><strong>{option.name}</strong><small id={`tq-mode-${option.key}`}>{option.description}</small></span>
            </label>)}
          </div>
        </fieldset>
        {mode !== "companions_guess" && <fieldset className="game-picker-count">
          <legend>Who hosts</legend>
          <div className="game-count-options">
            {hosts.map(key => <label key={key}>
              <input className="sr-only" type="radio" name="tq-host" value={key} checked={hostFor === key}
                onChange={() => { changed(); setHost(key); }}/>
              <span>{hostName(key)}</span>
            </label>)}
          </div>
        </fieldset>}
        {hostFor !== "user" && <label className="tq-picker-category">
          <span>Category of the mystery</span>
          <select value={mysteryCategory} onChange={event => { changed(); setMysteryCategory(event.target.value); }}>
            {MYSTERY_CATEGORIES.map(option => <option key={option.key} value={option.key}>{option.name}</option>)}
          </select>
        </label>}
        <p className="game-seat-count">{hostFor === "user"
          ? "You’ll choose your secret once the game starts. Only you and the game will know it."
          : hostFor === SURPRISE ? "Whoever hosts gets a mystery from the game, or chooses their own if it’s you."
            : "The game picks the mystery for your host from its own list. Nobody guessing ever sees it."}</p>
        {startError && <p className="game-picker-error" role="alert">{startError}</p>}
      </>}
      {game.playable && !levelless && <>
        <fieldset className="game-picker-levels">
          <legend>Difficulty</legend>
          {catalogueError && <p role="alert">{catalogueError} <button type="button" className="text-button" onClick={onRetryCatalogue}>Try again</button></p>}
          {!catalogue && !catalogueError && <p role="status">Loading difficulty levels…</p>}
          {catalogue && <div className="game-level-options">
            {catalogue.levels.map(option => <label key={option.key}>
              <input className="sr-only" type="radio" name="game-level" value={option.key} checked={difficulty === option.key}
                onChange={() => { changed(); setLevel(option.key); }} aria-label={option.label}/>
              <span><strong>{option.label}</strong></span>
            </label>)}
          </div>}
          {catalogue && seats > 1 && <label className="preference-toggle game-own-levels">
            <span><strong>Set a level for each companion</strong></span>
            <input type="checkbox" role="switch" checked={Boolean(ownLevels)} onChange={event => { changed(); setOwnLevels(event.target.checked ? {} : null); }}/><i aria-hidden="true"/>
          </label>}
          {catalogue && seats > 1 && ownLevels && <ul className="game-level-list">
            {companions.filter(companion => selected.includes(companion.key)).map(companion => <li key={companion.key}>
              <label><span>{companion.name}</span>
                <select value={ownLevels[companion.key] ?? difficulty} aria-label={`${companion.name}’s level`}
                  onChange={event => { changed(); setOwnLevels({ ...ownLevels, [companion.key]: event.target.value }); }}>
                  {catalogue.levels.map(option => <option key={option.key} value={option.key}>{option.label}</option>)}
                </select></label>
            </li>)}
          </ul>}
        </fieldset>
        {chosenColour && <fieldset className="game-picker-count">
          <legend>Your colour</legend>
          <div className="game-count-options">
            {catalogue.colours.map(option => <label key={option}>
              <input className="sr-only" type="radio" name="game-colour" value={option} checked={chosenColour === option}
                onChange={() => { changed(); setColour(option); }}/>
              <span className={`game-colour ludo-${option}`}><i/>{option[0].toUpperCase() + option.slice(1)}</span>
            </label>)}
          </div>
        </fieldset>}
        <fieldset className="game-picker-count">
          <legend>{opening.legend}</legend>
          <div className="game-count-options">
            {opening.options.map(([value, label]) => <label key={value}>
              <input className="sr-only" type="radio" name="game-first" value={value} checked={first === value}
                onChange={() => { changed(); setFirst(value); }}/>
              <span>{label}</span>
            </label>)}
          </div>
        </fieldset>
        {startError && <p className="game-picker-error" role="alert">{startError}</p>}
      </>}
      <div className="game-picker-actions">
        <button type="button" className="button soft" onClick={onClose}>Cancel</button>
        {game.playable
          ? <button className="button primary game-primary" type="submit" disabled={!ready}>
            {starting ? "Starting…" : startError ? "Try again" : "Start match"} <Icon name="arrow" size={16}/></button>
          : <button className="button primary game-primary" type="submit" disabled={selected.length !== seats}>Preview match <Icon name="arrow" size={16}/></button>}
      </div>
    </form>
  </Dialog>;
}
