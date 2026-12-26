import { useLayoutEffect } from "react";

export default function useAppearance(theme, motion = "system") {
  useLayoutEffect(() => {
    const root = document.documentElement;
    if (motion === "reduce") root.dataset.motion = "reduce";
    else delete root.dataset.motion;
    return () => { delete root.dataset.motion; };
  }, [motion]);
  useLayoutEffect(() => {
    const root = document.documentElement;
    const system = theme === "system" ? window.matchMedia?.("(prefers-color-scheme: dark)") : null;
    function apply() { root.dataset.theme = system?.matches || theme === "dark" ? "dark" : "light"; }
    apply();
    system?.addEventListener("change", apply);
    return () => {
      system?.removeEventListener("change", apply);
      delete root.dataset.theme;
    };
  }, [theme]);
}
