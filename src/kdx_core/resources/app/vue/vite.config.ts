import vue from "@vitejs/plugin-vue";
import { defineConfig } from "vitest/config";

import { daemonProxy } from "./vite.daemon";

// /api goes to the daemon (KDX_DAEMON, default http://127.0.0.1:18123): see vite.daemon.ts.

export default defineConfig({
  plugins: [vue()],
  base: "./",
  server: { host: "127.0.0.1", port: 5173, proxy: daemonProxy() },
  preview: { host: "127.0.0.1", port: 4173, proxy: daemonProxy() },
  test: {
    environment: "jsdom",
    globals: true,
    exclude: ["e2e/**", "node_modules/**"],
  },
});
