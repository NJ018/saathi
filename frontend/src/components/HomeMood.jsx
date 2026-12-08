import { useState } from "react";
import { readStored, writeStored } from "../lib/state";
import { moods } from "../lib/moods";
import MoodPicker from "./MoodPicker";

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
    <MoodPicker options={moods} value={selected?.id} onChange={updateMood} legend="Daily mood check-in" describedBy="mood-status"/>
    <div className="mood-feedback">
      <p id="mood-status" role="status">{!storageAvailable ? "Available for this visit." : selected ? "Saved for today on this device." : "Your choice stays on this device."}</p>
      {selected && <button className="text-button" onClick={() => updateMood(null)}>Clear mood</button>}
    </div>
  </section>;
}
