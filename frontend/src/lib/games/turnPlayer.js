// Shows frames one after another, each for as long as `time(frame)` says, then null when there are
// none left. It knows nothing about the game: stopping it early only means the screen catches up
// with the server sooner.
export function createTurnPlayer({ show, time, clock = globalThis }) {
  let queue = [];
  let current = null;
  let timer = null;
  let held = false;

  function cancel() {
    clock.clearTimeout(timer);
    timer = null;
  }

  function wait() {
    if (current && !held) timer = clock.setTimeout(next, time(current));
  }

  function next() {
    current = queue.shift() ?? null;
    show(current);
    wait();
  }

  return {
    add(frames) {
      queue.push(...frames);
      if (!current && queue.length) next();
    },
    stop() {
      cancel();
      queue = [];
      if (!current) return;
      current = null;
      show(null);
    },
    // Freezes on the current frame, for a paused match, and gives it its full time again afterwards.
    hold(value) {
      if (value === held) return;
      held = value;
      cancel();
      wait();
    },
  };
}
