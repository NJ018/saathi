import { useCallback, useEffect, useState } from "react";

export const screens = [
  { id: "home", label: "Home", icon: "home", mobile: "Home" },
  { id: "chats", label: "Chats", icon: "chat", mobile: "Chats" },
  { id: "play-together", label: "Play Together", icon: "gamepad" },
  { id: "voice-lounge", label: "Voice Lounge", icon: "mic", mobile: "Voice" },
  { id: "group-chats", label: "Group Chats", icon: "people" },
  { id: "my-diary", label: "My Diary", icon: "book", mobile: "Diary" },
  { id: "mood-insights", label: "Mood Insights", icon: "chart" },
  { id: "memory-lane", label: "Memory Lane", icon: "layers" },
  { id: "relax-together", label: "Relax Together", icon: "leaf" },
  { id: "settings", label: "Settings", icon: "settings" },
];

const base = import.meta.env?.BASE_URL ?? "/";

export function screenHref(id, search = "") {
  return `${base}${id ?? ""}${search}`;
}

function currentScreen() {
  const path = window.location.pathname.replace(/\/$/, "");
  const route = screens.find(screen => screenHref(screen.id) === path)?.id ?? null;
  return { route, search: window.location.search };
}

export function useScreenRoute() {
  const [{ route, search }, setLocation] = useState(currentScreen);
  useEffect(() => {
    const update = () => setLocation(currentScreen());
    window.addEventListener("popstate", update);
    return () => window.removeEventListener("popstate", update);
  }, []);

  const navigate = useCallback((id, { replace = false, search = "" } = {}) => {
    const href = screenHref(id, search);
    if (window.location.pathname + window.location.search !== href) {
      if (replace) window.history.replaceState(null, "", href);
      else window.history.pushState(null, "", href);
    }
    setLocation({ route: id, search });
  }, []);

  return [route, navigate, search];
}
