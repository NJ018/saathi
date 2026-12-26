// Less motion: the device asks for it, or the user chose "Reduce motion" in Settings › Appearance, which
// puts data-motion="reduce" on the page (lib/useAppearance.js). CSS follows the same two signals.
export const MOTION_QUERY = "(prefers-reduced-motion: reduce)";

export function prefersReducedMotion() {
  return document.documentElement.dataset.motion === "reduce" || Boolean(window.matchMedia?.(MOTION_QUERY).matches);
}
