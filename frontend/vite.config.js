import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// The backend (FastAPI) runs on 127.0.0.1:8000; the dev server proxies /api to it, so the browser
// only talks to one origin and no CORS configuration is needed.
const BACKEND = process.env.SOLARGUARD_BACKEND || "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    strictPort: true,
    proxy: { "/api": { target: BACKEND, changeOrigin: true } },
  },
  preview: {
    port: 4173,
    proxy: { "/api": { target: BACKEND, changeOrigin: true } },
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: "./src/setupTests.js",
    css: false,
  },
});
