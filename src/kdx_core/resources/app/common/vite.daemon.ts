import type { ProxyOptions } from "vite";

// The daemon answers /api/*; during development and preview the app proxies to it, so the page
// and the API share one origin and no CORS setup is needed. The daemon refuses a write whose
// Origin is not its own (a foreign page may not drive it). This server is the app's own page, so
// a request from it is passed on with the daemon's host and origin; a request from any other
// page keeps its Origin and stays refused.
export const daemon = process.env.KDX_DAEMON ?? "http://127.0.0.1:18123";

const OWN = new Set(
  ["127.0.0.1", "localhost"].flatMap((host) => [5173, 4173].map((port) => `http://${host}:${port}`)),
);

export const daemonProxy = (): Record<string, ProxyOptions> => ({
  "/api": {
    target: daemon,
    changeOrigin: true, // Host names the daemon, so the Origin below matches it
    configure: (proxy) => {
      proxy.on("proxyReq", (request) => {
        const origin = request.getHeader("origin");
        if (typeof origin === "string" && OWN.has(origin)) request.setHeader("origin", daemon);
      });
    },
  },
});
