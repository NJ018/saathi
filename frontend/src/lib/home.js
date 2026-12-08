export function greetingFor(date) {
  const hour = date.getHours();
  if (hour >= 5 && hour < 12) return { text: "Good morning", icon: "sun" };
  if (hour >= 12 && hour < 17) return { text: "Good afternoon", icon: "sun" };
  return { text: "Good evening", icon: "moon" };
}

export function localDay(date) {
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${String(date.getFullYear()).padStart(4, "0")}-${month}-${day}`;
}
