import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Standalone dev-only app — talks straight to the local mosquitto started by
// dev/run.sh (ws://127.0.0.1:9001 or the LAN IP it picks — see VITE_MQTT_URL
// there), no proxy, no gateway dependency. `host: true` so another device on
// the network can open this too, not just this machine's own browser.
export default defineConfig({
  plugins: [react()],
  server: { host: true, port: 5174 },
});
