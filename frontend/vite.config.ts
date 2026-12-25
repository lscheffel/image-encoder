import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

function parsePort(raw: string | undefined, fallback: number): number {
  const n = Number(raw);
  return Number.isInteger(n) && n >= 1 && n <= 65535 ? n : fallback;
}

const frontendPort = parsePort(process.env.FRONTEND_PORT, 5173);
const backendPort = parsePort(process.env.BACKEND_PORT, 8765);

const allowedDevHosts = new Set([
  `127.0.0.1:${frontendPort}`,
  `localhost:${frontendPort}`,
]);
const allowedDevOrigins = new Set([
  `http://127.0.0.1:${frontendPort}`,
  `http://localhost:${frontendPort}`,
]);

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    host: "127.0.0.1",
    port: frontendPort,
    strictPort: true,
    proxy: {
      "/api": {
        target: `http://127.0.0.1:${backendPort}`,
        changeOrigin: true,
        ws: false,
        xfwd: false,
        configure: (proxy) => {
          proxy.on("proxyReq", (proxyReq, req, res) => {
            // Strip any proxy/forwarded headers before reaching the loopback API.
            proxyReq.removeHeader("forwarded");
            for (const headerName of Object.keys(proxyReq.getHeaders())) {
              if (headerName.toLowerCase().startsWith("x-forwarded-")) {
                proxyReq.removeHeader(headerName);
              }
            }

            // Enforce browser-facing Host/Origin at the dev proxy boundary.
            const hostHeader = (req.headers.host ?? "").trim().toLowerCase();
            if (!allowedDevHosts.has(hostHeader)) {
              proxyReq.destroy();
              res.writeHead(403, { "Content-Type": "application/json" });
              res.end(
                JSON.stringify({
                  errors: [{ code: "invalid_dev_host", message: "Unexpected dev Host header." }],
                })
              );
              return;
            }
            const originHeader = (req.headers.origin ?? "").trim();
            if (originHeader && !allowedDevOrigins.has(originHeader)) {
              proxyReq.destroy();
              res.writeHead(403, { "Content-Type": "application/json" });
              res.end(
                JSON.stringify({
                  errors: [{ code: "invalid_dev_origin", message: "Unexpected dev Origin header." }],
                })
              );
            }
          });
        },
      },
    },
  },
  build: {
    outDir: "dist",
    sourcemap: false,
  },
  test: {
    environment: "happy-dom",
    globals: true,
    setupFiles: ["./src/test-setup.ts"],
  },
});
