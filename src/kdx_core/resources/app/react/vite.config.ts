import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

import { daemonProxy } from "./vite.daemon";

// /api goes to the daemon (KDX_DAEMON, default http://127.0.0.1:18123): see vite.daemon.ts.

export default defineConfig({
  plugins: [react()],
  base: "./",
  server: { host: "127.0.0.1", port: 5173, proxy: daemonProxy() },
  preview: { host: "127.0.0.1", port: 4173, proxy: daemonProxy() },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./src/test-setup.ts"],
    exclude: ["e2e/**", "node_modules/**"],
  },
});
