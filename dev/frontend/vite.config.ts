import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import path from "node:path";
import fs from "node:fs";

// Standalone dev-only app — talks straight to the local mosquitto started by
// dev/run.sh (ws://127.0.0.1:9001 or the LAN IP it picks — see VITE_MQTT_URL
// there), no proxy, no gateway dependency. `host: true` so another device on
// the network can open this too, not just this machine's own browser.
//
// Same mkcert-issued cert as frontend/ (dev/var/tls/, see dev/run.sh) when
// present, so this also opens as https:// with no browser warning on a
// phone that has installed dev/var/tls/rootCA.pem.
const TLS_DIR = process.env.VITE_MIRROR_TLS_DIR;
const https = TLS_DIR && fs.existsSync(path.join(TLS_DIR, "key.pem")) && fs.existsSync(path.join(TLS_DIR, "cert.pem"))
  ? { key: fs.readFileSync(path.join(TLS_DIR, "key.pem")), cert: fs.readFileSync(path.join(TLS_DIR, "cert.pem")) }
  : undefined;

export default defineConfig({
  plugins: [react()],
  server: { host: true, port: 5174, https },
});
