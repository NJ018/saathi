import { useState } from "react";
import { readStored, writeStored } from "../lib/state";

const moods = [
  { id: "low", label: "Low", tone: "lilac", eyes: "M8 10.5h.01m8 0h.01", mouth: "M9 16c1.4-2 4.6-2 6 0" },
  { id: "tense", label: "Tense", tone: "peach", eyes: "m7 10 2 1m8-1-2 1", mouth: "m9 15 2 1 2-1 2 1" },
  { id: "okay", label: "Okay", tone: "sand", eyes: "M8 10.5h.01m8 0h.01", mouth: "M9.5 15h5" },
  { id: "good", label: "Good", tone: "sage", eyes: "M8 10.5h.01m8 0h.01", mouth: "M8.5 14c1.4 2.5 5.6 2.5 7 0" },
  { id: "great", label: "Great", tone: "honey", eyes: "M6.5 10.5c.6-1.5 2.4-1.5 3 0m5 0c.6-1.5 2.4-1.5 3 0", mouth: "M8.5 14h7c-.6 3.8-6.4 3.8-7 0Z" },
];

function MoodFace({ mood }) {
  return <span className={`mood-face tone-${mood.tone}`}>
    <svg viewBox="0 0 24 24" width="25" height="25" fill="none" stroke="currentColor" strokeWidth="1.35" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <circle cx="12" cy="12" r="9.5"/><path d={mood.eyes}/><path d={mood.mouth}/>
    </svg>
  </span>;
}

export default function HomeMood({ accountId, day }) {
  const storageKey = `saathi_daily_mood:${accountId}`;
  const [entry, setEntry] = useState(() => readStored(storageKey, null));
  const [storageAvailable, setStorageAvailable] = useState(true);
  const selected = entry?.day === day ? moods.find(mood => mood.id === entry.mood) : undefined;

  function updateMood(mood) {
    const next = mood ? { day, mood } : null;
    setEntry(next);
    setStorageAvailable(writeStored(storageKey, next));
  }

  return <section className="home-mood" aria-labelledby="mood-heading">
    <h2 id="mood-heading">How are you feeling?</h2>
    <fieldset aria-describedby="mood-status">
      <legend>Daily mood check-in</legend>
      <div className="mood-options">
        {moods.map(mood => <label className="mood-option" key={mood.id}>
          <input className="sr-only" type="radio" name="daily-mood" value={mood.id} checked={selected?.id === mood.id} onChange={() => updateMood(mood.id)}/>
          <MoodFace mood={mood}/><span>{mood.label}</span>
        </label>)}
      </div>
    </fieldset>
    <div className="mood-feedback">
      <p id="mood-status" role="status">{!storageAvailable ? "Available for this visit." : selected ? "Saved for today on this device." : "Your choice stays on this device."}</p>
      {selected && <button className="text-button" onClick={() => updateMood(null)}>Clear mood</button>}
    </div>
  </section>;
}
