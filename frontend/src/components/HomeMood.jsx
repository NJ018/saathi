import { useState } from "react";
import { localDay, parseLocalDay, shiftDay } from "../lib/dates";
import { homeTwins, mergeCheckins } from "../lib/mood/cloud";
import { quickCheckinFor } from "../lib/mood/store";
import useCloudMoods from "../lib/mood/useCloudMoods";
import useMoods, { stampNow } from "../lib/mood/useMoods";
import { moodLabel, moodsFor } from "../lib/moods";
import MoodConflicts from "./mood/MoodConflicts";
import MoodPicker from "./MoodPicker";
import ScreenLink from "./ScreenLink";

// Home's quick check-in: one a day, kept with the rest of the account's check-ins (docs/MOOD_INSIGHTS.md#homes-quick-check-in).
// Choosing another mood changes today's check-in, and Clear deletes it and nothing else. When this device
// shows the cloud mood history, today's check-in is changed or cleared where it is kept, and a new one goes
// where the user chose for new check-ins. Nothing is shown as saved until it is.
const failures = {
  clock: "Not saved. Your device’s date looks wrong, so check its date and time and try again.",
  storage: "Not saved. Your browser isn’t letting JoySide AI keep moods right now.",
};

const nextDay = day => localDay(shiftDay(parseLocalDay(day), 1));

