// My Diary's cloud journal for one account, once this device has chosen to show it.
//
// It loads every cloud entry (the server allows at most 1,000), so search, filters and the calendar work
// on the device and search terms are never sent. It refreshes when My Diary opens, when the tab comes back
// into view, when the browser reconnects, and when another tab says the journal changed. Nothing polls.
// Answers that arrive after the account changed, or after My Diary closed, are ignored.
import { useCallback, useEffect, useRef, useState } from "react";
import { createDiaryEntry, deleteDiaryEntry, getDiaryEntries, getDiarySettings, updateDiaryEntry } from "../../api/client.js";
import { cloudEntry, mergeJournals, toCloud } from "./cloud.js";

const PAGE = 100;
const offline = error => error instanceof TypeError;
export const channelName = accountId => `saathi-diary:${accountId}`;

function message(error, fallback) {
  if (offline(error)) return "You’re offline. Your writing is kept on this device as a draft. Save again when you’re back online.";
  return error?.message || fallback;
}

export default function useCloudJournal(accountId, enabled) {
  const [state, setState] = useState({ status: enabled ? "loading" : "idle", settings: null, entries: [], error: "" });
  const live = useRef({ token: 0, mounted: true });
  const settings = useRef(null);
  const channel = useRef(null);

  const apply = useCallback((token, change) => {
    if (live.current.mounted && live.current.token === token) setState(previous => ({ ...previous, ...change(previous) }));
  }, []);

  const load = useCallback(async () => {
    const token = ++live.current.token;
    try {
      const current = await getDiarySettings(accountId);
      if (live.current.token !== token) return;
      settings.current = current;
      apply(token, () => ({ settings: current }));
      const entries = [];
      let cursor = null;
      do {
        const page = await getDiaryEntries(accountId, { cursor, limit: PAGE });
        if (live.current.token !== token) return;
        entries.push(...page.items.map(cloudEntry));
        cursor = page.next_cursor;
      } while (cursor);
      apply(token, () => ({ status: "ready", entries, error: "" }));
    } catch (error) {
      apply(token, () => ({ status: "error", error: offline(error) ? "You’re offline. Cloud entries will show again when you reconnect."
        : "Your cloud journal couldn’t be loaded. Entries on this device are shown." }));
    }
  }, [accountId, apply]);

  useEffect(() => {
    live.current.mounted = true;
    if (!enabled) return undefined;
    load();
    const refresh = () => { if (document.visibilityState !== "hidden") load(); };
    window.addEventListener("focus", refresh);
    window.addEventListener("online", refresh);
    document.addEventListener("visibilitychange", refresh);
    if (typeof BroadcastChannel === "function") {
      channel.current = new BroadcastChannel(channelName(accountId));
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

  function settle(entry) {
    setState(previous => ({ ...previous, entries: [...previous.entries.filter(item => item.id !== entry.id), entry] }));
  }

  async function adopt(error) {
    if (error.diarySettings) {
      settings.current = error.diarySettings;
      if (live.current.mounted) setState(previous => ({ ...previous, settings: error.diarySettings }));
    }
  }

  async function save({ id, base, fields }, retried = false) {
    const current = settings.current;
    if (!current?.available || !current?.enabled) {
      return { off: true, message: "The cloud journal is off, so this entry wasn’t saved there. Your writing is kept on this device as a draft." };
    }
    try {
      const saved = base === null
        ? await createDiaryEntry(accountId, { ...toCloud({ id, title: "", mood: "", tags: [], ...fields, createdAt: Date.now() }),
          generation: current.generation })
        : await updateDiaryEntry(accountId, id, { version: base, generation: current.generation, ...fields });
      const entry = cloudEntry(saved);
      if (live.current.mounted) settle(entry);
      announce();
      return { entry };
    } catch (error) {
      if (error.entry) return { conflict: cloudEntry(error.entry) };
      if (error.code === "diary_sync_changed") {
        await adopt(error);
        // An edit can be sent again in the new generation; a new entry waits for the user to save again.
        if (base !== null && !retried && settings.current?.enabled) return save({ id, base, fields }, true);
        return { message: "Your cloud journal changed on another device. Check it, then save again." };
      }
      if (error.code === "diary_sync_off") {
        await adopt(error);
        return { off: true, message: "The cloud journal was turned off, so this entry wasn’t saved there. Your writing is kept on this device as a draft." };
      }
      if (error.status === 404 || error.status === 410) {
        // Another device may have deleted everything and moved the generation on. Catch up now, so saving
        // as a new entry (still the user's choice) isn't refused once more for the old generation.
        await load();
        return { gone: true, message: "This entry is no longer in the cloud journal. You can save your writing as a new entry or copy it." };
      }
      return { offline: offline(error), message: message(error, "The cloud journal couldn’t save the entry.") };
    }
  }

  async function remove({ id, base }) {
    const current = settings.current;
    try {
      await deleteDiaryEntry(accountId, id, base, current?.generation ?? 1);
    } catch (error) {
      if (error.entry) return { conflict: cloudEntry(error.entry) };
      if (error.code === "diary_sync_changed") {
        await adopt(error);
        return { message: "Your cloud journal changed on another device. Check the entry, then delete it again." };
      }
      if (error.status !== 404) return { message: message(error, "The cloud journal couldn’t delete the entry.") };
    }
    if (live.current.mounted) setState(previous => ({ ...previous, entries: previous.entries.filter(item => item.id !== id) }));
    announce();
    return { ok: true };
  }

  if (!enabled) return null;
  const writable = Boolean(state.settings?.available && state.settings?.enabled);
  return {
    ...state, writable, reload: load, save, remove,
    merge: device => mergeJournals(device, state.entries),
  };
}
