import { useCallback, useEffect, useRef, useState } from "react";
import { createRelaxSession, getCurrentRelax, getRelaxCatalog, getRelaxSession, relaxAction, relaxEncouragement,
  updateRelaxSession } from "../../api/client";
import { forgetIntention, keepOnlyIntention, readRelaxLocal, relaxErrorText, relaxSignals,
  writeRelaxLocal } from "../../lib/relax/session";
import { dueAt } from "../../lib/relax/timer";

export const OPEN = ["ready", "running", "paused", "waiting"];
const WAKE_CHECK_MS = 2000;
export const isOpen = session => OPEN.includes(session?.status);

// The Relax session this page shows, kept in step with the server, the account's other tabs and the
// timer. The server answers every request with the whole session and the time its phase has run; the
// page counts on from when the answer arrived. Nothing here repeats on a timer: the only automatic request
// is one `complete` when the countdown reaches zero, and the reply says whether the server agreed.
export default function useRelaxSession(accountId) {
  const [catalog, setCatalog] = useState(null);
  const [catalogError, setCatalogError] = useState("");
  const [view, setView] = useState({ session: null, receivedAt: 0 });
  const [restored, setRestored] = useState(false);
  const [awayNotice, setAwayNotice] = useState(null);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [reload, setReload] = useState(0);
  const viewRef = useRef(view);
  const signals = useRef(null);
  const audioListeners = useRef(new Set());
  viewRef.current = view;

  const adopt = useCallback(session => {
    setView(previous => {
      // A slow reply must not put back an older version of the session this page already has.
      if (session && previous.session?.id === session.id && session.version < previous.session.version) return previous;
      return { session: session?.status === "discarded" ? null : session, receivedAt: Date.now() };
    });
    if (session && isOpen(session)) writeRelaxLocal(accountId, { last: session.id });
    else if (session) forgetIntention(accountId, session.id);
  }, [accountId]);

  // The session on screen is gone from the server (deleted, or closed before it started).
  const gone = useCallback(() => {
    const shown = viewRef.current.session;
    if (shown) forgetIntention(accountId, shown.id);
    adopt(null);
  }, [accountId, adopt]);

  // The server's answer to "which session is open?": every other intention on this device is stale.
  const adoptCurrent = useCallback(session => {
    keepOnlyIntention(accountId, session && isOpen(session) ? session.id : null);
    adopt(session);
  }, [accountId, adopt]);

  const failed = useCallback((err, { quiet = false } = {}) => {
    if (err?.session) adopt(err.session);
    if (err?.code === "session_not_found") gone();
    if (!quiet || err?.code === "session_not_found") setError(relaxErrorText(err));
  }, [adopt, gone]);

  // Ask again for the session on screen, or for the account's open session when none is.
  const refresh = useCallback(async () => {
    const shown = viewRef.current.session;
    try {
      if (shown) adopt(await getRelaxSession(accountId, shown.id));
      else adoptCurrent((await getCurrentRelax(accountId)).session);
    } catch (err) {
      if (err?.code === "session_not_found") gone();
    }
  }, [accountId, adopt, adoptCurrent, gone]);

  useEffect(() => {
    let live = true;
    setCatalogError("");
    getRelaxCatalog(accountId).then(value => live && setCatalog(value))
      .catch(() => live && setCatalogError("Relax Together couldn't load. Check your connection and try again."));
    return () => { live = false; };
  }, [accountId, reload]);

  // On opening: the open session, if any, already brought up to date by the server. A session last seen
  // here that has since finished (its timer ran out while the page was closed) is mentioned once.
  useEffect(() => {
    let live = true;
    (async () => {
      try {
        const { session } = await getCurrentRelax(accountId);
        if (!live) return;
        keepOnlyIntention(accountId, session && isOpen(session) ? session.id : null);
        if (session) adopt(session);
        else {
          const last = readRelaxLocal(accountId).last;
          if (last) {
            writeRelaxLocal(accountId, { last: null });
            const earlier = await getRelaxSession(accountId, last).catch(() => null);
            if (live && earlier?.finished === "away") setAwayNotice(earlier);
          }
        }
      } catch {
        // The library still works; the Resume card appears once the session can be read.
      } finally {
        if (live) setRestored(true);
      }
    })();
    return () => { live = false; };
  }, [accountId, adopt]);

  useEffect(() => {
    const channel = relaxSignals(accountId, notice => {
      if (notice.kind === "session") refresh();
      else audioListeners.current.forEach(listener => listener());
    });
    signals.current = channel;
    const visible = () => { if (document.visibilityState === "visible") refresh(); };
    document.addEventListener("visibilitychange", visible);
    window.addEventListener("pageshow", refresh);
    window.addEventListener("online", refresh);
    return () => {
      channel.close();
      signals.current = null;
      document.removeEventListener("visibilitychange", visible);
      window.removeEventListener("pageshow", refresh);
      window.removeEventListener("online", refresh);
    };
  }, [accountId, refresh]);

  const run = useCallback(async (label, send, { quiet = false } = {}) => {
    if (!quiet) { setBusy(label); setError(""); }
    try {
      const session = await send();
      adopt(session);
      signals.current?.notify(session?.id ?? null);
      return session;
    } catch (err) {
      failed(err, { quiet });
      return null;
    } finally {
      if (!quiet) setBusy("");
    }
  }, [adopt, failed]);

  const act = useCallback((type, options) => {
    const { session } = viewRef.current;
    if (!session) return Promise.resolve(null);
    return run(type, () => relaxAction(accountId, session.id, type, session.version), options);
  }, [accountId, run]);

  // When the countdown reaches zero, tell the server once. The server decides: if the phase isn't due yet by
  // its clock, nothing is recorded and the reply carries the time still left, so the countdown starts again
  // from that. A sleeping device holds timers back, so the clock is also looked at every few seconds, which
  // sends nothing until the due time has passed.
  useEffect(() => {
    const due = dueAt(view.session, view.receivedAt);
    if (due == null) return undefined;
    let sent = false;
    const send = () => {
      if (sent || Date.now() < due) return;
      sent = true;
      act("complete", { quiet: true });
    };
    const timer = setTimeout(send, Math.max(0, due - Date.now()) + 50);
    const watch = setInterval(send, WAKE_CHECK_MS);
    return () => { clearTimeout(timer); clearInterval(watch); };
  }, [view, act]);

  // Returns { session } or { error }, so the page can offer to resume a session that is still open.
  const create = useCallback(async body => {
    setBusy("create");
    setError("");
    try {
      const session = await createRelaxSession(accountId, body);
      adopt(session);
      signals.current?.notify(session.id);
      return { session };
    } catch (err) {
      failed(err);
      return { error: err };
    } finally {
      setBusy("");
    }
  }, [accountId, adopt, failed]);
  const patch = useCallback(fields => {
    const { session } = viewRef.current;
    if (!session) return Promise.resolve(null);
    return run("patch", () => updateRelaxSession(accountId, session.id, { version: session.version, ...fields }), { quiet: true });
  }, [accountId, run]);
  const encourage = useCallback(() => {
    const { session } = viewRef.current;
    if (!session) return Promise.resolve(null);
    return run("encourage", () => relaxEncouragement(accountId, session.id, session.version));
  }, [accountId, run]);

  // Another tab started playing sound: `listener` should pause this tab's.
  const onOtherAudio = useCallback(listener => {
    audioListeners.current.add(listener);
    return () => audioListeners.current.delete(listener);
  }, []);
  const claimAudio = useCallback(() => signals.current?.playing(), []);

  return {
    catalog, catalogError, retryCatalog: () => setReload(value => value + 1),
    session: view.session, receivedAt: view.receivedAt, restored, awayNotice, dismissAway: () => setAwayNotice(null),
    busy, error, clearError: () => setError(""), showError: setError,
    create, act, patch, encourage, refresh, clear: () => setView({ session: null, receivedAt: Date.now() }),
    onOtherAudio, claimAudio,
  };
}

// The time now, refreshed every `interval` ms while `active`, so a countdown repaints. Repainting only:
// nothing is sent.
export function useNow(active, interval = 1000) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    setNow(Date.now());
    if (!active) return undefined;
    const timer = setInterval(() => setNow(Date.now()), interval);
    return () => clearInterval(timer);
  }, [active, interval]);
  return now;
}
