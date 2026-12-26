import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  build: {
    // The app, and the signed-out page that follows an account deletion (no session, no third-party resources).
    rollupOptions: { input: { main: "index.html", deletion: "deletion-status.html" } },
  },
});
