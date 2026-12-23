// Relax Together timing on the page. The server owns the clock: each session it sends says how long the
// current phase has run (`elapsed_ms`) at the moment it answered. The page counts on from the moment the
// answer arrived, on its own clock, so a device clock set wrong makes no difference. Ticks only repaint;
// they never change a session or send anything.

export function elapsedAt(session, receivedAt, now) {
  if (!session) return 0;
  const running = session.status === "running" && session.phase_ms != null;
  const elapsed = session.elapsed_ms + (running ? Math.max(0, now - receivedAt) : 0);
  return session.phase_ms == null ? elapsed : Math.min(elapsed, session.phase_ms);
}

export function remainingAt(session, receivedAt, now) {
  if (session?.phase_ms == null) return null;
  return Math.max(0, session.phase_ms - elapsedAt(session, receivedAt, now));
}

// When, on this device's clock, the running phase reaches zero; null if nothing is counting down.
export function dueAt(session, receivedAt) {
  if (session?.status !== "running" || session.phase_ms == null) return null;
  return receivedAt + Math.max(0, session.phase_ms - session.elapsed_ms);
}

export function clock(ms) {
  const total = Math.max(0, Math.ceil((ms ?? 0) / 1000));
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const seconds = String(total % 60).padStart(2, "0");
  return hours ? `${hours}:${String(minutes).padStart(2, "0")}:${seconds}` : `${String(minutes).padStart(2, "0")}:${seconds}`;
}

// "1 hr 5 min", "12 min", "45 sec": for history and totals.
export function spoken(ms) {
  const seconds = Math.round((ms ?? 0) / 1000);
  if (seconds < 60) return `${seconds} sec`;
  const minutes = Math.round(seconds / 60);
  return minutes >= 60 ? `${Math.floor(minutes / 60)} hr${minutes % 60 ? ` ${minutes % 60} min` : ""}` : `${minutes} min`;
}

// Where a breath is at `elapsedMs` into the session: breathing in for `inhale` seconds, then out for
// `exhale`, with no holds. `scale` runs from 0.6 (empty) to 1 (full) for the guide circle.
export function breathAt(elapsedMs, inhale, exhale) {
  const cycle = (inhale + exhale) * 1000;
  const into = ((elapsedMs % cycle) + cycle) % cycle;
  const breathingIn = into < inhale * 1000;
  const length = (breathingIn ? inhale : exhale) * 1000;
  const progress = (breathingIn ? into : into - inhale * 1000) / length;
  const eased = (1 - Math.cos(Math.PI * progress)) / 2;
  return {
    phase: breathingIn ? "in" : "out",
    secondsLeft: Math.max(1, Math.ceil((length - (breathingIn ? into : into - inhale * 1000)) / 1000)),
    progress,
    scale: 0.6 + 0.4 * (breathingIn ? eased : 1 - eased),
    breaths: Math.floor(elapsedMs / cycle),
  };
}

// Each relaxation step's start, in seconds, when the script runs for `minutes` (the server's own rule).
export function timeline(script, minutes) {
  const scale = minutes * 60 / script.base_seconds;
  return script.steps.map(step => Math.round(step.at * scale));
}

// The step to show: the one the timeline has reached, or a later one the user skipped to.
export function stepAt(times, elapsedMs, skippedTo = 0) {
  const seconds = elapsedMs / 1000;
  let reached = 0;
  times.forEach((start, index) => { if (start <= seconds) reached = index; });
  return Math.min(times.length - 1, Math.max(reached, skippedTo));
}

// Study Together's current phase in words.
export function phaseName(progress, rounds) {
  if (!progress) return "";
  if (progress.phase === "focus") return `Focus · round ${progress.round} of ${rounds}`;
  return progress.phase === "long_break" ? "Long break" : "Short break";
}
