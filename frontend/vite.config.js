import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  build: {
    // The app, and the signed-out page that follows an account deletion (no session, no third-party resources).
    rollupOptions: { input: { main: "index.html", deletion: "deletion-status.html" } },
    // Fonts stay files, never data: URLs, so the Content Security Policy can keep font-src to this site.
    assetsInlineLimit: (file) => (/\.woff2?$/.test(file) ? false : undefined),
  },
});
