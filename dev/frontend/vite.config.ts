import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The page and the gateway have one address for the browser, the same as in
// the real app. The gateway refuses other websites.
const GATEWAY = `http://127.0.0.1:${process.env.GATEWAY_PORT ?? 8100}`;

export default defineConfig({
  plugins: [react()],
  server: { host: true, port: 5174, strictPort: true, proxy: { "/api": GATEWAY } },
});
