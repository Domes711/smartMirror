import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Standalone dev-only app — talks straight to the local mosquitto started by
// dev/run.sh (ws://127.0.0.1:9001), no proxy, no gateway dependency.
export default defineConfig({
  plugins: [react()],
  server: { port: 5174 },
});