export default function HomeMood({ accountId, day, language, cloud: showCloud = false, newIn = "device", navigate }) {
  const moods = useMoods(accountId);
  const cloud = useCloudMoods(accountId, showCloud, { from: day, to: nextDay(day) });
  // The day of the last choice made here. Home's clock ticks every 30 seconds, so just after midnight a choice
  // can already belong to a day the clock hasn't reached yet.
  const [choiceDay, setChoiceDay] = useState(null);
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const shownDay = choiceDay && choiceDay > day ? choiceDay : day;
  const options = moodsFor(language, { quick: true });
  const readable = moods.status === "ready";
  const cloudReady = cloud?.status === "ready";
  const checking = cloud?.status === "loading";
  const all = cloudReady ? mergeCheckins(moods.checkins, cloud.checkins) : moods.checkins;
  const newInCloud = Boolean(cloud) && newIn === "cloud";
  const current = readable ? quickCheckinFor(all, shownDay) : undefined;
  const selected = current && options.find(mood => mood.id === current.mood);
  const twin = readable && cloudReady ? homeTwins(all).find(pair => pair.day === shownDay) : undefined;
  const detailed = readable && !current ? all.filter(item => item.day === shownDay && item.source === "mood-insights").length : 0;

  async function inCloud(work) {
    setBusy(true);
    try { return await work(); } finally { setBusy(false); }
  }

  function cloudFailed(result, verb = "saved") {
    if (result.conflict) {
      cloud.reload();
      return "Another device saved a check-in for today first, so it’s shown now. Choose again to change it.";
    }
    return `Not ${verb}. ${result.message}`;
  }

  async function choose(mood) {
    const stamp = stampNow();
    if (!stamp) { setNotice(failures.clock); return; }
    const slot = quickCheckinFor(all, stamp.day);
    if (slot?.location === "cloud") {
      if (slot.mood === mood) return;
      const result = await inCloud(() => cloud.update(slot, { mood }, stamp.day === slot.day ? stamp : null));
      if (result.checkin && slot.copyKept) {
        // The copy kept on this device changes with it, so the two still show as one.
        if (!moods.setQuickMood(mood).error) moods.markUploaded([slot.clientId]);
      }
      setChoiceDay(stamp.day);
      setNotice(result.checkin ? "" : cloudFailed(result));
      return;
    }
    if (!slot && newInCloud) {
      if (!cloud.writable) {
        setNotice(cloud.status === "ready" ? "Not saved. The cloud mood history is off. Turn it on, or keep new check-ins on this device, in Settings."
          : "Not saved. Your cloud mood history can’t be reached right now. Check your connection and try again.");
        return;
      }
      const result = await inCloud(() => cloud.create({ id: crypto.randomUUID(), mood, intensity: null, note: "", source: "home",
        createdAt: Date.now(), ...stamp }));
      setChoiceDay(stamp.day);
      setNotice(result.checkin ? "" : cloudFailed(result));
      return;
    }
    const result = moods.setQuickMood(mood);
    if (result.day) setChoiceDay(result.day);
    setNotice(result.error ? failures[result.error] ?? "Not saved. Please try again." : "");
  }

  async function clear() {
    if (current.location === "cloud") {
      const result = await inCloud(() => cloud.remove(current));
      if (result.ok && current.copyKept) moods.removeCheckin(current.clientId);
      setNotice(result.ok ? "Today’s mood was cleared." : cloudFailed(result, "cleared"));
      return;
    }
    const result = moods.clearQuickMood(shownDay);
    setNotice(result.error ? failures[result.error] ?? "Not cleared. Please try again." : "Today’s mood was cleared.");
  }

  // Today has a Home check-in here and a different one in the cloud. Keeping one deletes the other.
  async function keep(choice) {
    if (choice === "mine") {
      const result = await inCloud(() => cloud.remove(twin.theirs));
      setNotice(result.ok ? "Kept this device’s check-in. The cloud’s was deleted." : `Nothing changed. ${result.message}`);
      return;
    }
    const result = moods.removeCheckin(twin.mine.id, twin.mine.version);
    setNotice(result.error ? "Nothing changed. This browser couldn’t remove this device’s check-in." : "Kept the cloud’s check-in. This device’s was removed.");
  }

  let status = newInCloud ? "Your choice is saved in your cloud mood history." : "Your choice stays on this device.";
  if (!readable) status = moods.status === "unavailable" ? "Your browser isn’t letting JoySide AI read saved moods right now."
    : "Your saved moods on this device can’t be read, so nothing new is saved here.";
  else if (notice) status = notice;
  else if (checking && !current) status = "Checking your cloud mood history…";
  else if (selected) status = current.location === "cloud" ? "Saved for today in your cloud mood history." : "Saved for today on this device.";
  else if (current) status = "Today’s check-in uses a mood this version doesn’t know.";
  else if (cloud?.status === "error") status = cloud.error;

  return <section className="home-mood" aria-labelledby="mood-heading">
    <h2 id="mood-heading">How are you feeling?</h2>
    <MoodPicker options={options} value={selected?.id} onChange={choose} legend="Daily mood check-in" describedBy="mood-status"
      disabled={!readable || busy || (checking && !current)}/>
    <div className="mood-feedback">
      <p id="mood-status" role="status">{status}</p>
      {current && readable && <button className="text-button" disabled={busy} onClick={clear}>Clear mood</button>}
      {detailed > 0 && <ScreenLink to="mood-insights" navigate={navigate} className="text-button">
        {detailed === 1 ? "1 check-in today in Mood Insights" : `${detailed} check-ins today in Mood Insights`}</ScreenLink>}
      {!readable && moods.status !== "unavailable" && <ScreenLink to="mood-insights" navigate={navigate} className="text-button">Open Mood Insights</ScreenLink>}
    </div>
    {twin && <div className="mood-home-choices" role="group" aria-label="Two check-ins for today">
      <p>Today has a Home check-in on this device (<strong>{moodLabel(twin.mine.mood, language)}</strong>) and another in your cloud mood history
        {" "}(<strong>{moodLabel(twin.theirs.mood, language)}</strong>). Which should Home keep? The other is deleted.</p>
      <div className="settings-actions">
        <button className="button soft" disabled={busy} onClick={() => keep("mine")}>Keep this device’s</button>
        <button className="button soft" disabled={busy} onClick={() => keep("theirs")}>Keep the cloud’s</button>
      </div>
    </div>}
    <MoodConflicts conflicts={moods.conflicts} language={language} onResolve={moods.resolveConflict}/>
  </section>;
}
