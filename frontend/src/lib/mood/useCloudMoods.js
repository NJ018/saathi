// The account's cloud mood history, once this device has chosen to show it (docs/MOOD_INSIGHTS.md).
//
// It loads the check-ins dated in the range a screen shows (at most 366 days, without notes), so charts,
// filters and the calendar work on the device and nothing typed is sent. It refreshes when the screen
// opens, when the tab comes back into view, when the browser reconnects, and when another tab says the
// history changed. Nothing polls. Answers that arrive after the account changed, the range moved or the
// screen closed are ignored.
import { useCallback, useEffect, useRef, useState } from "react";
import { createMoodCheckin, deleteMoodCheckin, getMoodCheckin, getMoodCheckins, getMoodSettings, importMoodCheckins,
  updateMoodCheckin } from "../../api/client.js";
import { cloudCheckin, toCloud } from "./cloud.js";

const offline = error => error instanceof TypeError;
export const moodChannelName = accountId => `saathi-moods:${accountId}`;

function message(error, fallback) {
  if (offline(error)) return "You’re offline, so this wasn’t saved to the cloud. Try again when you’re back online.";
  return error?.message || fallback;
}

export default function useCloudMoods(accountId, enabled, { from, to }) {
  const [state, setState] = useState({ status: enabled ? "loading" : "idle", settings: null, checkins: [], error: "" });
  const live = useRef({ token: 0, mounted: true });
  const settings = useRef(null);
  const channel = useRef(null);

  const apply = useCallback((token, change) => {
    if (live.current.mounted && live.current.token === token) setState(previous => ({ ...previous, ...change(previous) }));
  }, []);

  const load = useCallback(async () => {
    const token = ++live.current.token;
    try {
      const current = await getMoodSettings(accountId);
      if (live.current.token !== token) return;
      settings.current = current;
      apply(token, () => ({ settings: current }));
      const checkins = [];
      let cursor = null;
      do {
        const page = await getMoodCheckins(accountId, { from, to, cursor });
        if (live.current.token !== token) return;
        checkins.push(...page.items.map(cloudCheckin));
        cursor = page.next_cursor;
      } while (cursor);
      apply(token, () => ({ status: "ready", checkins, error: "" }));
    } catch (error) {
      apply(token, () => ({ status: "error", error: offline(error) ? "You’re offline. Cloud check-ins will show again when you reconnect."
        : "Your cloud mood history couldn’t be loaded. Check-ins on this device are shown." }));
    }
  }, [accountId, apply, from, to]);

  useEffect(() => {
    live.current.mounted = true;
    if (!enabled) return undefined;
    load();
    const refresh = () => { if (document.visibilityState !== "hidden") load(); };
    window.addEventListener("focus", refresh);
    window.addEventListener("online", refresh);
    document.addEventListener("visibilitychange", refresh);
    if (typeof BroadcastChannel === "function") {
      channel.current = new BroadcastChannel(moodChannelName(accountId));
      channel.current.onmessage = refresh;
    }
    return () => {
      live.current.mounted = false;
      live.current.token += 1;
      window.removeEventListener("focus", refresh);
      window.removeEventListener("online", refresh);
      document.removeEventListener("visibilitychange", refresh);
      channel.current?.close();
      channel.current = null;
    };
  }, [accountId, enabled, load]);

  // Other tabs learn only that something changed, never what.
  const announce = () => channel.current?.postMessage({ type: "changed" });

  function settle(checkin) {
    if (!live.current.mounted) return;
    setState(previous => ({ ...previous, checkins: [...previous.checkins.filter(item => item.id !== checkin.id), checkin] }));
  }

  function adopt(error) {
    if (!error.moodSettings) return;
    settings.current = error.moodSettings;
    if (live.current.mounted) setState(previous => ({ ...previous, settings: error.moodSettings }));
  }

  function failure(error, fallback) {
    if (error.checkin) return { conflict: cloudCheckin(error.checkin), code: error.code };
    if (error.code === "mood_sync_changed") {
      adopt(error);
      return { changed: true, message: "Your cloud mood history changed on another device. Check it, then try again." };
    }
    if (error.code === "mood_sync_off") {
      adopt(error);
      return { off: true, message: "The cloud mood history was turned off, so this wasn’t saved there." };
    }
    if (error.status === 404 || error.status === 410) {
      load();
      return { gone: true, message: "This check-in is no longer in your cloud mood history." };
    }
    return { offline: offline(error), message: message(error, fallback) };
  }

  const ready = () => {
    const current = settings.current;
    return current?.available && current?.enabled ? current : null;
  };

  // A new check-in, made now. `checkin` has the device record's shape and ID, so a retry finds it.
  async function create(checkin) {
    const current = ready();
    if (!current) return { off: true, message: "The cloud mood history is off, so this wasn’t saved there." };
    try {
      const saved = cloudCheckin(await createMoodCheckin(accountId, { ...toCloud(checkin), generation: current.generation }));
      settle(saved);
      announce();
      return { checkin: saved };
    } catch (error) {
      return failure(error, "The cloud mood history couldn’t save this check-in.");
    }
  }

  // `changes` holds mood, intensity or note; `reselect` re-dates a Home check-in to the moment it was chosen again.
  async function update(checkin, changes, reselect = null) {
    const current = ready();
    if (!current) return { off: true, message: "The cloud mood history is off, so this wasn’t saved there." };
    const body = { version: checkin.version, generation: current.generation, ...changes,
      ...(reselect ? { recorded_at: reselect.recordedAt, time_zone: reselect.timeZone } : {}) };
    try {
      const saved = cloudCheckin(await updateMoodCheckin(accountId, checkin.id, body));
      settle(saved);
      announce();
      return { checkin: saved };
    } catch (error) {
      if (error.code === "mood_sync_changed" && error.moodSettings?.enabled) {
        adopt(error);                 // an edit can be sent again in the new generation
        try {
          const saved = cloudCheckin(await updateMoodCheckin(accountId, checkin.id, { ...body, generation: error.moodSettings.generation }));
          settle(saved);
          announce();
          return { checkin: saved };
        } catch (again) {
          return failure(again, "The cloud mood history couldn’t save this change.");
        }
      }
      return failure(error, "The cloud mood history couldn’t save this change.");
    }
  }

  async function remove(checkin) {
    try {
      await deleteMoodCheckin(accountId, checkin.id, checkin.version, settings.current?.generation ?? 1);
    } catch (error) {
      if (error.status !== 404) return failure(error, "The cloud mood history couldn’t delete this check-in.");
    }
    if (live.current.mounted) setState(previous => ({ ...previous, checkins: previous.checkins.filter(item => item.id !== checkin.id) }));
    announce();
    return { ok: true };
  }

  // The note of one cloud check-in, fetched only when the user opens it.
  async function readNote(checkin) {
    try {
      return { note: (await getMoodCheckin(accountId, checkin.id)).note };
    } catch (error) {
      return failure(error, "This note couldn’t be loaded.");
    }
  }

  // Device check-ins the user chose to save in the cloud, one batch at a time, each reported.
  async function upload(batch, revive = []) {
    const current = ready();
    if (!current) return { off: true, message: "The cloud mood history is off, so nothing was saved there." };
    try {
      const report = await importMoodCheckins(accountId, { generation: current.generation, checkins: batch.map(toCloud), revive });
      settings.current = report.settings;
      if (live.current.mounted) setState(previous => ({ ...previous, settings: report.settings }));
      announce();
      return { results: report.results.map(item => ({ ...item, checkin: item.checkin ? cloudCheckin(item.checkin) : null })) };
    } catch (error) {
      return failure(error, "The cloud mood history couldn’t save these check-ins.");
    }
  }

  if (!enabled) return null;
  const writable = Boolean(state.settings?.available && state.settings?.enabled);
  return { ...state, writable, reload: load, create, update, remove, readNote, upload };
}
