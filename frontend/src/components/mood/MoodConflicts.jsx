import { useState } from "react";
import { formatLocalDay } from "../../lib/dates";
import { intensityLabel, moodLabel } from "../../lib/moods";

// Shown when this tab and another one changed the same check-in at the same moment. Nothing was chosen for
// the user: what is stored now stays until they pick a version.
const copy = {
  changed: { what: "was changed in another tab at the same time as here.", mine: "Keep this tab’s version", theirs: "Keep the other tab’s version" },
  deleted: { what: "was deleted in another tab while you changed it here.", mine: "Keep my version", theirs: "Leave it deleted" },
  kept: { what: "was changed in another tab after you deleted it here.", mine: "Delete it", theirs: "Keep it" },
};

const failures = {
  "home-taken": "That day already has a Home check-in, so this one couldn’t be brought back.",
  conflict: "It changed again in the meantime. The latest version is shown.",
  storage: "Your browser didn’t let JoySide AI save this. Nothing was changed.",
};

function describe(record, language) {
  const parts = [moodLabel(record.mood, language)];
  if (record.intensity) parts.push(intensityLabel(record.intensity, language).toLowerCase());
  if (record.note) parts.push("with a note");
  return parts.join(", ");
}

const keyOf = conflict => `${conflict.kind}:${(conflict.mine ?? conflict.theirs).id}:${conflict.mine?.version}:${conflict.theirs?.version}`;

export default function MoodConflicts({ conflicts, language, onResolve }) {
  const [failure, setFailure] = useState("");
  if (!conflicts.length) return null;

  function resolve(conflict, choice) {
    const result = onResolve(conflict, choice);
    setFailure(result?.error ? failures[result.error] ?? "That couldn’t be saved. Nothing was changed." : "");
  }

  return <section className="mood-conflicts" role="alert" aria-label="Check-ins changed in two tabs">
    <ul>
      {conflicts.map(conflict => {
        const { kind, mine, theirs } = conflict;
        const record = mine ?? theirs;
        const text = copy[kind] ?? copy.changed;
        return <li key={keyOf(conflict)}>
          <p>Your check-in from {formatLocalDay(record.day, { weekday: "long", month: "long", day: "numeric" })} {text.what}</p>
          {mine && <p className="mood-conflict-version">This tab: {describe(mine, language)}</p>}
          {theirs && <p className="mood-conflict-version">Other tab: {describe(theirs, language)}</p>}
          <div className="mood-conflict-actions">
            <button type="button" className="button soft" onClick={() => resolve(conflict, "mine")}>{text.mine}</button>
            <button type="button" className="button soft" onClick={() => resolve(conflict, "theirs")}>{text.theirs}</button>
          </div>
        </li>;
      })}
    </ul>
    {failure && <p className="mood-conflict-failure">{failure}</p>}
  </section>;
}
