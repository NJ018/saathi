export function greetingFor(date) {
  const hour = date.getHours();
  if (hour >= 5 && hour < 12) return { text: "Good morning", icon: "sun" };
  if (hour >= 12 && hour < 17) return { text: "Good afternoon", icon: "sun" };
  return { text: "Good evening", icon: "moon" };
}

export { localDay } from "./dates.js";
