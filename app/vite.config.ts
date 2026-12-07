import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Tauri dev server port must match tauri.conf.json devUrl (1420).
// The sidecar is NOT served here; the app talks to it on 127.0.0.1:8765.
export default defineConfig({
  clearScreen: false,
  plugins: [react()],
  server: { port: 1420, strictPort: true },
});
